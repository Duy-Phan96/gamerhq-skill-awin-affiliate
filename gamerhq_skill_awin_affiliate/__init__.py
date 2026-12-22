from dataclasses import replace as _replace

from ._version import __version__
from .awin_api import AwinAccount, AwinApiError, AwinClient, AwinOfferResult, AwinProgramme
from .categories import Category, CategoryPartner, PartnerGroup
from .category_management import (
    CATEGORIES_DELETE_API,
    CATEGORIES_EXPORT_API,
    CATEGORIES_GET_API,
    CATEGORIES_IMPORT_API,
    CATEGORIES_LIST_API,
    CATEGORIES_HISTORY_API,
    CATEGORIES_PREVIEW_NEXT_API,
    CATEGORIES_RUN_NOW_API,
    CATEGORIES_SET_ACTIVE_API,
    CATEGORIES_SAVE_API,
)
from .creative_sources import CreativeSnapshot, CreativeSource, CreativeSourceAuthority
from .hardened_skill import AwinAffiliateSkill as _HardenedAwinAffiliateSkill
from .imports import AwinHtmlCreativeSource, AwinSavedPageCreativeSource, CreativeImportError
from .models import Creative, CreativeState
from .offers import Offer, OfferType
from .sync import CreativeSyncResult, apply_creative_snapshot
from .skill import (
    ADVERTISERS_LIST_API,
    CAMPAIGN_CREATE_API,
    CAMPAIGN_GET_API,
    CAMPAIGN_HISTORY_API,
    CAMPAIGN_PREVIEW_NEXT_API,
    CAMPAIGN_UPDATE_API,
    CAMPAIGN_DELETE_API,
    CAMPAIGN_LIST_API,
    CAMPAIGN_RUN_NOW_API,
    CAMPAIGN_SET_ACTIVE_API,
    DESCRIBE_API,
    DIAGNOSTICS_API,
    GET_CREATIVE_API,
    PREVIEW_CREATIVE_API,
    POST_PREVIEW_API,
    POST_SEND_API,
    SET_ADVERTISER_CREATIVES_ENABLED_API,
    SET_CREATIVES_ENABLED_API,
    IMPORT_HTML_API,
    IMPORT_SAVED_HTML_API,
    SETUP_ACCOUNTS_API,
    SETUP_CONNECT_API,
    SETUP_DISCONNECT_API,
    SETUP_SELECT_PUBLISHER_API,
    SETUP_STATUS_API,
    LIST_CREATIVES_API,
    OFFERS_LIST_API,
    OFFERS_PREVIEW_API,
    OFFERS_SYNC_API,
    SKILL_ID,
    STORAGE_KEY,
    AwinAffiliateSkill as _BaseAwinAffiliateSkill,
)

# Keep every runtime-visible manifest aligned with the single package version
# constant. The release preflight additionally verifies pyproject.toml.
_BaseAwinAffiliateSkill.manifest = _replace(
    _BaseAwinAffiliateSkill.manifest,
    version=__version__,
)
_HardenedAwinAffiliateSkill.manifest = _replace(
    _HardenedAwinAffiliateSkill.manifest,
    version=__version__,
)


class AwinAffiliateSkill(_HardenedAwinAffiliateSkill):
    manifest = _replace(_HardenedAwinAffiliateSkill.manifest, version=__version__)


def create_skill():
    return AwinAffiliateSkill()


__all__ = [
    "CATEGORIES_DELETE_API",
    "CATEGORIES_EXPORT_API",
    "CATEGORIES_GET_API",
    "CATEGORIES_IMPORT_API",
    "CATEGORIES_LIST_API",
    "CATEGORIES_HISTORY_API",
    "CATEGORIES_PREVIEW_NEXT_API",
    "CATEGORIES_RUN_NOW_API",
    "CATEGORIES_SET_ACTIVE_API",
    "CATEGORIES_SAVE_API",
    "Category",
    "CategoryPartner",
    "PartnerGroup",
    "ADVERTISERS_LIST_API",
    "CAMPAIGN_CREATE_API",
    "CAMPAIGN_GET_API",
    "CAMPAIGN_HISTORY_API",
    "CAMPAIGN_PREVIEW_NEXT_API",
    "CAMPAIGN_UPDATE_API",
    "CAMPAIGN_DELETE_API",
    "CAMPAIGN_LIST_API",
    "CAMPAIGN_RUN_NOW_API",
    "CAMPAIGN_SET_ACTIVE_API",
    "AwinAccount",
    "AwinAffiliateSkill",
    "AwinApiError",
    "AwinClient",
    "AwinOfferResult",
    "AwinProgramme",
    "AwinHtmlCreativeSource",
    "AwinSavedPageCreativeSource",
    "Creative",
    "CreativeSnapshot",
    "CreativeSource",
    "CreativeSourceAuthority",
    "CreativeSyncResult",
    "CreativeImportError",
    "CreativeState",
    "Offer",
    "OfferType",
    "apply_creative_snapshot",
    "DESCRIBE_API",
    "DIAGNOSTICS_API",
    "GET_CREATIVE_API",
    "PREVIEW_CREATIVE_API",
    "POST_PREVIEW_API",
    "POST_SEND_API",
    "SET_ADVERTISER_CREATIVES_ENABLED_API",
    "SET_CREATIVES_ENABLED_API",
    "IMPORT_HTML_API",
    "IMPORT_SAVED_HTML_API",
    "SETUP_ACCOUNTS_API",
    "SETUP_CONNECT_API",
    "SETUP_DISCONNECT_API",
    "SETUP_SELECT_PUBLISHER_API",
    "SETUP_STATUS_API",
    "LIST_CREATIVES_API",
    "OFFERS_LIST_API",
    "OFFERS_PREVIEW_API",
    "OFFERS_SYNC_API",
    "SKILL_ID",
    "STORAGE_KEY",
    "__version__",
    "create_skill",
]
