# GamerHQ handoff: offers and categories

This handoff describes what GamerHQ needs. The implementation belongs to GamerHQ. Install the new version only after the owner has approved a Skill release.

```text
HANDOFF REQUIRED

FROM REPOSITORY:
Duy-Phan96/gamerhq-skill-awin-affiliate

TARGET REPOSITORY:
Duy-Phan96/gamerhq

PROBLEM:
The Awin menu has no access to offers and offer categories. The installed Skill
version 0.9.3 does not contain them.

WHY THIS BELONGS TO THE TARGET:
GamerHQ owns the administration menu and decides which Skill version it installs.

REQUESTED OUTCOME:
Install the released Skill version with offers and categories. Add the menu entries
"Offers" and "Categories" to the Awin overview, as described below. Improve the channel
selection of all Awin menus.

CURRENT CONTRACT / VERSION:
Runtime API 1, SDK >=0.1,<0.2, Awin Skill 0.9.3. The Management APIs
awin-affiliate.offers.*.v1 and awin-affiliate.categories.*.v1 are additive and
documented in docs/management-api-contracts.md.

ACCEPTANCE CRITERIA:
- See "Acceptance criteria" below.

COMPATIBILITY / MIGRATION CONSTRAINTS:
- GamerHQ tests pin the Skill commit and version 0.9.3 and need the released version.
- Existing Awin menus, contracts and storage keys stay unchanged. No migration.
- GAMERHQ_SKILL_SECRET_KEY must stay the same, or the stored Awin token is lost.
- With an older Skill version the new entries must be hidden or report that they
  are unavailable.
```

## Offers menu

| Action | Contract |
|---|---|
| Refresh offers | `awin-affiliate.offers.sync.v1` with `{}` |
| Browse, filter by partner, type and region | `awin-affiliate.offers.list.v1`, 25 per page |
| Preview one offer | `awin-affiliate.offers.preview.v1` |

- Show when the offers were last refreshed. Show a warning if `status.stale` is `true`, and show `status.lastError`.
- A refresh can take several seconds. Defer the Discord response first.
- The host stops a management call after 30 seconds. If a refresh with more than 1000 offers reaches that limit, say that the offers load automatically within 6 hours.

## Categories menu

| Action | Contract |
|---|---|
| List with name, active or paused | `awin-affiliate.categories.list.v1` |
| Details and latest run | `awin-affiliate.categories.get.v1` |
| Create and edit | `awin-affiliate.categories.save.v1` |
| Preview next post | `awin-affiliate.categories.preview-next.v1` |
| Start | `awin-affiliate.categories.set-active.v1` with the unchanged `confirmPayload` of the preview |
| Pause | `awin-affiliate.categories.set-active.v1` with `active: false` |
| Post now | `awin-affiliate.categories.run-now.v1` |
| History | `awin-affiliate.categories.history.v1` |
| Export | `awin-affiliate.categories.export.v1`; send `file` as the attachment `fileName` |
| Import | `awin-affiliate.categories.import.v1`; parse the uploaded JSON file and pass it as `file` |
| Delete | `awin-affiliate.categories.delete.v1` after a confirmation |

- Offer the joined partners from `awin-affiliate.advertisers.list.v1`. Preselect `suggestedGroup`; use `international` if it is `null`.
- `partners` is always replaced as a whole. Send the complete list when one partner changes.
- Editable settings: channel, interval, posts per day, regions, partner groups and vouchers only.
- Start is only possible from a preview screen. Show the Start button only if `confirmPayload` is present.
- Pause must be reachable with one click from the category details.
- Translate the `reason` codes into short texts. `no-offers`, `all-posted` and `daily-limit` are normal states, not errors.
- As with campaigns, only the server owner may change, start, post or delete.
- The host replaces validation texts with a general message, so the menu should check values before saving. The import is an exception: it returns `imported: false` with a text in `error`. Show that text.
- An outdated preview raises a management conflict. Open a new preview then.
- Send channel IDs as integers and limit an import file to 256 KiB before parsing.

## Channel selection

Problem from the live test on 2026-12-23: the owner could not select the wanted channel in Post Now. The owner knows the same problem from the Amazon bot and asks for a button to pick the current channel.

- Post Now and campaigns use the channel menu built into Discord, limited to normal text channels. Discord decides which channels it lists, and the menu does not explain why one is missing. Announcement channels never appear. Which of these reasons applied in the live test is not known.
- GamerHQ already has its own channel list for Recurring Posts (`MessageChannelPicker`) with pages, search and a permission check. The Amazon bot has a similar list and a `Use this channel` button.

Requested for Post Now, banner campaigns and offer categories:

- a `Use this channel` button that selects the channel in which the menu was opened;
- the same channel list with pages and search as for Recurring Posts, including announcement channels;
- a clear message if the bot may not view the channel, send messages or embed links there.

## Acceptance criteria

- A category can be created, previewed, started, paused, exported, imported and deleted from Discord.
- A new or imported category stays paused until the owner starts it from a preview.
- The posted message equals the preview and shows `Werbung / Ad · Affiliate link`.
- The current channel can be selected with one click in Post Now, campaigns and categories.
- A channel that is missing from the first page can be found by search.
- After a bot restart the category continues without repeating a post.
- An invalid import file changes nothing and shows the `error` text of the Skill.
- The Awin token appears in no message, log or export.
- The existing banner, Post Now and campaign menus behave as before.
