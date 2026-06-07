# Round 2 Tester Review — personal-streams

**Iteration:** 2
**Files read:** round-1-tester.json, round-1-fixes.md, specs/personal-streams/README.md

---

## Round-1 Finding Verdicts

### EC-1 (MEDIUM) — Zero-entry feed on feed add produces no user feedback
**Verdict: PARTIALLY**

The fixes doc does not address EC-1. The updated README Phase 2 says `hermione feed add`
will "fetch feed, create stream row ... bounded backfill" and prints that the stream was
created, but there is no mention of printing entry count or warning on zero entries.
EC-1 was MEDIUM so it was not required to be fixed, but it was also not explicitly addressed.

Evidence: README Phase 2 step 2 — no zero-entry warning mentioned. TDD table lists
`test_feed_cli.py` for add/list/remove/poll but the test matrix for Phase 1 does not include
a zero-entry scenario. The test stubs from EC-1 are absent.

---

### EC-2 (HIGH) — Duplicate feed add creates two streams
**Verdict: FIXED**

README Phase 0, step 1: "Add `streams` table via Alembic migration with `UNIQUE(kind, url)`
on the table."

README Decisions section: "`UNIQUE(kind, url)` on streams — prevents duplicate feed
subscriptions."

Phase 1, `create_stream`: "checks for duplicate url+kind first."
Phase 2, `feed add`: "if duplicate url+kind, update and inform user."
Phase 0 Tests: `test_stream_models.py` — "unique(kind,url) constraint."

All three required pieces are present: DB constraint, service-layer guard, CLI-level message.

---

### EC-3 (HIGH) — Entry with no id/link → NULL or non-deterministic external_id
**Verdict: FIXED**

README Phase 1, `rss_entry_external_id`:
- Prefer entry.id then entry.link
- Fallback: `sha256(title + published + content[:256])`
- If all absent/empty: return None (skip the entry)
- Truncate to 512 chars, strip null bytes

Test matrix in Phase 1 `test_rss_acquire.py`:
- "entry with no id/link → sha256 hash fallback"
- "entry with nothing → returns None (skip)"
- "external_id is ≤512 chars, no null bytes"

All three required behaviors (hash fallback, skip-when-nothing, non-null guarantee) are
explicitly specified and tested.

---

### EC-4 (HIGH) — 404 on RSS entry link → infinite procrastinate retries
**Verdict: FIXED**

Fixed via A3 (synchronous RSS ingest) + EC-11 fix.

README Phase 1 `poll_rss_stream`: "Errors on individual entries (article fetch fails,
normalize empty): fall back to inline content; if no content, write failed document with
stream tags set; log but continue."

Decisions section: "Article 404 / paywall — inline content fallback; if both empty, write
failed doc with stream tags (prevents re-enqueue)."

The failed document with stream_id/external_id set means next poll dedup fires correctly.
No infinite retry loop. Verified in risk audit R7.

The explicit call-out that `record_stream_failure` is NOT called on per-entry failures is in
Phase 1 `poll_rss_stream` spec and the Decisions section.

---

### EC-5 (CRITICAL) — UIDVALIDITY not threaded to external_id_for_message
**Verdict: FIXED**

README Phase 6, `acquire_email_message` signature: `acquire_email_message(raw_rfc822: bytes, stream_id: UUID, uid: int, uidvalidity: int) → AcquiredContent`

`external_id_for_message(msg, uid, uidvalidity)` is specified inside that function.

`poll_imap_mailbox` returns `(messages, new_uidvalidity, new_highest_uid)` making uidvalidity
available at call site.

Decisions section: "UIDVALIDITY threaded explicitly from IMAP SELECT response through to
`external_id_for_message`."

Test matrix Phase 6: "UIDVALIDITY changed: cursor reset to `{uidvalidity: new, highest_uid: 0}`; explicitly UIDVALIDITY is passed to `acquire_email_message` / `external_id_for_message`."

Fully addressed. The one part of EC-5 that was a WARNING (orphan retention decision) is
still not explicitly documented — documents under the old uidvalidity namespace remain in
the corpus but are never explicitly acknowledged as intentionally retained orphans. This is
a minor gap; see NEW-1 below.

---

### EC-6 (HIGH) — Empty email body auto-disables healthy stream
**Verdict: FIXED**

README Phase 6 `poll_email_stream`: "`record_stream_failure` called ONLY on IMAP
transport/auth failures — NOT on per-message content failures."

Phase 6 test matrix: "Empty text/plain and empty HTML: `ingest_stream_item` NOT calling
`record_stream_failure`."

Decisions section: "`record_stream_failure` called only on transport/connection errors, not
per-item content failures."

Fully addressed.

---

### EC-7 (HIGH) — Attachment > size limit causes OOM
**Verdict: FIXED**

README Phase 0, step 3: adds `imap_max_attachment_size_mb` to config.
Phase 6, `extract_attachments`: "skipping attachments > `settings.imap_max_attachment_size_mb` MB."
Phase 6 test matrix: "PDF attachment > size limit: skipped, body still ingested."
Risk audit R5: "size limit in settings; `try/finally` cleanup."
Decisions section: "Attachment size limit (`imap_max_attachment_size_mb`) to prevent OOM."

Fully addressed.

---

### EC-8 (HIGH) — Keyring unavailable: silent credential loss
**Verdict: FIXED**

README Phase 7, `mailbox add`: "Verify keyring round-trip: call `keyring.set_password`, then
`keyring.get_password`. If returns None or raises `NoKeyringError`, print clear error ... and
exit non-zero WITHOUT creating streams row."

Decisions section: "Keyring round-trip verify in `mailbox add` before creating stream row."
Risk audit R9: "round-trip verify in `mailbox add`; clear error, no row created."

Test file `test_mailbox_cli.py` is listed in TDD table for "mailbox add/list/remove CLI."
The specific keyring failure scenario is referenced in Phase 7 as "with mocked keyring."

Fully addressed.

---

### EC-9 (MEDIUM) — CLI poll races with worker poll
**Verdict: PARTIALLY**

Risk audit R2 addresses the worker-vs-worker duplicate case: "queueing_lock via `.configure()`
prevents double-enqueue." But CLI poll calling the service function directly still bypasses
the queueing_lock (which is a procrastinate job dedup mechanism, not a DB lock). The
pre-flight SELECT + IntegrityError mitigation applies at the per-item level, not at the
poll-stream level.

The README does not specify that CLI poll should also acquire the advisory lock. It says
"pre-flight SELECT + IntegrityError as last resort" which handles the per-item race, but
not a full duplicate poll run.

This is a MEDIUM and the pre-flight SELECT mitigation meaningfully reduces the impact.
Calling it PARTIALLY because the core per-item duplication is covered but a concurrent full
poll is still possible without an explicit advisory lock at the CLI level.

---

### EC-10 (MEDIUM) — DB down during scheduler_tick: cursor not advanced
**Verdict: FIXED (by design)**

Risk audit R2 documents the dedup safety: "pre-flight SELECT + IntegrityError as last
resort." The finding's own recommendation was "document explicitly" — which the risk audit
does. No code change was needed or made.

---

### EC-11 (CRITICAL) — Patch must be unconditional even on status=failed
**Verdict: FIXED**

README Phase 1 `ingest_stream_item`: "Patch `stream_id`/`external_id` unconditionally
(even if `status=failed`) — this is the dedup guard."

Decisions section: "`ingest_stream_item` patches unconditionally — stream tags set even on
failed ingest (required for dedup to work correctly)."

Test matrix Phase 1: "`ingest_stream_item` with `status=failed`: stream_id/external_id still
set (unconditional patch)."

The fixes doc explicitly says: 'Explicit test added to `test_stream_service.py`: "failed
ingest still tags stream columns."'

Fully addressed — the exact test the prompt asks about is explicitly listed.

---

### EC-12 (MEDIUM) — Same message in two folders without Message-ID
**Verdict: NOT_FIXED (by design)**

EC-12 was MEDIUM and the recommendation was to document as a known limitation. The README
does not mention this scenario. It's not a regression — it was labeled "document as known
limitation" — but the documentation is absent. Low impact; no action required before shipping.

---

### EC-13 (HIGH) — Duplicate of EC-11
**Verdict: FIXED** (same fix as EC-11 — these were the same finding from two angles, as
noted in the original report)

---

## Summary of Round-1 Finding Status

| ID | Severity | Title (short) | Verdict |
|---|---|---|---|
| EC-1 | MEDIUM | Zero-entry feed: no feedback | PARTIALLY |
| EC-2 | HIGH | Duplicate feed add | FIXED |
| EC-3 | HIGH | NULL external_id from empty entry | FIXED |
| EC-4 | HIGH | 404 → infinite retry | FIXED |
| EC-5 | CRITICAL | UIDVALIDITY not threaded | FIXED |
| EC-6 | HIGH | Empty body auto-disables stream | FIXED |
| EC-7 | HIGH | Attachment OOM | FIXED |
| EC-8 | HIGH | Keyring unavailable | FIXED |
| EC-9 | MEDIUM | CLI/worker poll race | PARTIALLY |
| EC-10 | MEDIUM | DB down: cursor not advanced | FIXED |
| EC-11 | CRITICAL | Unconditional stream tag patch | FIXED |
| EC-12 | MEDIUM | Same message two folders, no Message-ID | NOT_FIXED (known limitation, not documented) |
| EC-13 | HIGH | Duplicate of EC-11 | FIXED |

All CRITICAL and HIGH findings are FIXED. Both PARTIALs are MEDIUM severity. EC-12
NOT_FIXED is also MEDIUM with no production-correctness consequence.

---

## New Findings (Genuinely Missed in Round 1)

### NEW-1 (LOW) — UIDVALIDITY orphan retention not documented
**Trigger:** UIDVALIDITY changes on server (e.g., mailbox rebuilt by server migration).
**What happens:** Cursor resets to `highest_uid=0` which is correct. But documents ingested
under the old uidvalidity now have external_ids of the form `"old_uidvalidity:uid"`. These
are orphans — they remain in the corpus, are never re-deduped against incoming messages under
the new uidvalidity, and there is no operator guidance on whether to delete them or keep them.
**Impact:** Corpus pollution over time if uidvalidity changes frequently (unusual but real
in some IMAP server migrations). Low production risk; medium documentation risk.
**Fix:** One sentence in the README risk audit or Phase 6 spec: "Documents ingested under
the previous UIDVALIDITY namespace are retained as orphans; no dedup against the new namespace
occurs. Run `hermione mailbox reset-cursor` followed by remove-and-re-add to clear them
if desired."
**Test:** Not required for this severity.

### NEW-2 (MEDIUM) — `poll_email_stream` auth failure handling is inconsistent with spec
**Trigger:** Close reading of Phase 6 spec.
**What happens:** Phase 6 says: "On auth failure (`AUTHENTICATIONFAILED` response): set
`enabled=False`, write fixed `last_error` string ... return immediately. Do NOT increment
`consecutive_failures`." BUT the spec also says `record_stream_failure` is called only on
transport/auth failures. These two statements conflict: the auth failure path explicitly
disables the stream directly AND says not to increment `consecutive_failures`, but
`record_stream_failure` by definition increments `consecutive_failures`. This means either
auth failures must NOT go through `record_stream_failure` (and instead use a direct
`disable_stream` call), or `record_stream_failure` must accept a `disable_immediately=True`
flag that skips the counter.
**Impact:** If implementation calls `record_stream_failure` on auth failure, it increments
`consecutive_failures` (contradicting the spec). If it bypasses `record_stream_failure`, it
needs a separate path that isn't specified. The spec is ambiguous enough that an implementer
will make the wrong call.
**Fix:** Clarify in Phase 6: "Auth failures call `disable_stream_immediately(stream_id, reason)` 
NOT `record_stream_failure`. Transport/connection failures (not auth) call
`record_stream_failure`."
**Test:** `test_imap_acquire.py` already lists "IMAP auth failure: stream disabled immediately;
`consecutive_failures` NOT incremented" — this test is correct, but the code path that
satisfies it needs to be explicitly specified.

### NEW-3 (LOW) — `ingest_email_message` task receives `tmp_path` as a string arg
**Trigger:** Phase 3 spec: `ingest_email_message(stream_id, uid, uidvalidity, tmp_path, source_name)`.
**What happens:** `tmp_path` is written by `poll_email_stream` before enqueuing the task.
If the worker process crashes after writing the temp file but before the task runs, the temp
file is never cleaned up. With `try/finally` inside the task body, cleanup only happens when
the task actually executes; a worker crash leaves orphaned temp files in the system temp dir
indefinitely.
**Impact:** Temp file accumulation on crash. Low practical impact on a single-user local
tool but could exhaust `/tmp` on a long-running server if the worker crashes repeatedly.
**Fix:** Document in Phase 6 as a known limitation. Alternatively, use a path scheme under
a known directory and add a startup-time cleanup scan for stale files older than N minutes.
**Test:** Not required; document only.

---

## VERDICT: SHIP IT (with clarification fix for NEW-2)

All CRITICAL and HIGH round-1 findings are fully addressed. The new findings are LOW-MEDIUM
with no production-correctness failures. NEW-2 is the only one worth fixing before coding
starts: the auth-failure vs. record_stream_failure ambiguity will cause an implementer to
write incorrect code without clarification.
