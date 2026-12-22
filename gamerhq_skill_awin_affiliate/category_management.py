from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from skill_runtime import ManagementApiContract

from .categories import Category, CategoryStore, export_file, parse_file, parse_settings

CATEGORIES_LIST_API = "awin-affiliate.categories.list.v1"
CATEGORIES_GET_API = "awin-affiliate.categories.get.v1"
CATEGORIES_SAVE_API = "awin-affiliate.categories.save.v1"
CATEGORIES_DELETE_API = "awin-affiliate.categories.delete.v1"
CATEGORIES_EXPORT_API = "awin-affiliate.categories.export.v1"
CATEGORIES_IMPORT_API = "awin-affiliate.categories.import.v1"

CATEGORY_CONTRACTS = (
    ManagementApiContract(CATEGORIES_LIST_API, "List offer categories."),
    ManagementApiContract(CATEGORIES_GET_API, "Read one offer category."),
    ManagementApiContract(CATEGORIES_SAVE_API, "Create a paused offer category or edit an existing one."),
    ManagementApiContract(CATEGORIES_DELETE_API, "Delete an offer category."),
    ManagementApiContract(CATEGORIES_EXPORT_API, "Export one offer category as a versioned JSON file."),
    ManagementApiContract(CATEGORIES_IMPORT_API, "Import one offer category file as a paused category."),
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

    async def _manage_categories_list(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"categories": [item.to_dict() for item in await CategoryStore(ctx).all()]}

    async def _manage_categories_get(self, ctx, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        category = await CategoryStore(ctx).get(payload.get("categoryId"))
        return {"category": category.to_dict()}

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
        await store.save(category)

    async def _remove_category(self, ctx, store: CategoryStore, category: Category) -> None:
        await store.delete(category.id)
