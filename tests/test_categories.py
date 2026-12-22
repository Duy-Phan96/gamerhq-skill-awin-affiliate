import asyncio
import json
from types import SimpleNamespace

import pytest

from gamerhq_skill_awin_affiliate import AwinAffiliateSkill
from gamerhq_skill_awin_affiliate.categories import MAX_CATEGORIES, PartnerGroup, parse_file


class Storage:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        await asyncio.sleep(0)
        value = self.values.get(key)
        return None if value is None else json.loads(value)

    async def set(self, key, value):
        await asyncio.sleep(0)
        self.values[key] = json.dumps(value)

    async def delete(self, key):
        self.values.pop(key, None)


class Audit:
    async def write(self, **kwargs):
        pass


class Scheduler:
    async def remove_job(self, *, key):
        pass


class Discord:
    async def get_channel(self, *, channel_id):
        return SimpleNamespace(id=channel_id, kind="voice" if channel_id == 9 else "text")


class Admin:
    """Calls the category handlers the way the host does."""

    def __init__(self):
        self.skill = AwinAffiliateSkill()
        self.ctx = SimpleNamespace(
            guild_id=1,
            storage=Storage(),
            audit=Audit(),
            scheduler=Scheduler(),
            discord=Discord(),
        )

    def __getattr__(self, action):
        handler = getattr(self.skill, f"_manage_categories_{action.rstrip('_')}")
        return lambda **payload: handler(self.ctx, payload)


GAMING = {
    "categoryId": "gaming",
    "name": "Gaming",
    "partners": [
        {"advertiserId": "10", "name": "Pixel Shop"},
        {"advertiserId": "11", "group": "german"},
    ],
}


def test_new_category_is_paused_and_international_by_default():
    async def run():
        admin = Admin()
        result = await admin.save(**GAMING)
        category = result["category"]

        assert result["created"] is True
        assert category["enabled"] is False
        assert category["channelId"] is None
        assert category["groups"] == ["international"]
        assert (await admin.list())["categories"] == [category]

    asyncio.run(run())


def test_partner_groups_decide_which_partners_are_used():
    file = {
        "format": "awin-affiliate-category",
        "version": 1,
        "id": "gaming",
        "name": "Gaming",
        "partners": GAMING["partners"],
    }

    assert parse_file(file).advertiser_ids == {"10"}
    assert parse_file({**file, "groups": ["german", "international"]}).advertiser_ids == {
        "10",
        "11",
    }


@pytest.mark.parametrize(
    ("country", "group"),
    [("DE", PartnerGroup.GERMAN), ("GB", PartnerGroup.INTERNATIONAL), (None, None)],
)
def test_group_is_suggested_from_the_primary_region(country, group):
    assert PartnerGroup.suggest(country) is group


def test_edit_keeps_settings_that_were_not_sent():
    async def run():
        admin = Admin()
        await admin.save(**GAMING, channelId=5, maxPostsPerDay=7)
        result = await admin.save(categoryId="gaming", vouchersOnly=True)

        assert result["created"] is False
        assert result["category"]["channelId"] == 5
        assert result["category"]["maxPostsPerDay"] == 7
        assert result["category"]["vouchersOnly"] is True
        assert len(result["category"]["partners"]) == 2

    asyncio.run(run())


@pytest.mark.parametrize(
    "changes",
    [
        {"categoryId": "Gaming!"},
        {"name": ""},
        {"partners": [{"advertiserId": "abc"}]},
        {"partners": [{"advertiserId": "1"}, {"advertiserId": "1"}]},
        {"partners": [{"advertiserId": "1", "group": "french"}]},
        {"groups": []},
        {"regionCodes": ["Germany"]},
        {"regionCodes": "DE"},
        {"vouchersOnly": "yes"},
        {"intervalSeconds": 60},
        {"maxPostsPerDay": True},
        {"maxPostsPerDay": 25},
        {"channelId": 9},
        {"channelId": "5"},
        {"enabled": True},
    ],
)
def test_invalid_settings_store_nothing(changes):
    async def run():
        admin = Admin()
        with pytest.raises(ValueError):
            await admin.save(**{**GAMING, **changes})
        assert admin.ctx.storage.values == {}

    asyncio.run(run())


def test_export_can_be_imported_on_another_server():
    async def run():
        source, target = Admin(), Admin()
        await source.save(**GAMING, channelId=5, regionCodes=["de", "US"])
        exported = await source.export(categoryId="gaming")
        file = json.loads(json.dumps(exported["file"]))

        assert exported["fileName"] == "gaming.json"
        assert not {"channelId", "enabled"} & set(file)

        imported = await target.import_(file=file)
        assert imported["created"] is True
        assert imported["category"]["channelId"] is None
        assert imported["category"]["regionCodes"] == ["DE", "US"]
        assert (await target.export(categoryId="gaming"))["file"] == file

    asyncio.run(run())


def test_import_over_an_active_category_pauses_it_and_keeps_the_channel():
    async def run():
        admin = Admin()
        await admin.save(**GAMING, channelId=5)
        key = "categories.v1:gaming"
        stored = json.loads(admin.ctx.storage.values[key])
        admin.ctx.storage.values[key] = json.dumps({**stored, "enabled": True})
        file = (await admin.export(categoryId="gaming"))["file"]

        category = (await admin.import_(file={**file, "name": "Games"}))["category"]

        assert category["name"] == "Games"
        assert category["channelId"] == 5
        assert category["enabled"] is False

    asyncio.run(run())


@pytest.mark.parametrize(
    "changes",
    [
        {"format": "other"},
        {"version": 2},
        {"version": True},
        {"channelId": 5},
        {"name": None},
        {"partners": None},
    ],
)
def test_invalid_file_changes_nothing(changes):
    async def run():
        admin = Admin()
        await admin.save(**GAMING)
        before = dict(admin.ctx.storage.values)
        file = (await admin.export(categoryId="gaming"))["file"]
        result = await admin.import_(file={**file, **changes})
        assert result["imported"] is False
        assert result["error"]
        assert admin.ctx.storage.values == before

    asyncio.run(run())


def test_simultaneous_changes_lose_no_category_and_respect_the_limit():
    async def run():
        admin = Admin()
        names = [f"category-{number}" for number in range(MAX_CATEGORIES)]
        await asyncio.gather(*(admin.save(categoryId=name, name=name) for name in names))
        assert len((await admin.list())["categories"]) == MAX_CATEGORIES
        with pytest.raises(ValueError, match="At most"):
            await admin.save(categoryId="one-more", name="One more")

    asyncio.run(run())


def test_delete_removes_the_category():
    async def run():
        admin = Admin()
        await admin.save(**GAMING)
        await admin.delete(categoryId="gaming")

        assert (await admin.list())["categories"] == []
        assert "categories.v1:gaming" not in admin.ctx.storage.values
        with pytest.raises(ValueError, match="not found"):
            await admin.get(categoryId="gaming")

    asyncio.run(run())
