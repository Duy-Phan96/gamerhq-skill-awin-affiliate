import json

import pytest

from tools import awin_offers_probe as probe_module
from tools.awin_offers_probe import (
    AwinProbe,
    HttpResult,
    ProbeError,
    ask_token,
    choose_account,
    clean_token,
    find_programmes_to_join,
    render_report,
    suggest_category,
    summarize,
)

TOKEN = "fake-token-for-tests"


class FakeAwin:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []
        self.now = 0.0
        self.sleeps = []

    def transport(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), json.loads(body) if body else None))
        return self.results.pop(0)

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def probe(self, token=TOKEN):
        return AwinProbe(
            token, transport=self.transport, sleep=self.sleep, clock=lambda: self.now
        )


def ok(payload):
    return HttpResult(200, json.dumps(payload).encode())


def offer(offer_id, *, advertiser=1, kind="promotion", regions=None, title="Sale"):
    return {
        "promotionId": offer_id,
        "type": kind,
        "title": title,
        "advertiser": {"id": advertiser, "name": f"Partner {advertiser}", "joined": True},
        "regions": regions or {"all": True},
    }


def test_offers_use_only_the_header_and_load_every_page(monkeypatch):
    monkeypatch.setattr(probe_module, "PAGE_SIZE", 2)
    awin = FakeAwin(ok({"data": [offer(1), offer(2)]}), ok({"data": [offer(3)]}))
    probe = awin.probe()

    offers = probe.active_offers("20")

    assert [item["promotionId"] for item in offers] == [1, 2, 3]
    assert [call[3]["pagination"]["page"] for call in awin.calls] == [1, 2]
    for method, url, headers, body in awin.calls:
        assert method == "POST"
        assert url == "https://api.awin.com/publisher/20/promotions"
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        assert body["filters"] == {"membership": "joined", "status": "active", "type": "all"}
        assert TOKEN not in json.dumps(body)
    assert awin.sleeps == [pytest.approx(probe_module.MIN_SECONDS_BETWEEN_CALLS)]
    assert probe.largest_offer_page > 0


def test_repeated_page_fails_instead_of_reporting_partial_data(monkeypatch):
    monkeypatch.setattr(probe_module, "PAGE_SIZE", 1)
    awin = FakeAwin(ok([offer(1)]), ok([offer(1)]))

    with pytest.raises(ProbeError, match="incomplete"):
        awin.probe().active_offers("20")


def test_rate_limit_waits_for_retry_after_and_retries_once():
    awin = FakeAwin(HttpResult(429, b"", "7"), ok([]))

    assert awin.probe().programmes("20", "joined") == []
    assert awin.sleeps == [7]
    assert len(awin.calls) == 2


@pytest.mark.parametrize("result", [HttpResult(401, b""), HttpResult(200, b"not json"), ok({})])
def test_failures_never_contain_the_token(result):
    with pytest.raises(ProbeError) as error:
        FakeAwin(result).probe().active_offers("20")

    assert TOKEN not in str(error.value)


@pytest.mark.parametrize("token", ["", "  ", "bad token", "bad\ntoken", "töken"])
def test_invalid_token_is_rejected_without_a_call_or_echo(token):
    awin = FakeAwin()
    with pytest.raises(ProbeError) as error:
        awin.probe(token)

    assert awin.calls == []
    assert not token.strip() or token not in str(error.value)


def test_token_prompt_explains_ctrl_v_and_asks_again(capsys):
    answers = iter(["\x16", "", "\x16abc-123-def\u200b"])

    assert ask_token(lambda _: next(answers), "Token") == "abc-123-def"
    assert "Ctrl+V did not paste" in capsys.readouterr().err


def test_token_prompt_stops_after_three_attempts():
    answers = iter(["\x16"] * 3)

    with pytest.raises(ProbeError, match="Ctrl\\+V"):
        ask_token(lambda _: next(answers), "Token")
    assert next(answers, None) is None


def test_token_with_hyphens_is_accepted():
    assert clean_token(" 1a2b-3c4d-5e6f ") == "1a2b-3c4d-5e6f"


def test_redirects_are_not_followed():
    assert probe_module._NoRedirect().redirect_request(None, None, 302, "", {}, "x") is None


def test_accounts_keep_publishers_and_ask_only_when_needed():
    awin = FakeAwin(
        ok(
            {
                "accounts": [
                    {"accountId": 1, "accountName": "One", "accountType": "publisher"},
                    {"accountId": 2, "accountName": "Two", "accountType": "publisher"},
                    {"accountId": 3, "accountName": "Shop", "accountType": "advertiser"},
                ]
            }
        )
    )
    accounts = awin.probe().accounts()

    assert [item["id"] for item in accounts] == ["1", "2"]
    assert choose_account(accounts[:1], ask=lambda _: pytest.fail("asked")) == accounts[0]
    assert choose_account(accounts, ask=lambda _: "2") == accounts[1]
    with pytest.raises(ProbeError):
        choose_account(accounts, ask=lambda _: "0")
    with pytest.raises(ProbeError):
        choose_account([])


def test_report_counts_offers_and_keeps_partners_without_offers():
    programmes = [
        {"id": 1, "name": "Pixel | Games", "primarySector": "Video Games",
         "primaryRegion": {"countryCode": "GB"}},
        {"id": 2, "name": "Quiet Shop", "primarySector": None,
         "primaryRegion": {"countryCode": "DE"}},
    ]
    offers = [
        offer(1, title="First sale"),
        offer(2, kind="voucher", regions={"all": False, "list": [{"countryCode": "DE"}]}),
    ]

    first, second = summarize(programmes, offers)
    report = render_report([first, second], largest_offer_page=2048)

    assert (first["offers"], first["vouchers"], first["worldwide"], first["germany"]) == (2, 1, 1, 1)
    assert (first["group"], first["category"]) == ("International", "Gaming")
    assert (second["group"], second["offers"]) == ("German", 0)
    assert "| Pixel / Games | 2 | 1 |" in report
    assert "| Quiet Shop | 0 | 0 |" in report
    assert "- Pixel | Games: First sale" in report


def test_programmes_to_join_are_filtered_and_requested_in_batches(monkeypatch):
    monkeypatch.setattr(probe_module, "ADVERTISERS_PER_REQUEST", 1)
    awin = FakeAwin(
        ok(
            [
                {"id": 1, "name": "Pixel", "primarySector": "Video Games"},
                {"id": 2, "name": "Garden", "primarySector": "Home & Garden"},
                {"id": 3, "name": "Manga World", "primarySector": "Books"},
            ]
        ),
        ok({"data": [offer(1, advertiser=1), offer(2, advertiser=99)]}),
        ok({"data": []}),
    )

    found = find_programmes_to_join(awin.probe(), "20")

    assert [item["name"] for item in found] == ["Pixel"]
    assert "relationship=notjoined" in awin.calls[0][1]
    assert [call[3]["filters"]["advertiserIds"] for call in awin.calls[1:]] == [[1], [3]]
    assert {call[3]["filters"]["membership"] for call in awin.calls[1:]} == {"notJoined"}


def test_windows_clipboard_is_read_without_echoing_it(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    monkeypatch.setattr(
        probe_module.subprocess,
        "run",
        lambda *args, **kwargs: probe_module.subprocess.CompletedProcess(
            args, 0, stdout=f"{TOKEN}\r\n".encode()
        ),
    )

    assert clean_token(probe_module.read_windows_clipboard("Copy: ")) == TOKEN
    assert TOKEN not in capsys.readouterr().out


def test_category_suggestion_matches_whole_words_only():
    assert suggest_category("Manga World", "Books") == "Anime"
    assert suggest_category("Shop", "Consumer Electronics") == "Tech"
    assert suggest_category("Bricks", "Toys & Games") == "?"
    assert suggest_category("Biotechnica", "Health") == "?"
