from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
import time
from typing import Any

from skill_runtime import (
    HostPermissionDeniedError,
    ManagementApiContract,
    ManagementConflictError,
    ResourceNotFoundError,
)

from .categories import Category, CategoryStore, export_file, parse_file, parse_settings
from .category_posting import (
    CATEGORY_HANDLER_ID,
    CATEGORY_HISTORY_KEY,
    Choice,
    PostLedger,
    PostLedgerStore,
    PostRecord,
    append_category_history,
    category_history,
    category_job_key,
    choose_offer,
    preview_token,
)
from .offer_library import OfferLibrary
from .offer_posting import render_offer
from .offers import Offer

CATEGORIES_LIST_API = "awin-affiliate.categories.list.v1"
CATEGORIES_GET_API = "awin-affiliate.categories.get.v1"
CATEGORIES_SAVE_API = "awin-affiliate.categories.save.v1"
CATEGORIES_DELETE_API = "awin-affiliate.categories.delete.v1"
CATEGORIES_EXPORT_API = "awin-affiliate.categories.export.v1"
CATEGORIES_IMPORT_API = "awin-affiliate.categories.import.v1"
CATEGORIES_PREVIEW_NEXT_API = "awin-affiliate.categories.preview-next.v1"
CATEGORIES_SET_ACTIVE_API = "awin-affiliate.categories.set-active.v1"
CATEGORIES_RUN_NOW_API = "awin-affiliate.categories.run-now.v1"
CATEGORIES_HISTORY_API = "awin-affiliate.categories.history.v1"

CATEGORY_CONTRACTS = (
    ManagementApiContract(CATEGORIES_LIST_API, "List offer categories."),
    ManagementApiContract(CATEGORIES_GET_API, "Read one offer category."),
    ManagementApiContract(CATEGORIES_SAVE_API, "Create a paused offer category or edit an existing one."),
    ManagementApiContract(CATEGORIES_DELETE_API, "Delete an offer category."),
    ManagementApiContract(CATEGORIES_EXPORT_API, "Export one offer category as a versioned JSON file."),
    ManagementApiContract(CATEGORIES_IMPORT_API, "Import one offer category file as a paused category."),
    ManagementApiContract(CATEGORIES_PREVIEW_NEXT_API, "Preview the next post of an offer category without sending it."),
    ManagementApiContract(CATEGORIES_SET_ACTIVE_API, "Start an offer category after a preview, or pause it."),
    ManagementApiContract(CATEGORIES_RUN_NOW_API, "Post the next offer of a category immediately."),
    ManagementApiContract(CATEGORIES_HISTORY_API, "Read recent posts and failures of one offer category."),
)


class CategoryManagement:
    """Management handlers for offer categories, mixed into the Skill."""

    def __init__(self) -> None:
        super().__init__()
        self._category_locks: dict[int, asyncio.Lock] = {}

    def _category_lock(self, guild_id: int) -> asyncio.Lock:
        return self._category_locks.setdefault(guild_id, asyncio.Lock())

    def _register_categories(self, ctx) -> None:
        ctx.management.expose(CATEGORIES_LIST_API, self._manage_categories_list)
        ctx.management.expose(CATEGORIES_GET_API, self._manage_categories_get)
        ctx.management.expose(CATEGORIES_SAVE_API, self._manage_categories_save)
        ctx.management.expose(CATEGORIES_DELETE_API, self._manage_categories_delete)
        ctx.management.expose(CATEGORIES_EXPORT_API, self._manage_categories_export)
        ctx.management.expose(CATEGORIES_IMPORT_API, self._manage_categories_import)
        ctx.management.expose(CATEGORIES_PREVIEW_NEXT_API, self._manage_categories_preview_next)
        ctx.management.expose(CATEGORIES_SET_ACTIVE_API, self._manage_categories_set_active)
        ctx.management.expose(CATEGORIES_RUN_NOW_API, self._manage_categories_run_now)
        ctx.management.expose(CATEGORIES_HISTORY_API, self._manage_categories_history)
        ctx.scheduler.register_handler(CATEGORY_HANDLER_ID, self._execute_category)

    async def _manage_categories_list(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"categories": [item.to_dict() for item in await CategoryStore(ctx).all()]}

    async def _manage_categories_get(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        category = await CategoryStore(ctx).get(payload.get("categoryId"))
        ledger = await PostLedgerStore(ctx).load(category.id)
        return {
            "category": category.to_dict(),
            "status": {
                "postsLast24Hours": ledger.posts_last_day(int(time.time())),
                "lastPostAt": ledger.records[-1].posted_at if ledger.records else None,
                "lastRun": ledger.last_run,
            },
        }

    async def _manage_categories_save(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        values = dict(payload)
        category_id = values.pop("categoryId", None)
        has_channel = "channelId" in values
        channel_id = values.pop("channelId", None)
        if channel_id is not None:
            if isinstance(channel_id, bool) or not isinstance(channel_id, int):
                raise ValueError("channelId must be an integer.")
            channel_id = await self._validated_post_channel(ctx, channel_id)
        if "id" in values:
            raise ValueError("Use categoryId to name the category.")

        async with self._category_lock(ctx.guild_id):
            store = CategoryStore(ctx)
            current = await store.get(category_id) if category_id in await store.ids() else None
            category = parse_settings({**values, "id": category_id}, base=current)
            if has_channel:
                category = replace(category, channel_id=channel_id)
            await self._store_category(ctx, store, current, category)
        await ctx.audit.write(action="awin.category-saved", target=category.id)
        return {"category": category.to_dict(), "created": current is None}

    async def _manage_categories_delete(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        async with self._category_lock(ctx.guild_id):
            store = CategoryStore(ctx)
            category = await store.get(payload.get("categoryId"))
            await self._remove_category(ctx, store, category)
        await ctx.audit.write(action="awin.category-deleted", target=category.id)
        return {"deleted": True, "categoryId": category.id}

    async def _manage_categories_export(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        category = await CategoryStore(ctx).get(payload.get("categoryId"))
        return {"fileName": f"{category.id}.json", "file": export_file(category)}

    async def _manage_categories_import(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            imported = parse_file(payload.get("file"))
        except ValueError as exc:
            # The host hides the text of an exception. Whoever edited the file needs it.
            return {"imported": False, "error": str(exc)}
        async with self._category_lock(ctx.guild_id):
            store = CategoryStore(ctx)
            current = await store.get(imported.id) if imported.id in await store.ids() else None
            # The file knows no channel. An import always waits for a new preview.
            category = replace(
                imported, channel_id=current.channel_id if current else None, enabled=False
            )
            await self._store_category(ctx, store, current, category)
        await ctx.audit.write(
            action="awin.category-imported",
            target=category.id,
            metadata={"partners": len(category.partners), "created": current is None},
        )
        return {"imported": True, "category": category.to_dict(), "created": current is None}

    async def _store_category(
        self, ctx, store: CategoryStore, current: Category | None, category: Category
    ) -> None:
        """Save a category and keep its scheduler job in step. Needs the category lock."""
        if category.enabled and category.channel_id is None:
            raise ValueError("An active category needs a channel. Pause it first.")
        await store.save(category)
        was_enabled = current is not None and current.enabled
        if not category.enabled:
            # If this fails the category stays paused, because each run checks the state.
            if was_enabled:
                await ctx.scheduler.remove_job(key=category_job_key(category.id))
            return
        # Saving a text must not restart the waiting time.
        if was_enabled and current.interval_seconds == category.interval_seconds:
            return
        try:
            await ctx.scheduler.upsert_job(
                key=category_job_key(category.id),
                handler_id=CATEGORY_HANDLER_ID,
                schedule={"type": "interval", "seconds": category.interval_seconds},
                payload={"categoryId": category.id},
            )
        except Exception:
            await store.save(current)
            raise

    async def _remove_category(self, ctx, store: CategoryStore, category: Category) -> None:
        # The posts stay on record, so a new category with this id repeats nothing.
        await store.delete(category.id)
        await ctx.scheduler.remove_job(key=category_job_key(category.id))

    async def _next_offer(
        self, ctx, category: Category, offers: list[Offer], ledger: PostLedger, now: int
    ) -> Choice:
        channel_records: list[PostRecord] = []
        if category.channel_id is not None:
            ledgers = PostLedgerStore(ctx)
            for category_id in await CategoryStore(ctx).ids():
                if category_id != category.id:
                    channel_records += [
                        record
                        for record in (await ledgers.load(category_id)).records
                        if record.channel_id == category.channel_id
                    ]
        return choose_offer(category, offers, ledger, now=now, channel_records=channel_records)

    async def _manage_categories_preview_next(
        self, ctx, payload: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        now = int(time.time())
        library = OfferLibrary(ctx)
        async with self._category_lock(ctx.guild_id):
            category = await CategoryStore(ctx).get(payload.get("categoryId"))
            ledger = await PostLedgerStore(ctx).load(category.id)
            choice = await self._next_offer(ctx, category, await library.load(), ledger, now)
        can_start = category.channel_id is not None and bool(category.advertiser_ids)
        return {
            "category": category.to_dict(),
            "offer": choice.offer.to_dict() if choice.offer else None,
            "preview": render_offer(choice.offer) if choice.offer else None,
            "reason": choice.reason,
            "available": choice.available,
            "offerStatus": await library.status(now=now),
            "confirmPayload": {
                "categoryId": category.id,
                "active": True,
                "previewToken": preview_token(category),
            }
            if can_start
            else None,
        }

    async def _manage_categories_set_active(
        self, ctx, payload: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        active = payload.get("active")
        if not isinstance(active, bool):
            raise ValueError("active must be a boolean.")
        if active:
            category = await CategoryStore(ctx).get(payload.get("categoryId"))
            if category.channel_id is None:
                raise ValueError("Select a channel for this category first.")
            if not category.advertiser_ids:
                raise ValueError("Add a partner of an active partner group first.")
            await self._validated_post_channel(ctx, category.channel_id)
        async with self._category_lock(ctx.guild_id):
            store = CategoryStore(ctx)
            current = await store.get(payload.get("categoryId"))
            if active and payload.get("previewToken") != preview_token(current):
                raise ManagementConflictError("Preview the current settings of this category before starting it.")
            category = replace(current, enabled=active)
            await self._store_category(ctx, store, current, category)
        if active and not current.enabled:
            await self._keep_offers_refreshed(ctx)
        await ctx.audit.write(
            action="awin.category-started" if active else "awin.category-paused",
            target=category.id,
        )
        return {"category": category.to_dict()}

    async def _manage_categories_run_now(
        self, ctx, payload: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        category = await CategoryStore(ctx).get(payload.get("categoryId"))
        if category.channel_id is None:
            raise ValueError("Select a channel for this category first.")
        return await self._run_category(ctx, category.id, scheduled=False)

    async def _manage_categories_history(
        self, ctx, payload: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        category = await CategoryStore(ctx).get(payload.get("categoryId"))
        limit = payload.get("limit", 25)
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise ValueError("limit must be an integer.")
        rows = category_history(
            await ctx.storage.get(CATEGORY_HISTORY_KEY), category_id=category.id, limit=limit
        )
        return {"categoryId": category.id, "history": rows}

    async def _execute_category(self, ctx, job) -> None:
        category_id = str(job.payload.get("categoryId") or "")
        if category_id not in await CategoryStore(ctx).ids():
            return
        # Failures are recorded for the owner and the next interval tries again.
        await self._run_category(ctx, category_id, scheduled=True)

    async def _offers_are_current(self, ctx) -> bool:
        library = OfferLibrary(ctx)
        if not (await library.status(now=int(time.time())))["stale"]:
            return True
        try:
            await self._sync_offers(ctx)
            await self._keep_offers_refreshed(ctx)
        except Exception:
            # The library stored a safe error text for the status.
            return False
        return True

    async def _run_category(self, ctx, category_id: str, *, scheduled: bool) -> dict[str, Any]:
        category = await CategoryStore(ctx).get(category_id)
        if scheduled and not category.enabled:
            return _result(category_id, "inactive")
        if not await self._offers_are_current(ctx):
            return await self._finish_run(ctx, category_id, "skipped", "offers-stale")
        try:
            # Checked before an offer is reserved, so a missing permission uses up none.
            await self._validated_post_channel(ctx, category.channel_id)
        except Exception:
            return await self._finish_run(ctx, category_id, "failed", "channel-unavailable")

        now = int(time.time())
        async with self._category_lock(ctx.guild_id):
            store = CategoryStore(ctx)
            if category_id not in await store.ids():
                return _result(category_id, "inactive")
            current = await store.get(category_id)
            if (scheduled and not current.enabled) or current.channel_id != category.channel_id:
                return _result(category_id, "inactive")
            category = current
            ledgers = PostLedgerStore(ctx)
            ledger = await ledgers.load(category_id)
            offers = await OfferLibrary(ctx).load()
            choice = await self._next_offer(ctx, category, offers, ledger, now)
            offer, reason = choice.offer, choice.reason
            if offer is not None:
                record = PostRecord.of(offer, channel_id=category.channel_id, now=now)
                if ledger.add(record, listed_ids={item.id for item in offers}):
                    # Saved before sending: after a crash the offer is skipped, not repeated.
                    await ledgers.save(category_id, ledger)
                else:
                    offer, reason = None, "record-full"
        if offer is None:
            return await self._finish_run(ctx, category_id, "skipped", reason)

        rendered = render_offer(offer)
        try:
            message_id = await ctx.discord.send_message(
                channel_id=category.channel_id,
                content=rendered["content"],
                embed=rendered["embed"],
                allowed_mentions=None,
                link_buttons=rendered["linkButtons"],
            )
        except (HostPermissionDeniedError, ResourceNotFoundError):
            # Discord refused the message, so this offer may be tried again.
            return await self._finish_run(
                ctx, category_id, "failed", "channel-unavailable", offer=offer, release=record
            )
        except Exception:
            # The message may have arrived. The offer stays on record to avoid a double post.
            return await self._finish_run(
                ctx, category_id, "failed", "discord-send-failed", offer=offer,
                channel_id=category.channel_id,
            )
        result = await self._finish_run(
            ctx, category_id, "sent", None, offer=offer, channel_id=category.channel_id,
            message_id=message_id,
        )
        await ctx.audit.write(
            action="awin.category-posted",
            target=category_id,
            metadata={
                "offerId": offer.id,
                "channelId": category.channel_id,
                "messageId": message_id,
            },
        )
        return result

    async def _finish_run(
        self,
        ctx,
        category_id: str,
        outcome: str,
        reason: str | None,
        *,
        offer: Offer | None = None,
        channel_id: int | None = None,
        message_id: int | None = None,
        release: PostRecord | None = None,
    ) -> dict[str, Any]:
        now = int(time.time())
        async with self._category_lock(ctx.guild_id):
            ledgers = PostLedgerStore(ctx)
            ledger = await ledgers.load(category_id)
            still_unavailable = (
                reason == "channel-unavailable"
                and (ledger.last_run or {}).get("reason") == reason
            )
            if release in ledger.records:
                ledger.records.remove(release)
            ledger.last_run = {"at": now, "outcome": outcome, "reason": reason}
            await ledgers.save(category_id, ledger)
            # A run without a post is normal and only shown as the last run. A channel that
            # stays unavailable is recorded once instead of filling the history.
            if outcome != "skipped" and not still_unavailable:
                history = append_category_history(
                    await ctx.storage.get(CATEGORY_HISTORY_KEY),
                    {
                        "categoryId": category_id,
                        "outcome": outcome,
                        "occurredAt": now,
                        "offerId": offer.id if offer else None,
                        "title": offer.title[:100] if offer else None,
                        "channelId": channel_id,
                        "messageId": message_id,
                        "reason": reason,
                    },
                )
                await ctx.storage.set(CATEGORY_HISTORY_KEY, history)
        return _result(category_id, reason, offer=offer, message_id=message_id)


def _result(
    category_id: str,
    reason: str | None,
    *,
    offer: Offer | None = None,
    message_id: int | None = None,
) -> dict[str, Any]:
    return {
        "sent": message_id is not None,
        "categoryId": category_id,
        "reason": reason,
        "offerId": offer.id if offer else None,
        "messageId": message_id,
    }
