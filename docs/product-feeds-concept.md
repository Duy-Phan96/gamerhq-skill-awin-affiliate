# Concept: Awin product feeds

Status: concept only, checked against the Awin documentation on 2026-12-22. Nothing here is implemented, and no real feed was downloaded.

## Question

Can Awin product feeds supply real price reductions for Discord posts?

## Findings

Awin offers two kinds of feeds:

| | Legacy feed (Create-a-Feed) | Enhanced feed |
|---|---|---|
| Price reduction | optional `product_price_old`, `rrp_price`, `saving`, `savings_percent` | recommended `price`, `sale_price`, `sale_price_effective_date` |
| Format | CSV with selectable columns and compression | JSON Lines in UTF-8 |
| Access | generated download URL | `api.awin.com` with the access token in the header |
| Limits | not found in the documentation | 5 calls per minute, no parallel calls for one advertiser |
| Coverage | not checked | only advertisers that switched to the new system |

Sources: [feed columns](https://help.awin.com/developers/docs/hosting-feeds), [Create-a-Feed](https://help.awin.com/developers/docs/downloading-feeds-using-create-a-feed), [Enhanced feed API](https://developer.awin.com/apidocs/retail-publisher-productapidocumentation-1).

- Feeds can contain real reductions, but no partner has to supply them.
- `rrp_price` is the recommended retail price, not an earlier price. A post must not present it as a price reduction.
- The Enhanced feed fits better. It names the sale price and its period, and it needs no credentials in a URL.
- An error in the middle of an Enhanced download is only visible in the last line. An incomplete file must be discarded.

## Limit of the host

The Skill may only read uncompressed UTF-8 responses up to 2 MiB with a timeout of 30 seconds, and it may store at most 64 KiB per key. Feeds with thousands of products exceed that. The documentation names no way to request only reduced products.

## Recommendation

1. Finish offers and categories first. They need no feed.
2. Then check with a read-only local script which joined partners have an Enhanced feed, how large it is and how many products have a valid `sale_price`.
3. Continue only if at least two partners supply useful reductions.
4. If the feeds are larger than 2 MiB, use the handoff below.

A product post would show only `price`, `sale_price` and the period that the feed supplies. It would use the existing categories, duplicate protection and disclosure.

## Draft handoff, not requested yet

```text
HANDOFF REQUIRED

FROM REPOSITORY:
Duy-Phan96/gamerhq-skill-awin-affiliate

TARGET REPOSITORY:
Duy-Phan96/gamerhq

PROBLEM:
A Skill cannot read a product feed that is compressed or larger than 2 MiB.

WHY THIS BELONGS TO THE TARGET:
The host owns external HTTP access and its memory, size and time limits.

REQUESTED OUTCOME:
An additional public capability that streams a large text response line by line to a
Skill, with optional gzip decompression, so the Skill keeps only matching lines.

CURRENT CONTRACT / VERSION:
Runtime API 1, SDK >=0.1,<0.2, ctx.http with a 2 MiB response limit.

ACCEPTANCE CRITERIA:
- Limits for compressed size, decompressed size, line length and total time.
- The existing address checks, without redirects.
- An interrupted download is reported as an error, never as a complete result.
- The memory use does not grow with the size of the feed.

COMPATIBILITY / MIGRATION CONSTRAINTS:
- Additive only. ctx.http.request stays unchanged.
```
