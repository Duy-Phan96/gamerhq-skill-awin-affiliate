"""Read-only check of which joined Awin partners currently supply offers.

Run it on your own computer. It needs only Python 3.12+, no other package:

    python awin_offers_probe.py

The Awin token is typed at a hidden prompt. It is sent only to api.awin.com in
the Authorization header and is never printed, stored or accepted as an argument.
"""

from __future__ import annotations

import getpass
import http.client
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

API_BASE = "https://api.awin.com"
MIN_SECONDS_BETWEEN_CALLS = 3.1  # Awin allows 20 calls per minute.
DEFAULT_RETRY_SECONDS = 60
MAX_RETRY_SECONDS = 120
TIMEOUT_SECONDS = 60
PAGE_SIZE = 200
MAX_PAGES = 50
HOST_BODY_LIMIT_BYTES = 2 * 1024 * 1024
SAMPLE_TITLE_LENGTH = 80
TOKEN_ATTEMPTS = 3
CTRL_V = "\x16"
# Ctrl+V, zero-width characters and the byte order mark can come along when copying.
INVISIBLE_CHARACTERS = dict.fromkeys(map(ord, CTRL_V + "\u200b\u200c\u200d\u2060\ufeff"))

# Suggestions only. The owner assigns the real categories later.
CATEGORY_KEYWORDS = (
    ("Anime", ("anime", "manga", "cosplay", "otaku", "figure")),
    ("Gaming", ("gaming", "game", "games", "videogame", "videogames", "esports", "console")),
    (
        "Tech",
        (
            "tech", "technology", "electronics", "electrical", "electricals", "computer",
            "computers", "computing", "software", "hardware", "hosting", "vpn", "mobile",
            "telecommunications", "telecoms",
        ),
    ),
)


class ProbeError(Exception):
    """Failure with a message that is safe to show and share."""


@dataclass(frozen=True, slots=True)
class HttpResult:
    status: int
    body: bytes
    retry_after: str | None = None


Transport = Callable[[str, str, Mapping[str, str], bytes | None], HttpResult]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would forward the Authorization header to the redirect target.
    def redirect_request(self, *args, **kwargs):
        return None


def urllib_transport(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None
) -> HttpResult:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return HttpResult(response.status, response.read())
    except urllib.error.HTTPError as exc:
        with exc:
            return HttpResult(exc.code, b"", exc.headers.get("Retry-After"))
    except (OSError, http.client.HTTPException):
        raise ProbeError("The connection to api.awin.com failed. Please try again.") from None


def clean_token(value: str) -> str:
    # Ctrl+V at a hidden Windows prompt types this character instead of pasting.
    pasted_with_ctrl_v = CTRL_V in value
    token = value.translate(INVISIBLE_CHARACTERS).strip()
    if not token and pasted_with_ctrl_v:
        raise ProbeError("Ctrl+V does not work here. Paste the token with a right-click.")
    if not token:
        raise ProbeError("No token was entered.")
    # An invalid header value would otherwise be echoed in Python's own error.
    if not all("!" <= char <= "~" for char in token):
        raise ProbeError(
            "The token contains spaces or unusual characters. Hyphens are fine. "
            "Copy only the token and paste it with a right-click."
        )
    return token


def ask_token(*, ask: Callable[[str], str] = getpass.getpass) -> str:
    for attempts_left in reversed(range(TOKEN_ATTEMPTS)):
        try:
            return clean_token(ask("Awin token (paste with a right-click, input stays hidden): "))
        except ProbeError as exc:
            if not attempts_left:
                raise
            print(f"{exc} Please try again.", file=sys.stderr)
    raise AssertionError("unreachable")


class AwinProbe:
    def __init__(
        self,
        token: str,
        *,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._token = clean_token(token)
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._last_call: float | None = None
        self.largest_offer_page = 0

    def _call(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None):
        if self._last_call is not None:
            wait = MIN_SECONDS_BETWEEN_CALLS - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()
        return self._transport(method, url, headers, body)

    def _request(
        self,
        method: str,
        path: str,
        *,
        label: str,
        query: Mapping[str, str] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Any, int]:
        url = f"{API_BASE}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")

        result = self._call(method, url, headers, body)
        if result.status == 429:
            retry = result.retry_after or ""
            seconds = int(retry) if retry.isdecimal() else DEFAULT_RETRY_SECONDS
            self._sleep(min(seconds, MAX_RETRY_SECONDS))
            result = self._call(method, url, headers, body)
        if not 200 <= result.status < 300:
            raise ProbeError(f"Awin answered the {label} request with HTTP {result.status}.")
        try:
            return json.loads(result.body), len(result.body)
        except ValueError:
            raise ProbeError(f"Awin returned an unreadable {label} response.") from None

    def accounts(self) -> list[dict[str, str]]:
        payload, _ = self._request(
            "GET", "/accounts", label="account", query={"type": "publisher"}
        )
        accounts = []
        for row in _rows(payload, "accounts", label="account"):
            account_id = _text(row.get("accountId") or row.get("id"))
            kind = _text(row.get("accountType") or row.get("type")).lower()
            if account_id.isdecimal() and kind in {"", "publisher"}:
                name = _text(row.get("accountName") or row.get("name"))
                accounts.append({"id": account_id, "name": name or account_id})
        return accounts

    def joined_programmes(self, publisher_id: str) -> list[Mapping[str, Any]]:
        payload, _ = self._request(
            "GET",
            f"/publishers/{publisher_id}/programmes",
            label="partner",
            query={"relationship": "joined"},
        )
        return _rows(payload, "programmes", label="partner")

    def active_offers(self, publisher_id: str) -> list[Mapping[str, Any]]:
        offers: dict[str, Mapping[str, Any]] = {}
        for page in range(1, MAX_PAGES + 1):
            payload, size = self._request(
                "POST",
                f"/publisher/{publisher_id}/promotions",
                label="offer",
                payload={
                    "filters": {"membership": "joined", "status": "active", "type": "all"},
                    "pagination": {"page": page, "pageSize": PAGE_SIZE},
                },
            )
            self.largest_offer_page = max(self.largest_offer_page, size)
            rows = _rows(payload, "data", "promotions", label="offer")
            known = len(offers)
            for row in rows:
                offer_id = _text(row.get("promotionId"))
                if not offer_id:
                    raise ProbeError("Awin returned an offer without an ID.")
                offers[offer_id] = row
            if len(rows) < PAGE_SIZE:
                return list(offers.values())
            if len(offers) == known:
                raise ProbeError("Awin repeated the same offer page. The result is incomplete.")
        raise ProbeError(f"More than {MAX_PAGES} offer pages. The result is incomplete.")


def _text(value: Any) -> str:
    return "" if value is None else " ".join(str(value).split())


def _rows(payload: Any, *keys: str, label: str) -> list[Mapping[str, Any]]:
    rows = payload
    if isinstance(payload, Mapping):
        rows = next((payload[key] for key in keys if key in payload), None)
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ProbeError(f"Awin returned an unexpected {label} response.")
    return rows


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def suggest_category(name: str, sector: str) -> str:
    text = f"{name} {sector}".lower()
    words = set("".join(char if char.isalnum() else " " for char in text).split())
    for category, keywords in CATEGORY_KEYWORDS:
        if words.intersection(keywords):
            return category
    return "?"


def summarize(
    programmes: list[Mapping[str, Any]], offers: list[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    partners: dict[str, dict[str, Any]] = {}

    def partner(partner_id: str, name: str, sector: str = "", country: str = ""):
        return partners.setdefault(
            partner_id,
            {
                "name": name or partner_id,
                "sector": sector,
                "country": country,
                "group": "?" if not country else "German" if country == "DE" else "International",
                "category": suggest_category(name, sector),
                "offers": 0,
                "vouchers": 0,
                "worldwide": 0,
                "germany": 0,
                "sample": "",
            },
        )

    for row in programmes:
        partner(
            _text(row.get("id")),
            _text(row.get("name")),
            _text(row.get("primarySector")),
            _text(_mapping(row.get("primaryRegion")).get("countryCode")).upper(),
        )
    for row in offers:
        advertiser = _mapping(row.get("advertiser"))
        entry = partner(_text(advertiser.get("id")), _text(advertiser.get("name")))
        regions = _mapping(row.get("regions"))
        listed = regions.get("list")
        codes = {
            _text(_mapping(item).get("countryCode")).upper()
            for item in (listed if isinstance(listed, list) else [])
        }
        entry["offers"] += 1
        entry["vouchers"] += _text(row.get("type")).lower() == "voucher"
        entry["worldwide"] += regions.get("all") is True
        entry["germany"] += "DE" in codes
        entry["sample"] = entry["sample"] or _text(row.get("title"))
    return sorted(partners.values(), key=lambda item: (-item["offers"], item["name"].lower()))


def render_report(partners: list[dict[str, Any]], *, largest_offer_page: int) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", "/") or "-"

    columns = (
        ("Partner", "name"), ("Offers", "offers"), ("Vouchers", "vouchers"),
        ("All regions", "worldwide"), ("Lists DE", "germany"), ("Country", "country"),
        ("Group", "group"), ("Awin sector", "sector"), ("Category idea", "category"),
    )
    active = [item for item in partners if item["offers"]]
    lines = [
        "| " + " | ".join(title for title, _ in columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(cell(item[key]) for _, key in columns) + " |" for item in partners),
        "",
        f"Joined partners: {len(partners)}, with active offers: {len(active)}",
        f"Active offers: {sum(item['offers'] for item in partners)}, "
        f"vouchers: {sum(item['vouchers'] for item in partners)}",
        "Offers API accepted the Authorization header alone: yes",
        f"Largest offer page: {largest_offer_page / 1024:.0f} KiB with up to {PAGE_SIZE} offers "
        f"(GamerHQ limit {HOST_BODY_LIMIT_BYTES // 1024} KiB)",
    ]
    if active:
        lines += ["", "One sample title per partner:"]
        lines += [f"- {item['name']}: {item['sample'][:SAMPLE_TITLE_LENGTH]}" for item in active]
    return "\n".join(lines)


def choose_account(
    accounts: list[dict[str, str]], *, ask: Callable[[str], str] = input
) -> dict[str, str]:
    if not accounts:
        raise ProbeError("This token has no Awin publisher account.")
    if len(accounts) == 1:
        return accounts[0]
    for number, account in enumerate(accounts, start=1):
        print(f"{number}. {account['name']}")
    answer = ask("Number of the publisher account: ").strip()
    if not answer.isdecimal() or not 1 <= int(answer) <= len(accounts):
        raise ProbeError("That number is not in the list.")
    return accounts[int(answer) - 1]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        # Older Windows consoles cannot print every character in a partner name.
        stream.reconfigure(errors="replace")
    try:
        if not sys.stdin.isatty():
            raise ProbeError("Run this in a terminal so that the token stays hidden.")
        probe = AwinProbe(ask_token())
        account = choose_account(probe.accounts())
        print("Reading partners and offers. This takes a few seconds per page.")
        programmes = probe.joined_programmes(account["id"])
        offers = probe.active_offers(account["id"])
    except ProbeError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 1
    print()
    print(render_report(summarize(programmes, offers), largest_offer_page=probe.largest_offer_page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
