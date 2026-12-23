# Awin Affiliate live acceptance report

> Current controlled acceptance record for the reviewed 0.9.3 baseline. Record only redacted outcomes and safe evidence references. Never include tokens, encryption keys, private `.env` values, database contents or raw private logs.

## 1. Run metadata

| Field | Value |
|---|---|
| Date | `started 2026-12-22, continued 2026-12-23` |
| Tester | `Duy Phan` |
| Skill version | `0.9.3` |
| Skill commit | `efdfc37256f69b1f868e6355c0d7906e0f85d078` |
| Runtime API | `1` |
| Compatible host/version | `GamerHQ Staging on the new server, develop; exact host commit TO BE RECORDED` |
| Discord environment | `GamerHQ Staging Bot; test channel TO BE RECORDED` |
| Awin account type | `Real publisher account of the owner; no separate test account` |
| Report status | `IN PROGRESS` |

### Automated baseline evidence

- Post-merge Skill CI run: `38552179168` — Python 3.12 / 3.13 / 3.14 PASS
- Exact-main artifact run: `38552179150` — PASS
- Release preflight: PASS
- Wheel and source distribution build: PASS
- Clean wheel install: PASS
- Clean source-distribution install: PASS
- Temporary artifact: `awin-affiliate-release-dry-run-efdfc37256f69b1f868e6355c0d7906e0f85d078`
- Artifact digest: `sha256:de0cd39d3509d2fe970cf2df5f06a0176ce82f8a95e652ab603c1e9dec02c9a7`
- Stable-release live-acceptance attestation gate: implemented and verified
- License: MIT
- Copyright holder/package author: Duy Phan
- Initial distribution: GitHub Release only; PyPI deferred

## 2. Security preflight

- [ ] A dedicated test or non-production Awin token is used where practical.
- [ ] The token will not be pasted into this report, GitHub, chat, screenshots or logs.
- [x] The host encryption key is configured and will not be recorded here.
- [ ] Testing uses an isolated Discord channel/server where practical.
- [ ] No production database copy is exposed.
- [x] Screenshots and logs are reviewed for secrets before storage or sharing.

Safe notes:

```text
The owner enters the token only in the Connect Awin form on Staging. The screenshots received so
far show no token.
```

## 3. Package identity

**Status:** `IN PROGRESS`

Expected:

- Skill ID: `awin-affiliate`
- version: `0.9.3`
- Runtime API: `1`
- reviewed commit: `efdfc37256f69b1f868e6355c0d7906e0f85d078`

Observed:

```text
Staging shows Awin Affiliate 0.9.3 as Enabled and Running, also after the move to the new server.
GamerHQ develop pins the reviewed commit. The commit installed on Staging was not read directly.
```

Evidence reference:

```text
Owner screenshots, 2026-12-22 and 2026-12-23. The host commit still needs verification.
```

## 4. Awin connection and publisher selection

**Status:** `IN PROGRESS`

Checklist:

- [ ] valid token is verified before persistence;
- [x] raw token is not returned or rendered;
- [ ] one publisher auto-selects, or multiple publishers require explicit selection;
- [ ] selected publisher survives restart;
- [ ] normal Skill storage contains no token material.

Observed safe outcome:

```text
2026-12-23: Connect Awin reported "Awin connected". The overview shows Connected and the selected
publisher. No token is visible. Restart and storage checks follow.
```

Failure category, when applicable:

`SKILL / HOST / PROVIDER / ENVIRONMENT / UNKNOWN`

## 5. Advertiser discovery

**Status:** `IN PROGRESS`

- [x] joined advertisers load successfully;
- [ ] returned names/IDs correspond to the test account;
- [ ] unauthorized/provider failures are shown safely.

Observed safe outcome:

```text
2026-12-23: the Joined filter returned 20 active advertisers, 15 listed and "+ 5 more".
Recently accepted programmes are included. The full list was not compared with the Awin account,
and no provider failure was tested.
```

## 6. Creative ingestion and authority

**Status:** `IN PROGRESS`

- [x] a known Awin image Creative imports successfully;
- [ ] tracking and image URLs are HTTPS;
- [ ] stable publisher/advertiser/Creative IDs are normalized;
- [ ] duplicate HTML rows are deduplicated;
- [ ] saved-page import remains UPSERT_ONLY by default;
- [ ] `completeAdvertiserId` is used only after explicit completeness confirmation;
- [ ] authoritative missing detection affects only the confirmed advertiser scope.

Import path used:

`Import Saved HTML with one copied banner snippet`

Observed safe outcome:

```text
2026-12-23: one image banner of EXG Pro imported. Result: Groups 1, Found 1, New 1, Updated 0,
Missing 0, Restored 0. The import used no complete advertiser ID. Duplicate rows and authoritative
missing detection were not tested live.
```

## 7. Creative Library

**Status:** `IN PROGRESS`

- [ ] list and pagination work;
- [x] detail/preview show the expected Creative;
- [ ] dimensions and state are sensible;
- [ ] disable removes the Creative from eligibility;
- [ ] enable restores eligibility for an ACTIVE/NEW Creative.

Observed safe outcome:

```text
2026-12-23: the detail view shows the advertiser, state NEW, Enabled and the source
saved_my_creative_html. Dimensions are Unknown; whether the snippet contained width and height was
not checked. The preview shows the image and the disclosure.
Finding: the disclosure is fixed German text, but the owner wants English post texts. This needs a
separate Skill change. Pagination, disable and enable follow.
```

## 8. Post Now preview and confirmation

**Status:** `IN PROGRESS`

Selection modes tested:

- [ ] specific
- [ ] next
- [ ] random

Checklist:

- [ ] preview has no send side effect;
- [x] disclosure is visible;
- [x] image renders correctly;
- [ ] View offer uses a safe HTTPS URL;
- [ ] host forwards the returned `confirmPayload` unchanged;
- [ ] confirmation sends the exact previewed Creative;
- [ ] stale/disabled/MISSING Creative fails safely.

Observed safe outcome:

```text
2026-12-23: the preview for the specific Creative shows the disclosure, the entered title, the image
and the View offer, Confirm Send and Cancel buttons.
Finding: the text field was empty and the preview shows "None" as the text. Confirm Send would post it.
Finding: the wanted channel could not be selected in the channel menu.
The test post was not confirmed yet.
```

## 9. Campaign lifecycle

**Status:** `NOT RUN`

- [ ] campaign creation succeeds at an interval of at least 15 minutes;
- [ ] Preview Next does not advance persisted rotation;
- [ ] Run Now sends successfully;
- [ ] successful send advances rotation only after Discord success;
- [ ] failed send does not advance rotation;
- [ ] pause removes or halts recurring scheduling;
- [ ] resume restores scheduling;
- [ ] edit keeps the stable campaign ID;
- [ ] history records sent/blocked/failed with safe reason codes;
- [ ] delete removes campaign configuration and scheduler job.

Rotation modes sampled:

- [ ] fixed
- [ ] sequential
- [ ] random
- [ ] shuffle

Observed safe outcome:

```text
NOT RUN
```

## 10. Restart recovery

**Status:** `NOT RUN`

- [ ] publisher selection persists;
- [ ] Creative Library persists;
- [ ] Campaign configuration persists;
- [ ] enabled scheduler jobs recover;
- [ ] no duplicate campaign jobs appear;
- [ ] no duplicate send occurs solely because of restart.

Observed safe outcome:

```text
NOT RUN
```

## 11. Diagnostics and health

**Status:** `IN PROGRESS`

- [ ] setup/Creative/Campaign/history aggregates are accurate;
- [ ] raw Awin token is absent;
- [ ] masked token marker is absent from diagnostics;
- [ ] Authorization headers are absent;
- [ ] raw provider/Discord exceptions are absent;
- [ ] health detail contains no credential material.

Observed safe outcome:

```text
2026-12-23: before the first import the overview shows 0 Creatives, 0 campaigns and 0 history
entries, as expected. No token is visible. Values after imports and posts follow.
```

## 12. Compatibility review

Documented compatibility candidate:

`docs/management-api-contracts.md`

- [ ] real Awin payloads fit the documented request/response assumptions;
- [ ] no existing `.v1` contract requires an incompatible change;
- [ ] storage identities are accepted for 1.0;
- [ ] secret key identity is accepted for 1.0;
- [ ] scheduler handler/job identity is accepted for 1.0.

Required additive adjustment, if any:

```text
NOT ASSESSED
```

Required handoff, if any:

```text
NONE IDENTIFIED BEFORE LIVE RUN
```

## 13. Failures and follow-up

| Step | Status | Category | Safe description | Issue/Handoff |
|---|---|---|---|---|
| Live acceptance | `IN PROGRESS` | - | Connection, advertiser list, import and preview work. Posts, campaigns and restart follow. | `#18` |
| Skill availability | `RESOLVED` | `ENVIRONMENT` | On 2026-12-22 the Skill was unavailable because Staging had no Skill encryption key. The owner configured it. | `#18` |
| Disclosure language | `FIX PREPARED` | `SKILL` | Banner posts use a fixed German disclosure. The owner chose "Ad · Affiliate link". | `PR #48` |
| Empty Post Now fields | `FIX PREPARED` | `SKILL` | An empty title or text appears as "None" in 0.9.3. | `PR #49` |
| Channel selection | `HANDOFF PREPARED` | `HOST` | The wanted channel was not selectable. The owner asks for a button for the current channel. | `PR #47` |

Rules:

- Skill defect → create a repository Issue and add a regression test.
- Missing public Host/Runtime/SDK capability → create `HANDOFF REQUIRED`.
- Provider/account/environment problem → record it as such; do not disguise it as a Skill pass.

## 14. Final decision

Overall result:

```text
IN PROGRESS
```

- [ ] all required runbook sections passed;
- [ ] no unresolved Skill-owned functional or security blocker;
- [ ] Management API compatibility candidate accepted;
- [ ] storage/secret/scheduler identities accepted;
- [x] Issue #23 license/distribution decisions resolved;
- [ ] Issue #33 branch protection enabled or explicit temporary owner exception recorded;
- [ ] repository is ready for a separate `1.0.0` release PR.

Approved by:

```text
PENDING
```

## 15. Release boundary

Passing this report authorizes preparation of the **Skill repository's** `1.0.0` release only.

It does not authorize, schedule or imply a GamerHQ Host or production-server deployment.

## 16. Machine-readable release attestation

This block is intentionally non-passing while the live run is incomplete. Replace all pending values only after every required section passes and the report is approved.

```text
LIVE_ACCEPTANCE_STATUS=IN_PROGRESS
LIVE_ACCEPTANCE_APPROVED_BY=PENDING
LIVE_ACCEPTANCE_APPROVED_AT=PENDING
LIVE_ACCEPTANCE_REVIEWED_COMMIT=efdfc37256f69b1f868e6355c0d7906e0f85d078
```

The stable `1.x` release preflight must continue to reject this report until:

- `LIVE_ACCEPTANCE_STATUS=PASS`;
- a real approver identity is recorded;
- an ISO approval date is recorded;
- the reviewed immutable commit matches the actually accepted Skill build.
