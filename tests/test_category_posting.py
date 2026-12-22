import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from skill_runtime import (
    ExternalHttpResponse,
    HostPermissionDeniedError,
    ManagementConflictError,
    TransientHostError,
)

from gamerhq_skill_awin_affiliate import AwinAffiliateSkill
from gamerhq_skill_awin_affiliate.categories import parse_settings
from gamerhq_skill_awin_affiliate.category_posting import (
    DAY_SECONDS,
    MAX_POST_RECORDS,
    SAME_CONTENT_SECONDS,
    PostLedger,
    PostLedgerStore,
    PostRecord,
    choose_offer,
)
from gamerhq_skill_awin_affiliate.offers import Offer, OfferType
from gamerhq_skill_awin_affiliate.setup import ACCESS_TOKEN_SECRET, SETTINGS_KEY

NOW = 1_800_000_000
JOB = "category:gaming"


class Storage:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        await asyncio.sleep(0)
        value = self.values.get(key)
        return None if value is None else json.loads(value)

    async def set(self, key, value):
        await asyncio.sleep(0)
        encoded = json.dumps(value, ensure_ascii=False)
        assert len(encoded.encode()) <= 64 * 1024
        self.values[key] = encoded

    async def delete(self, key):
        self.values.pop(key, None)


class Secrets:
    async def get(self, key):
        return "fake-token" if key == ACCESS_TOKEN_SECRET else None


class Audit:
    async def write(self, **kwargs):
        pass


class Scheduler:
    def __init__(self):
        self.jobs = {}
        self.error = None

    async def upsert_job(self, *, key, **kwargs):
        if self.error:
            raise self.error
        self.jobs[key] = kwargs

    async def remove_job(self, *, key):
        self.jobs.pop(key, None)


class Discord:
    def __init__(self):
        self.sent = []
        self.error = None
        self.channel_error = None

    async def get_channel(self, *, channel_id):
        if self.channel_error:
            raise self.channel_error
        return SimpleNamespace(id=channel_id, kind="text")

    async def send_message(self, **kwargs):
        await asyncio.sleep(0)
        if self.error:
            raise self.error
        self.sent.append(kwargs)
        return len(self.sent)

    @property
    def titles(self):
        return [message["embed"]["title"] for message in self.sent]


class Http:
    def __init__(self):
        self.rows = []
        self.status = 200
        self.calls = 0

    async def request(self, **kwargs):
        self.calls += 1
        return ExternalHttpResponse(self.status, {}, json.dumps({"data": self.rows}))


def row(offer_id, *, advertiser=10):
    return {
        "promotionId": offer_id,
        "type": "promotion",
        "advertiser": {"id": advertiser, "name": "Pixel Shop", "joined": True},
        "title": f"Offer {offer_id}",
        "startDate": "2020-01-01T00:00:00",
        "endDate": "2099-01-01T00:00:00",
        "urlTracking": "https://www.awin1.com/cread.php?awinmid=10",
        "regions": {"all": True},
    }


class Admin:
    """Calls the category handlers the way the host does."""

    def __init__(self, *rows):
        self.ctx = SimpleNamespace(
            guild_id=1,
            storage=Storage(),
            secrets=Secrets(),
            audit=Audit(),
            scheduler=Scheduler(),
            discord=Discord(),
            http=Http(),
        )
        self.ctx.http.rows = list(rows)
        self.ctx.storage.values[SETTINGS_KEY] = json.dumps(
            {"publisherId": "20", "publisherName": "GamerHQ"}
        )
        self.restart()

    def restart(self):
        self.skill = AwinAffiliateSkill()

    def __getattr__(self, action):
        handler = getattr(self.skill, f"_manage_categories_{action.rstrip('_')}")
        return lambda **payload: handler(self.ctx, payload)

    async def create(self, category_id="gaming", **changes):
        settings = {
            "categoryId": category_id,
            "name": category_id,
            "channelId": 5,
            "partners": [{"advertiserId": "10"}],
            **changes,
        }
        return await self.save(**settings)

    async def start(self, category_id="gaming"):
        preview = await self.preview_next(categoryId=category_id)
        return await self.set_active(**preview["confirmPayload"])

    async def tick(self, category_id="gaming"):
        """Runs the scheduler job if the host still has it."""
        job = self.ctx.scheduler.jobs[f"category:{category_id}"]
        await self.skill._execute_category(self.ctx, SimpleNamespace(payload=job["payload"]))

    async def last_reason(self):
        return (await self.get(categoryId="gaming"))["status"]["lastRun"]["reason"]


def offer(offer_id="1", *, advertiser="10", ends_at=NOW + DAY_SECONDS, **changes):
    values = {
        "id": offer_id,
        "advertiser_id": advertiser,
        "advertiser_name": "Pixel Shop",
        "type": OfferType.PROMOTION,
        "title": f"Offer {offer_id}",
        "tracking_url": "https://www.awin1.com/cread.php?awinmid=10",
        "description": None,
        "terms": None,
        "voucher_code": None,
        "exclusive": False,
        "starts_at": None,
        "ends_at": ends_at,
        "all_regions": True,
        "region_codes": (),
    }
    return Offer(**{**values, **changes})


def category(**changes):
    return parse_settings(
        {"id": "gaming", "name": "Gaming", "partners": [{"advertiserId": "10"}], **changes}
    )


def record(item, *, at=NOW - 60, channel_id=5):
    return PostRecord.of(item, channel_id=channel_id, now=at)


def test_choice_respects_the_category_settings():
    offers = [
        offer("other-partner", advertiser="99"),
        offer("expired", ends_at=NOW - 1),
        offer("ends-in-minutes", ends_at=NOW + 600),
        offer("us", all_regions=False, region_codes=("US",)),
        offer("voucher", type=OfferType.VOUCHER, all_regions=False, region_codes=("DE",)),
    ]

    def chosen(**changes):
        result = choose_offer(category(**changes), offers, PostLedger(), now=NOW)
        return result.offer.id if result.offer else result.reason

    assert chosen(regionCodes=["US"]) == "us"
    assert chosen(vouchersOnly=True) == "voucher"
    assert chosen(vouchersOnly=True, regionCodes=["US"]) == "no-offers"
    assert chosen(groups=["german"]) == "no-partners"


def test_partners_take_turns_and_urgent_offers_come_first():
    both = category(partners=[{"advertiserId": "10"}, {"advertiserId": "11"}])
    offers = [
        offer("a-later", ends_at=NOW + 3 * DAY_SECONDS),
        offer("a-soon", ends_at=NOW + DAY_SECONDS),
        offer("a-open", ends_at=None),
        offer("b", advertiser="11", ends_at=NOW + 9 * DAY_SECONDS),
    ]
    ledger = PostLedger()
    order = []
    for step in range(4):
        now = NOW + step * 60
        choice = choose_offer(
            parse_settings({"maxPostsPerDay": 10}, base=both), offers, ledger, now=now
        )
        order.append(choice.offer.id)
        ledger.add(record(choice.offer, at=now), listed_ids=())

    assert order == ["a-soon", "b", "a-later", "a-open"]


def test_same_content_under_a_new_id_is_a_duplicate_for_90_days():
    old = offer("1", title="10% off")
    again = offer("2", title="10% OFF", ends_at=None)
    ledger = PostLedger([record(old, at=NOW)])

    assert choose_offer(category(), [again], ledger, now=NOW + 60).reason == "all-posted"
    assert choose_offer(category(), [again], ledger, now=NOW + SAME_CONTENT_SECONDS).offer == again


def test_daily_limit_counts_the_last_24_hours():
    ledger = PostLedger([record(offer("1"), at=NOW)])
    limited = category(maxPostsPerDay=1)
    fresh = [offer("2", ends_at=None)]

    choice = choose_offer(limited, fresh, ledger, now=NOW + DAY_SECONDS - 1)
    assert (choice.reason, choice.available) == ("daily-limit", 1)
    assert choose_offer(limited, fresh, ledger, now=NOW + DAY_SECONDS).offer == fresh[0]


def test_full_record_only_forgets_offers_awin_no_longer_lists():
    async def run():
        ledger = PostLedger()
        for number in range(MAX_POST_RECORDS):
            item = PostRecord(f"{number:020}", "a" * 12, NOW, "9" * 20, 10**19 + number)
            assert ledger.add(item, listed_ids=())
        # The largest possible record still fits into one storage key.
        await PostLedgerStore(SimpleNamespace(storage=Storage())).save("gaming", ledger)

        listed = {item.offer_id for item in ledger.records}
        extra = record(offer("new"))
        assert not ledger.add(extra, listed_ids=listed)
        gone = ledger.records[3]
        assert ledger.add(extra, listed_ids=listed - {gone.offer_id})
        assert gone not in ledger.records
        assert len(ledger.records) == MAX_POST_RECORDS

    asyncio.run(run())


def test_category_starts_only_after_a_preview_of_the_current_settings():
    async def run():
        admin = Admin(row(1))
        await admin.create(channelId=None)
        assert (await admin.preview_next(categoryId="gaming"))["confirmPayload"] is None
        await admin.save(categoryId="gaming", channelId=5)
        with pytest.raises(ManagementConflictError, match="Preview"):
            await admin.set_active(categoryId="gaming", active=True)

        confirm = (await admin.preview_next(categoryId="gaming"))["confirmPayload"]
        await admin.save(categoryId="gaming", vouchersOnly=True)
        with pytest.raises(ManagementConflictError, match="Preview"):
            await admin.set_active(**confirm)
        assert admin.ctx.scheduler.jobs == {}

        assert (await admin.start())["category"]["enabled"] is True
        assert set(admin.ctx.scheduler.jobs) == {JOB, "offers:sync"}
        assert admin.ctx.discord.sent == []

    asyncio.run(run())


def test_preview_shows_the_next_post_without_sending_it():
    async def run():
        admin = Admin(row(1), row(2))
        await admin.create()
        await admin.skill._sync_offers(admin.ctx)
        preview = await admin.preview_next(categoryId="gaming")

        assert preview["available"] == 2
        assert "Affiliate link" in preview["preview"]["content"]
        assert admin.ctx.discord.sent == []
        await admin.run_now(categoryId="gaming")
        assert admin.ctx.discord.titles == [preview["preview"]["embed"]["title"]]

    asyncio.run(run())


def test_automatic_posts_never_repeat_even_after_a_restart():
    async def run():
        admin = Admin(row(1), row(2))
        await admin.create()
        await admin.start()
        await admin.tick()
        admin.restart()
        await admin.tick()
        await admin.tick()

        assert sorted(admin.ctx.discord.titles) == ["Offer 1", "Offer 2"]
        assert await admin.last_reason() == "all-posted"
        history = (await admin.history(categoryId="gaming"))["history"]
        assert [entry["outcome"] for entry in history] == ["sent", "sent"]

    asyncio.run(run())


def test_crash_while_sending_skips_the_offer_instead_of_repeating_it():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        admin.ctx.discord.error = asyncio.CancelledError()
        with pytest.raises(asyncio.CancelledError):
            await admin.run_now(categoryId="gaming")
        admin.ctx.discord.error = None
        admin.restart()

        assert (await admin.run_now(categoryId="gaming"))["reason"] == "all-posted"

    asyncio.run(run())


def test_simultaneous_runs_post_different_offers():
    async def run():
        admin = Admin(*(row(number) for number in range(5)))
        await admin.create(maxPostsPerDay=3)
        await admin.create("deals", maxPostsPerDay=24)
        await admin.skill._sync_offers(admin.ctx)
        await asyncio.gather(
            *(admin.run_now(categoryId="gaming") for _ in range(4)),
            admin.run_now(categoryId="deals"),
        )

        # Both categories use one channel. Gaming stops at its daily limit.
        assert len(admin.ctx.discord.titles) == 4
        assert len(set(admin.ctx.discord.titles)) == 4

    asyncio.run(run())


def test_categories_in_different_channels_may_share_an_offer():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.create("deals", channelId=6)
        await admin.run_now(categoryId="gaming")
        await admin.run_now(categoryId="deals")

        assert [message["channel_id"] for message in admin.ctx.discord.sent] == [5, 6]

    asyncio.run(run())


def test_unconfirmed_post_is_not_repeated_but_a_refused_one_is_tried_again():
    async def run():
        admin = Admin(row(1), row(2))
        await admin.create()
        admin.ctx.discord.error = HostPermissionDeniedError("no")
        assert (await admin.run_now(categoryId="gaming"))["reason"] == "channel-unavailable"
        assert (await admin.preview_next(categoryId="gaming"))["available"] == 2

        admin.ctx.discord.error = TransientHostError("timeout")
        assert (await admin.run_now(categoryId="gaming"))["reason"] == "discord-send-failed"
        assert (await admin.preview_next(categoryId="gaming"))["available"] == 1

    asyncio.run(run())


def test_missing_channel_uses_up_no_offer_and_is_recorded_once():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.start()
        admin.ctx.discord.channel_error = HostPermissionDeniedError("no")
        await admin.tick()
        await admin.tick()
        assert len((await admin.history(categoryId="gaming"))["history"]) == 1

        admin.ctx.discord.channel_error = None
        await admin.tick()
        assert admin.ctx.discord.titles == ["Offer 1"]

    asyncio.run(run())


def test_stale_offers_are_refreshed_and_never_posted(monkeypatch):
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.start()
        await admin.skill._sync_offers(admin.ctx)
        later = time.time() + 2 * DAY_SECONDS
        monkeypatch.setattr(time, "time", lambda: later)

        admin.ctx.http.status = 500
        await admin.tick()
        assert admin.ctx.discord.sent == []
        assert await admin.last_reason() == "offers-stale"

        admin.ctx.http.status = 200
        admin.ctx.http.rows = [row(2)]
        await admin.tick()
        assert admin.ctx.discord.titles == ["Offer 2"]

    asyncio.run(run())


def test_paused_or_deleted_category_posts_nothing():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.start()
        job = SimpleNamespace(payload={"categoryId": "gaming"})
        await admin.set_active(categoryId="gaming", active=False)
        assert JOB not in admin.ctx.scheduler.jobs
        await admin.skill._execute_category(admin.ctx, job)
        await admin.delete(categoryId="gaming")
        await admin.skill._execute_category(admin.ctx, job)

        assert admin.ctx.discord.sent == []

    asyncio.run(run())


def test_recreated_category_repeats_nothing():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.run_now(categoryId="gaming")
        await admin.delete(categoryId="gaming")
        await admin.create()

        assert (await admin.run_now(categoryId="gaming"))["reason"] == "all-posted"

    asyncio.run(run())


def test_scheduler_follows_changes_of_an_active_category():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        await admin.start()
        await admin.save(categoryId="gaming", intervalSeconds=3600)
        assert admin.ctx.scheduler.jobs[JOB]["schedule"]["seconds"] == 3600
        with pytest.raises(ValueError, match="channel"):
            await admin.save(categoryId="gaming", channelId=None)

        file = (await admin.export(categoryId="gaming"))["file"]
        await admin.import_(file=file)
        assert JOB not in admin.ctx.scheduler.jobs

    asyncio.run(run())


def test_failed_scheduling_leaves_the_category_paused():
    async def run():
        admin = Admin(row(1))
        await admin.create()
        admin.ctx.scheduler.error = RuntimeError("scheduler down")
        with pytest.raises(RuntimeError):
            await admin.start()
        assert (await admin.get(categoryId="gaming"))["category"]["enabled"] is False

    asyncio.run(run())
