> [中文](07-publish-adapters.md) · **English**

# 07 — Publish Adapters

## Status: not implemented

Phase 0–2 does **not** upload videos anywhere. There is no Bilibili support, no
account login flow, and no automated publishing. The database tables
(`publish_account`, `publish_task`, `review_record`) and the future adapter seam
exist so the feature can be added without redesigning the schema, but no endpoint,
worker or UI action performs an upload.

Do not claim platform support in the UI, README, demos or release notes until a
real end-to-end upload has been tested with explicit platform permission.

## Required design before implementation

1. **Human approval is mandatory.** A `video_asset` must have an approving
   `review_record` (`action=APPROVE`) before a `publish_task` may be created. The
   API must reject a publish request that has no review record.
2. **Adapter boundary.** One adapter per platform implementing a small interface
   (`authenticate`, `upload`, `poll_status`, `delete`). Adapters must not be
   imported by the API routers; use dependency injection.
3. **Credentials never in SQLite in plaintext.** `publish_account.credential_ref`
   names a DPAPI secret. Cookies/tokens are stored through `SecretStore`, never
   in `metadata_json`, logs or error messages.
4. **Persistent, idempotent jobs.** `publish_task` carries status, retry count,
   last error, remote id and URL. The worker uses an idempotency key derived from
   video asset + account.
5. **Rate limits and platform rules.** Respect platform quotas, required
   disclosures, and content rules. Do not scrape a private API.
6. **Audit trail.** Every publish action appends to `review_record` with before
   and after state; records are immutable.

## Data model

| Table | Purpose |
| --- | --- |
| `publish_account` | Platform, account name, credential reference, status, metadata |
| `publish_task` | Video asset + account + status + retry/error + remote id/url |
| `review_record` | Who approved/rejected/edited a video, when, and why |

## UI requirements for a future release

- A review screen showing the video, title, description, tags and warnings.
- An explicit "Approve and publish" confirmation that names the target account.
- Per-task status with retry and cancel; no silent background retries.
- A visible audit list of prior approvals and publications.

## Testing requirements

- Unit tests for review gating (no approval → no task).
- Adapter contract tests with a fake server; never hit a production API in CI.
- One documented manual end-to-end test on a real account before claiming support.
- A failed upload must leave the raw recording intact and the task retryable.

## Explicit prohibitions

- No browser-cookie theft or credential scraping.
- No bypassing platform review, rate limits or permission checks.
- No publishing from a profile that does not own the video asset.
- No automatic publishing on agent completion.
