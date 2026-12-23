import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from skill_runtime import ExternalHttpResponse

from gamerhq_skill_awin_affiliate import AwinAffiliateSkill
from gamerhq_skill_awin_affiliate.offer_library import (
    OFFER_MAX_AGE_SECONDS,
    OFFER_SYNC_JOB_KEY,
    OFFERS_KEY,
    OfferLibrary,
    offer_page,
)
from gamerhq_skill_awin_affiliate.offer_posting import render_offer
from gamerhq_skill_awin_affiliate.offers import Offer, OfferType
from gamerhq_skill_awin_affiliate.posting import DEFAULT_DISCLOSURE
from gamerhq_skill_awin_affiliate.setup import ACCESS_TOKEN_SECRET, SETTINGS_KEY

TOKEN = "fake-token-for-tests"
HOST_VALUE_LIMIT = 64 * 1024


class Storage:
    def __init__(self):
        self.values = {}
        self.fail_on = None

    async def get(self, key):
        value = self.values.get(key)
        return None if value is None else json.loads(value)

    async def set(self, key, value):
        if key == self.fail_on:
            raise RuntimeError("storage failed")
        encoded = json.dumps(value, ensure_ascii=False)
        assert len(encoded.encode()) <= HOST_VALUE_LIMIT
        self.values[key] = encoded


class Secrets(Storage):
    async def get(self, key):
        return self.values.get(key)

    async def delete(self, key):
        self.values.pop(key, None)


class Audit:
    def __init__(self):
        self.calls = []

    async def write(self, **kwargs):
        self.calls.append(kwargs)


class Scheduler:
    def __init__(self):
        self.jobs = {}

    async def upsert_job(self, *, key, **kwargs):
        self.jobs[key] = kwargs

    async def remove_job(self, *, key):
        self.jobs.pop(key, None)


class Http:
    """Answers every request with the current rows, or raises the given error."""

    def __init__(self):
        self.rows = []
        self.status = 200
        self.calls = 0

    async def request(self, **kwargs):
        self.calls += 1
        await asyncio.sleep(0)
        return ExternalHttpResponse(self.status, {}, json.dumps({"data": self.rows}))


class Context:
    def __init__(self):
        self.guild_id = 1
        self.storage = Storage()
        self.secrets = Secrets()
        self.secrets.values[ACCESS_TOKEN_SECRET] = TOKEN
        self.audit = Audit()
        self.scheduler = Scheduler()
        self.http = Http()
        self.select_publisher("20")

    def select_publisher(self, publisher_id):
        self.storage.values[SETTINGS_KEY] = json.dumps(
            {"publisherId": publisher_id, "publisherName": "GamerHQ"}
        )


def row(promotion_id, *, advertiser=10, kind="promotion", end="2099-01-01T00:00:00", **changes):
    return {
        "promotionId": promotion_id,
        "type": kind,
        "advertiser": {"id": advertiser, "name": "Pixel Shop", "joined": True},
        "title": f"Offer {promotion_id}",
        "startDate": "2026-01-01T00:00:00",
        "endDate": end,
        "urlTracking": "https://www.awin1.com/cread.php?awinmid=10",
        "regions": {"all": True},
        **changes,
    }


def ids(offers):
    return [offer.id for offer in offers]


def test_refresh_replaces_offers_and_reports_changes():
    async def run():
        ctx = Context()
        library = OfferLibrary(ctx)
        ctx.http.rows = [row(1), row(2)]
        first = await library.sync(now=100)
        ctx.http.rows = [row(2), row(3), row(4, title=None)]
        second = await library.sync(now=200)

        assert first == {"found": 2, "new": 2, "removed": 0, "skipped": 0, "syncedAt": 100}
        assert second == {"found": 2, "new": 1, "removed": 1, "skipped": 1, "syncedAt": 200}
        assert ids(await library.load()) == ["2", "3"]

    asyncio.run(run())


def test_large_listings_respect_the_host_limit_per_key():
    async def run():
        ctx = Context()
        ctx.http.rows = [row(number, terms="ä" * 2000) for number in range(60)]
        library = OfferLibrary(ctx)
        await library.sync(now=100)

        assert len(await library.load()) == 60
        assert json.loads(ctx.storage.values[OFFERS_KEY])["chunks"] > 1

    asyncio.run(run())


def test_interrupted_or_failed_refresh_keeps_the_previous_offers():
    async def run():
        ctx = Context()
        library = OfferLibrary(ctx)
        ctx.http.rows = [row(1)]
        await library.sync(now=100)

        ctx.http.rows = [row(2)]
        ctx.storage.fail_on = OFFERS_KEY
        with pytest.raises(RuntimeError):
            await library.sync(now=200)
        ctx.storage.fail_on = None
        assert ids(await library.load()) == ["1"]

        ctx.http.status = 401
        with pytest.raises(ValueError) as error:
            await library.sync(now=300)
        status = await library.status(now=300)
        assert ids(await library.load()) == ["1"]
        assert status["syncedAt"] == 100
        assert "rejected the access token" in status["lastError"]
        assert TOKEN not in str(error.value) + str(ctx.storage.values)

        ctx.http.status = 200
        await library.sync(now=400)
        assert (await library.status(now=400))["lastError"] is None

    asyncio.run(run())


def test_unreadable_stored_offers_are_replaced_by_the_next_refresh():
    async def run():
        ctx = Context()
        library = OfferLibrary(ctx)
        ctx.http.rows = [row(1)]
        await library.sync(now=100)
        ctx.storage.values["offers.v1:a:0"] = '"broken"'
        with pytest.raises(ValueError, match="Stored Awin offers are invalid"):
            await library.load()

        await library.sync(now=200)
        assert ids(await library.load()) == ["1"]

    asyncio.run(run())


def test_offers_of_another_publisher_are_never_used():
    async def run():
        ctx = Context()
        library = OfferLibrary(ctx)
        ctx.http.rows = [row(1)]
        await library.sync(now=100)

        ctx.select_publisher("21")
        assert await library.load() == []
        assert (await library.status(now=100))["stale"] is True

    asyncio.run(run())


def test_status_becomes_stale_after_a_day_without_refresh():
    async def run():
        ctx = Context()
        library = OfferLibrary(ctx)
        await library.sync(now=100)

        assert not (await library.status(now=100 + OFFER_MAX_AGE_SECONDS))["stale"]
        assert (await library.status(now=101 + OFFER_MAX_AGE_SECONDS))["stale"]

    asyncio.run(run())


def test_page_hides_expired_offers_and_filters():
    def offer(offer_id, **changes):
        values = {
            "id": offer_id,
            "advertiser_id": "10",
            "advertiser_name": None,
            "type": OfferType.PROMOTION,
            "title": "Sale",
            "tracking_url": "https://www.awin1.com/cread.php",
            "all_regions": True,
            **changes,
        }
        return Offer(**values)

    offers = [
        offer("open"),
        offer("late", ends_at=300),
        offer("soon", ends_at=200, type=OfferType.VOUCHER, advertiser_id="11"),
        offer("expired", ends_at=100),
        offer("german", ends_at=400, all_regions=False, region_codes=("DE",)),
    ]

    def listed(**filters):
        return [item["id"] for item in offer_page(offers, now=150, **filters)["items"]]

    assert listed() == ["soon", "late", "german", "open"]
    assert listed(offer_type=OfferType.VOUCHER) == ["soon"]
    assert listed(advertiser_id="11") == ["soon"]
    assert listed(region_code="GB") == ["soon", "late", "open"]
    assert listed(offset=1, limit=2) == ["late", "german"]
    with pytest.raises(ValueError):
        offer_page(offers, now=150, limit=26)


def test_rendered_offer_shows_disclosure_and_only_supplied_facts():
    offer = Offer(
        id="1",
        advertiser_id="10",
        advertiser_name="Pixel Shop",
        type=OfferType.VOUCHER,
        title="T" * 300,
        description="All controllers",
        terms="Once per customer",
        voucher_code="PIXEL10",
        ends_at=1798761599,
        region_codes=("AT", "DE"),
        tracking_url="https://www.awin1.com/cread.php",
    )
    full = render_offer(offer)
    minimal = render_offer(
        Offer("2", "10", None, OfferType.PROMOTION, "Sale", "https://www.awin1.com/x")
    )

    assert len(full["embed"]["title"]) == 256
    assert [(field["name"], field["value"]) for field in full["embed"]["fields"]] == [
        ("Code", "`PIXEL10`"),
        ("Valid until", "<t:1798761599:f>"),
        ("Available in", "AT, DE"),
        ("Terms", "Once per customer"),
    ]
    assert minimal["embed"] == {"title": "Sale", "fields": []}
    for rendered in (full, minimal):
        assert DEFAULT_DISCLOSURE in rendered["content"]
        assert rendered["linkButtons"][0]["label"] == "View offer"


def test_management_flow_refreshes_lists_previews_and_stops_on_disconnect():
    async def run():
        ctx = Context()
        skill = AwinAffiliateSkill()
        ctx.http.rows = [
            row(1),
            row(2, kind="voucher", voucher={"code": "PIXEL10"}),
            row(3, end="2026-01-02T00:00:00"),
        ]
        sync = await skill._manage_offers_sync(ctx, {})
        listing = await skill._manage_offers_list(ctx, {"type": "voucher", "regionCode": "de"})
        preview = await skill._manage_offers_preview(ctx, {"offerId": "2"})

        assert sync["sync"]["found"] == 3
        assert ctx.scheduler.jobs[OFFER_SYNC_JOB_KEY]["schedule"]["seconds"] == 6 * 60 * 60
        assert [item["id"] for item in listing["offers"]["items"]] == ["2"]
        assert listing["status"]["stale"] is False
        assert preview["preview"]["embed"]["fields"][0]["value"] == "`PIXEL10`"
        for payload in ({}, {"offerId": "3"}, {"offerId": "missing"}):
            with pytest.raises(ValueError):
                await skill._manage_offers_preview(ctx, payload)
        with pytest.raises(ValueError, match="promotion or voucher"):
            await skill._manage_offers_list(ctx, {"type": "banner"})
        assert TOKEN not in str(ctx.audit.calls)

        await skill._manage_setup_disconnect(ctx, {})
        assert OFFER_SYNC_JOB_KEY not in ctx.scheduler.jobs
        assert (await skill._manage_offers_list(ctx, {}))["offers"]["items"] == []
        calls = ctx.http.calls
        await skill._execute_offer_sync(ctx, SimpleNamespace(payload={}))
        assert ctx.http.calls == calls

    asyncio.run(run())


def test_scheduled_refresh_updates_offers_and_parallel_refreshes_are_serialized():
    async def run():
        ctx = Context()
        skill = AwinAffiliateSkill()
        ctx.http.rows = [row(1)]
        job = SimpleNamespace(payload={})
        await asyncio.gather(
            skill._execute_offer_sync(ctx, job), skill._execute_offer_sync(ctx, job)
        )

        assert ids(await OfferLibrary(ctx).load()) == ["1"]
        assert ctx.http.calls == 2
        status = await OfferLibrary(ctx).status(now=int(time.time()))
        assert status["stale"] is False

    asyncio.run(run())
