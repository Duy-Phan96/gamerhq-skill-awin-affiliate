"""Persisted offer listing and its refresh from the Awin Offers API."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import json
import time
from typing import Any

from .awin_api import AwinApiError, AwinClient
from .offers import Offer, OfferType
from .setup import ACCESS_TOKEN_SECRET, AwinSetupService

OFFERS_KEY = "offers.v1"
OFFER_SYNC_HANDLER_ID = "awin-affiliate.offers.sync.v1"
OFFER_SYNC_JOB_KEY = "offers:sync"
OFFER_SYNC_INTERVAL_SECONDS = 6 * 60 * 60
# Four missed refreshes. Older data may miss offers that Awin withdrew.
OFFER_MAX_AGE_SECONDS = 24 * 60 * 60
MAX_OFFER_LIST_SIZE = 25
# The host stores at most 64 KiB of JSON per key.
_CHUNK_BYTES = 48 * 1024
_SLOTS = ("a", "b")


def _chunk_key(slot: str, number: int) -> str:
    return f"{OFFERS_KEY}:{slot}:{number}"


def _chunks(offers: Iterable[Offer]) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    size = _CHUNK_BYTES
    for offer in offers:
        row = offer.to_dict()
        row_size = len(json.dumps(row, ensure_ascii=False).encode("utf-8")) + 1
        if size + row_size > _CHUNK_BYTES:
            chunks.append([])
            size = 0
        chunks[-1].append(row)
        size += row_size
    return chunks


class OfferLibrary:
    """Offers of the selected publisher.

    ``offers.v1`` is an index that names the active slot. A refresh writes its
    chunks to the other slot first and then switches the index, so readers never
    see a half-written listing.
    """

    def __init__(self, ctx, *, client: AwinClient | None = None) -> None:
        self.ctx = ctx
        self.setup = AwinSetupService(ctx)
        self.client = client or AwinClient(ctx.http)

    async def _index(self) -> dict[str, Any]:
        raw = await self.ctx.storage.get(OFFERS_KEY)
        return dict(raw) if isinstance(raw, Mapping) else {}

    async def status(self, *, now: int) -> dict[str, Any]:
        index = await self._index()
        publisher_id = (await self.setup.settings()).publisher_id
        current = publisher_id is not None and index.get("publisherId") == publisher_id
        synced_at = index.get("syncedAt") if current else None
        return {
            "syncedAt": synced_at,
            "stale": synced_at is None or now - synced_at > OFFER_MAX_AGE_SECONDS,
            "lastError": index.get("lastError") if current else None,
        }

    async def load(self) -> list[Offer]:
        """Return every stored offer of the selected publisher, also expired ones."""
        index = await self._index()
        publisher_id = (await self.setup.settings()).publisher_id
        # Tracking links credit the publisher they were created for.
        if publisher_id is None or index.get("publisherId") != publisher_id:
            return []
        offers: list[Offer] = []
        for number in range(int(index.get("chunks", 0))):
            rows = await self.ctx.storage.get(_chunk_key(index["slot"], number))
            if not isinstance(rows, list):
                raise ValueError("Stored Awin offers are invalid.")
            offers.extend(Offer.from_dict(row) for row in rows)
        return offers

    async def sync(self, *, now: int | None = None) -> dict[str, Any]:
        token = await self.ctx.secrets.get(ACCESS_TOKEN_SECRET)
        if not token:
            raise ValueError("Connect an Awin account first.")
        publisher_id = (await self.setup.settings()).publisher_id
        if not publisher_id:
            raise ValueError("Select an Awin publisher account first.")
        try:
            result = await self.client.offers(token=token, publisher_id=publisher_id)
        except Exception as exc:
            message = str(exc) if isinstance(exc, AwinApiError) else "Awin could not be reached."
            await self._record_error(publisher_id, message)
            raise
        if (await self.setup.settings()).publisher_id != publisher_id:
            raise ValueError("The Awin publisher changed during the refresh. Please try again.")

        try:
            known = {offer.id for offer in await self.load()}
        except (KeyError, ValueError):
            # Unreadable stored data is replaced by this refresh.
            known = set()
        index = await self._index()
        slot = _SLOTS[1] if index.get("slot") == _SLOTS[0] else _SLOTS[0]
        chunks = _chunks(result.offers)
        for number, rows in enumerate(chunks):
            await self.ctx.storage.set(_chunk_key(slot, number), rows)
        timestamp = int(time.time()) if now is None else int(now)
        await self.ctx.storage.set(
            OFFERS_KEY,
            {
                "schemaVersion": 1,
                "publisherId": publisher_id,
                "slot": slot,
                "chunks": len(chunks),
                "syncedAt": timestamp,
                "lastError": None,
            },
        )
        current = {offer.id for offer in result.offers}
        return {
            "found": len(current),
            "new": len(current - known),
            "removed": len(known - current),
            "skipped": result.skipped,
            "syncedAt": timestamp,
        }

    async def _record_error(self, publisher_id: str, message: str) -> None:
        index = await self._index()
        if index.get("publisherId") != publisher_id:
            index = {"schemaVersion": 1, "publisherId": publisher_id, "chunks": 0}
        await self.ctx.storage.set(OFFERS_KEY, {**index, "lastError": message})


def offer_page(
    offers: Iterable[Offer],
    *,
    now: int,
    advertiser_id: str | None = None,
    offer_type: OfferType | None = None,
    region_code: str | None = None,
    offset: int = 0,
    limit: int = MAX_OFFER_LIST_SIZE,
) -> dict[str, Any]:
    """Return one page of live offers, those ending first at the top."""
    if offset < 0:
        raise ValueError("offset must be non-negative.")
    if not 1 <= limit <= MAX_OFFER_LIST_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_OFFER_LIST_SIZE}.")
    matching = [
        offer
        for offer in offers
        if offer.is_live(now)
        and (advertiser_id is None or offer.advertiser_id == advertiser_id)
        and (offer_type is None or offer.type is offer_type)
        and (region_code is None or offer.available_in((region_code,)))
    ]
    matching.sort(key=lambda offer: (offer.ends_at is None, offer.ends_at or 0, offer.id))
    page = matching[offset : offset + limit]
    return {
        "items": [offer.to_dict() for offer in page],
        "total": len(matching),
        "offset": offset,
        "limit": limit,
        "hasPrevious": offset > 0,
        "hasNext": offset + len(page) < len(matching),
    }
