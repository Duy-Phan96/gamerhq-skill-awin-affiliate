# Storage and public contracts

This document inventories stable identities. Detailed Management API request/response schemas are documented in [Management API contracts](management-api-contracts.md).

## Stable storage keys

### `settings.v1`

Publisher selection.

Does not contain the Awin token.

### `creatives.v1`

Normalized Creative Library.

Includes provider IDs, source, Creative state, user-enabled state and seen/sync timestamps.

### `post-state.v1`

Minimal per-advertiser last-Creative state used by Next selection.

### `campaigns.v1`

Standalone Awin campaign configuration and rotation state.

### `campaign-history.v1`

Bounded recent campaign outcomes.

Maximum retained entries: 100.

### `offers.v1`

Index of the stored Awin offers: publisher, active slot, number of chunks, last successful refresh and last safe error.

The offers themselves are stored under `offers.v1:<slot>:<number>`, because the host accepts at most 64 KiB per key. A refresh fills the inactive slot (`a` or `b`) and then switches the index, so a failed refresh keeps the previous offers. Offers of another publisher are ignored.

### `categories.v1`

Ids of the offer categories. Each category is stored under `categories.v1:<category-id>`.

### `offer-posts.v1`

Posted offers and the latest run of each category under `offer-posts.v1:<category-id>`. Maximum 600 records; only offers that Awin no longer lists are dropped. The record stays when a category is deleted. This prevents double posts after a restart.

### `category-history.v1`

Bounded recent category posts and failures. Maximum retained entries: 100.

## Secret key

### `awin-access-token.v1`

Stored only through the encrypted Skill secret-store capability.

It is not part of ordinary Skill Storage.

## Scheduler handler

```text
awin-affiliate.campaign.execute.v1
```

Job keys:

```text
campaign:<campaign-id>
```

Offer refresh:

```text
handler: awin-affiliate.offers.sync.v1
job key: offers:sync
```

Offer categories:

```text
handler: awin-affiliate.category.execute.v1
job key: category:<category-id>
```

The Skill does not run a private scheduler loop.

## Management APIs

### Setup

- `awin-affiliate.setup.status.v1`
- `awin-affiliate.setup.connect.v1`
- `awin-affiliate.setup.accounts.v1`
- `awin-affiliate.setup.select-publisher.v1`
- `awin-affiliate.setup.disconnect.v1`

### Advertisers

- `awin-affiliate.advertisers.list.v1`

### Creative Library

- `awin-affiliate.creatives.list.v1`
- `awin-affiliate.creatives.get.v1`
- `awin-affiliate.creatives.preview.v1`
- `awin-affiliate.creatives.set-enabled.v1`
- `awin-affiliate.creatives.set-advertiser-enabled.v1`
- `awin-affiliate.creatives.import-html.v1`
- `awin-affiliate.creatives.import-saved-html.v1`

### Post Now

- `awin-affiliate.post.preview.v1`
- `awin-affiliate.post.send.v1`

### Campaigns

- `awin-affiliate.campaigns.list.v1`
- `awin-affiliate.campaigns.get.v1`
- `awin-affiliate.campaigns.create.v1`
- `awin-affiliate.campaigns.update.v1`
- `awin-affiliate.campaigns.set-active.v1`
- `awin-affiliate.campaigns.delete.v1`
- `awin-affiliate.campaigns.run-now.v1`
- `awin-affiliate.campaigns.preview-next.v1`
- `awin-affiliate.campaigns.history.v1`

### Offers

- `awin-affiliate.offers.sync.v1`
- `awin-affiliate.offers.list.v1`
- `awin-affiliate.offers.preview.v1`

### Offer categories

- `awin-affiliate.categories.list.v1`
- `awin-affiliate.categories.get.v1`
- `awin-affiliate.categories.save.v1`
- `awin-affiliate.categories.delete.v1`
- `awin-affiliate.categories.export.v1`
- `awin-affiliate.categories.import.v1`
- `awin-affiliate.categories.preview-next.v1`
- `awin-affiliate.categories.set-active.v1`
- `awin-affiliate.categories.run-now.v1`
- `awin-affiliate.categories.history.v1`

### Diagnostics

- `awin-affiliate.diagnostics.v1`
- `awin-affiliate.describe.v1`

The test suite verifies that the detailed contract document contains every manifest-declared Management API exactly once.

## Cross-Skill boundary

The Skill consumes no private implementation from another Skill.

In particular, recurring Awin campaigns do not depend on the Recurring Posts Skill.

Future cross-Skill communication, if added, must use documented Events or Public Skill APIs.

## Saved My Creative import result shape

`awin-affiliate.creatives.import-saved-html.v1` returns:

- `groups` — numeric number of publisher/advertiser groups processed;
- `found`, `new`, `updated`, `missing`, `restored`, `unchanged` — aggregate synchronization counts;
- `authoritativeAdvertiserId` — the explicitly confirmed authoritative advertiser ID, or null;
- `groupResults` — detailed per-group synchronization result objects.

`groups` is intentionally a count and must not be overloaded with detailed result rows.
