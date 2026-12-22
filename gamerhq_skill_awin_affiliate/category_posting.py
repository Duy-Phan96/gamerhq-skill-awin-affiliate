"""Which offer a category posts next, and the record that prevents double posts."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

from .categories import Category
from .offers import Offer, OfferType

CATEGORY_HANDLER_ID = "awin-affiliate.category.execute.v1"
OFFER_POSTS_KEY = "offer-posts.v1"
CATEGORY_HISTORY_KEY = "category-history.v1"
MAX_HISTORY_ENTRIES = 100
# Keeps one record below the host limit of 64 KiB per key.
MAX_POST_RECORDS = 600
DAY_SECONDS = 24 * 60 * 60
# Partners list the same offer again under a new id. After this time it counts as new.
SAME_CONTENT_SECONDS = 90 * DAY_SECONDS
# An offer that ends within the hour is not worth a post.
MIN_REMAINING_SECONDS = 60 * 60


def category_job_key(category_id: str) -> str:
    return f"category:{category_id}"


def preview_token(category: Category) -> str:
    """Changes with every setting that affects posts, so activation needs a current preview."""
    value = json.dumps([category.settings(), category.channel_id], sort_keys=True)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _content_hash(offer: Offer) -> str:
    value = json.dumps(
        [offer.advertiser_id, offer.title.casefold(), offer.voucher_code], sort_keys=True
    )
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True, slots=True)
class PostRecord:
    offer_id: str
    content_hash: str
    posted_at: int
    advertiser_id: str
    channel_id: int

    @classmethod
    def of(cls, offer: Offer, *, channel_id: int, now: int) -> PostRecord:
        return cls(offer.id, _content_hash(offer), now, offer.advertiser_id, channel_id)

    def blocks(self, offer: Offer, *, now: int) -> bool:
        return self.offer_id == offer.id or (
            now - self.posted_at < SAME_CONTENT_SECONDS
            and self.content_hash == _content_hash(offer)
        )


@dataclass(slots=True)
class PostLedger:
    """Posts of one category and the outcome of its latest run."""

    records: list[PostRecord] = field(default_factory=list)
    last_run: dict[str, Any] | None = None

    def posts_last_day(self, now: int) -> int:
        return sum(now - record.posted_at < DAY_SECONDS for record in self.records)

    def add(self, record: PostRecord, *, listed_ids: Collection[str]) -> bool:
        """Add a record. Returns False if that would forget an offer Awin still lists."""
        if len(self.records) >= MAX_POST_RECORDS:
            for index, old in enumerate(self.records):
                if old.offer_id not in listed_ids:
                    del self.records[index]
                    break
            else:
                return False
        self.records.append(record)
        return True


class PostLedgerStore:
    """One key per category. Callers must hold the category lock of the guild."""

    def __init__(self, ctx) -> None:
        self.storage = ctx.storage

    async def load(self, category_id: str) -> PostLedger:
        raw = await self.storage.get(f"{OFFER_POSTS_KEY}:{category_id}")
        if raw is None:
            return PostLedger()
        try:
            return PostLedger([PostRecord(*row) for row in raw["posts"]], raw.get("lastRun"))
        except (KeyError, TypeError) as exc:
            # Starting over would post everything again.
            raise ValueError("Stored Awin offer posts are invalid.") from exc

    async def save(self, category_id: str, ledger: PostLedger) -> None:
        await self.storage.set(
            f"{OFFER_POSTS_KEY}:{category_id}",
            {
                "schemaVersion": 1,
                "posts": [
                    [
                        record.offer_id,
                        record.content_hash,
                        record.posted_at,
                        record.advertiser_id,
                        record.channel_id,
                    ]
                    for record in ledger.records
                ],
                "lastRun": ledger.last_run,
            },
        )


@dataclass(frozen=True, slots=True)
class Choice:
    offer: Offer | None
    reason: str | None
    available: int


def choose_offer(
    category: Category,
    offers: Iterable[Offer],
    ledger: PostLedger,
    *,
    now: int,
    channel_records: Iterable[PostRecord] = (),
) -> Choice:
    """Pick the next offer.

    ``channel_records`` are posts of other categories in the same channel. The partner whose
    last post is the longest ago comes first, then the offer that ends first.
    """
    if not category.advertiser_ids:
        return Choice(None, "no-partners", 0)
    matching = [
        offer
        for offer in offers
        if offer.advertiser_id in category.advertiser_ids
        and offer.is_live(now)
        and (offer.ends_at is None or offer.ends_at - now >= MIN_REMAINING_SECONDS)
        and (not category.vouchers_only or offer.type is OfferType.VOUCHER)
        and (not category.region_codes or offer.available_in(category.region_codes))
    ]
    if not matching:
        return Choice(None, "no-offers", 0)
    records = [*ledger.records, *channel_records]
    fresh = [
        offer for offer in matching if not any(item.blocks(offer, now=now) for item in records)
    ]
    if not fresh:
        return Choice(None, "all-posted", 0)
    if ledger.posts_last_day(now) >= category.max_posts_per_day:
        return Choice(None, "daily-limit", len(fresh))
    last_post = {record.advertiser_id: record.posted_at for record in ledger.records}
    return Choice(
        min(
            fresh,
            key=lambda offer: (
                last_post.get(offer.advertiser_id, 0),
                offer.ends_at is None,
                offer.ends_at or 0,
                offer.id,
            ),
        ),
        None,
        len(fresh),
    )


def append_category_history(current: Any, entry: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = list(current) if isinstance(current, list) else []
    return [*rows, dict(entry)][-MAX_HISTORY_ENTRIES:]


def category_history(current: Any, *, category_id: str, limit: int) -> list[dict[str, Any]]:
    """Return the newest entries of one category first."""
    if not 1 <= limit <= MAX_HISTORY_ENTRIES:
        raise ValueError(f"History limit must be between 1 and {MAX_HISTORY_ENTRIES}.")
    rows = current if isinstance(current, list) else []
    return [dict(row) for row in reversed(rows) if row.get("categoryId") == category_id][:limit]
