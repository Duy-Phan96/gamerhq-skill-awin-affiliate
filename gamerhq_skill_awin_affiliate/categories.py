"""Offer categories: which partners belong together and how they are posted."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
import re
from typing import Any

CATEGORIES_KEY = "categories.v1"
CATEGORY_FILE_FORMAT = "awin-affiliate-category"
CATEGORY_FILE_VERSION = 1
MAX_CATEGORIES = 20
MAX_PARTNERS = 100
MAX_NAME_LENGTH = 80
MIN_INTERVAL_SECONDS = 15 * 60
MAX_INTERVAL_SECONDS = 7 * 24 * 60 * 60
DEFAULT_INTERVAL_SECONDS = 4 * 60 * 60
MAX_POSTS_PER_DAY = 24
DEFAULT_POSTS_PER_DAY = 3
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_REGION = re.compile(r"[A-Z]{2}")


class PartnerGroup(StrEnum):
    INTERNATIONAL = "international"
    GERMAN = "german"

    @classmethod
    def suggest(cls, country_code: str | None) -> PartnerGroup | None:
        """Suggest a group from the primary region that Awin reports for a partner."""
        if not country_code:
            return None
        return cls.GERMAN if country_code.upper() == "DE" else cls.INTERNATIONAL


@dataclass(frozen=True, slots=True)
class CategoryPartner:
    advertiser_id: str
    name: str | None = None
    group: PartnerGroup = PartnerGroup.INTERNATIONAL

    def to_dict(self) -> dict[str, Any]:
        return {"advertiserId": self.advertiser_id, "name": self.name, "group": self.group.value}


@dataclass(frozen=True, slots=True)
class Category:
    id: str
    name: str
    partners: tuple[CategoryPartner, ...] = ()
    groups: tuple[PartnerGroup, ...] = (PartnerGroup.INTERNATIONAL,)
    region_codes: tuple[str, ...] = ()
    vouchers_only: bool = False
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS
    max_posts_per_day: int = DEFAULT_POSTS_PER_DAY
    channel_id: int | None = None
    enabled: bool = False

    @property
    def advertiser_ids(self) -> frozenset[str]:
        """Partners whose group is switched on for this category."""
        return frozenset(item.advertiser_id for item in self.partners if item.group in self.groups)

    def settings(self) -> dict[str, Any]:
        """Everything that can be moved to another server."""
        return {
            "id": self.id,
            "name": self.name,
            "partners": [partner.to_dict() for partner in self.partners],
            "groups": [group.value for group in self.groups],
            "regionCodes": list(self.region_codes),
            "vouchersOnly": self.vouchers_only,
            "intervalSeconds": self.interval_seconds,
            "maxPostsPerDay": self.max_posts_per_day,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.settings(), "channelId": self.channel_id, "enabled": self.enabled}


_SETTING_FIELDS = frozenset(Category("x", "x").settings())


def parse_settings(value: Mapping[str, Any], *, base: Category | None = None) -> Category:
    """Validate category settings. Fields that are left out keep the values of ``base``."""
    unknown = set(value) - _SETTING_FIELDS
    if unknown:
        raise ValueError(f"Unknown category fields: {', '.join(sorted(map(str, unknown)))}.")
    category_id = value.get("id", base.id if base else None)
    if not isinstance(category_id, str) or not _ID.fullmatch(category_id):
        raise ValueError(
            "The category id must use 1-32 lowercase letters, digits or hyphens, such as gaming."
        )
    base = base or Category(id=category_id, name="")
    changes: dict[str, Any] = {"id": category_id}

    name = value.get("name", base.name)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME_LENGTH:
        raise ValueError(f"The category name must be 1-{MAX_NAME_LENGTH} characters.")
    changes["name"] = name.strip()
    if "partners" in value:
        changes["partners"] = _partners(value["partners"])
    if "groups" in value:
        groups = {_group(item) for item in _list(value["groups"], "groups")}
        if not groups:
            raise ValueError("Select at least one partner group.")
        changes["groups"] = tuple(group for group in PartnerGroup if group in groups)
    if "regionCodes" in value:
        codes = {str(item).strip().upper() for item in _list(value["regionCodes"], "regionCodes")}
        if any(not _REGION.fullmatch(code) for code in codes):
            raise ValueError("regionCodes must be two-letter country codes, such as DE.")
        changes["region_codes"] = tuple(sorted(codes))
    if "vouchersOnly" in value:
        if not isinstance(value["vouchersOnly"], bool):
            raise ValueError("vouchersOnly must be a boolean.")
        changes["vouchers_only"] = value["vouchersOnly"]
    if "intervalSeconds" in value:
        changes["interval_seconds"] = _integer(
            value["intervalSeconds"], "intervalSeconds", MIN_INTERVAL_SECONDS, MAX_INTERVAL_SECONDS
        )
    if "maxPostsPerDay" in value:
        changes["max_posts_per_day"] = _integer(
            value["maxPostsPerDay"], "maxPostsPerDay", 1, MAX_POSTS_PER_DAY
        )
    return replace(base, **changes)


def export_file(category: Category) -> dict[str, Any]:
    return {
        "format": CATEGORY_FILE_FORMAT,
        "version": CATEGORY_FILE_VERSION,
        **category.settings(),
    }


def parse_file(value: Any) -> Category:
    """Validate one category file. Every setting is explicit or gets its default."""
    if not isinstance(value, Mapping) or value.get("format") != CATEGORY_FILE_FORMAT:
        raise ValueError("This is not an Awin category file.")
    if type(value.get("version")) is not int or value["version"] != CATEGORY_FILE_VERSION:
        raise ValueError(f"Only category file version {CATEGORY_FILE_VERSION} is supported.")
    return parse_settings(
        {key: item for key, item in value.items() if key not in {"format", "version"}}
    )


def _list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{label} must be a list.")
    return list(value)


def _integer(value: Any, label: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be a whole number from {minimum} to {maximum}.")
    return value


def _group(value: Any) -> PartnerGroup:
    try:
        return PartnerGroup(value)
    except ValueError:
        raise ValueError("A partner group must be international or german.") from None


def _partners(value: Any) -> tuple[CategoryPartner, ...]:
    partners: dict[str, CategoryPartner] = {}
    for item in _list(value, "partners"):
        if not isinstance(item, Mapping) or set(item) - {"advertiserId", "name", "group"}:
            raise ValueError("A partner may only have advertiserId, name and group.")
        advertiser_id = str(item.get("advertiserId") or "").strip()
        if not advertiser_id.isdecimal() or len(advertiser_id) > 20:
            raise ValueError("A partner needs a numeric advertiserId.")
        if advertiser_id in partners:
            raise ValueError(f"Partner {advertiser_id} is listed twice.")
        name = str(item.get("name") or "").strip()[:MAX_NAME_LENGTH] or None
        partners[advertiser_id] = CategoryPartner(
            advertiser_id, name, _group(item.get("group", PartnerGroup.INTERNATIONAL))
        )
    if len(partners) > MAX_PARTNERS:
        raise ValueError(f"A category can have at most {MAX_PARTNERS} partners.")
    return tuple(partners.values())


class CategoryStore:
    """``categories.v1`` lists the ids. Each category has its own key.

    Callers must hold the category lock of the guild while they change something.
    """

    def __init__(self, ctx) -> None:
        self.storage = ctx.storage

    @staticmethod
    def _key(category_id: str) -> str:
        return f"{CATEGORIES_KEY}:{category_id}"

    async def ids(self) -> list[str]:
        raw = await self.storage.get(CATEGORIES_KEY)
        if raw is None:
            return []
        if not isinstance(raw, Mapping) or not isinstance(raw.get("ids"), list):
            raise ValueError("Stored Awin categories are invalid.")
        return [str(item) for item in raw["ids"]]

    async def all(self) -> list[Category]:
        return [await self._read(category_id) for category_id in await self.ids()]

    async def get(self, category_id: Any) -> Category:
        if category_id not in await self.ids():
            raise ValueError("Category was not found.")
        return await self._read(str(category_id))

    async def _read(self, category_id: str) -> Category:
        raw = await self.storage.get(self._key(category_id))
        try:
            values = dict(raw)
            channel_id = values.pop("channelId")
            enabled = values.pop("enabled")
            if not isinstance(enabled, bool) or not isinstance(channel_id, (int, type(None))):
                raise TypeError
            return replace(parse_settings(values), channel_id=channel_id, enabled=enabled)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Stored Awin category is invalid.") from exc

    async def save(self, category: Category) -> None:
        ids = await self.ids()
        if category.id not in ids and len(ids) >= MAX_CATEGORIES:
            raise ValueError(f"At most {MAX_CATEGORIES} categories can be configured.")
        await self.storage.set(self._key(category.id), category.to_dict())
        if category.id not in ids:
            await self._write_ids([*ids, category.id])

    async def delete(self, category_id: str) -> None:
        await self._write_ids([item for item in await self.ids() if item != category_id])
        await self.storage.delete(self._key(category_id))

    async def _write_ids(self, ids: list[str]) -> None:
        await self.storage.set(CATEGORIES_KEY, {"schemaVersion": 1, "ids": sorted(ids)})
