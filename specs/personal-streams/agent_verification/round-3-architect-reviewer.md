## VERDICT: APPROVE

## Summary

Round-3 review of the personal-streams plan against round-2 findings and the round-2 fixes doc.
The two CRITICAL items from rounds 1 and 2 are fully resolved. One WARNING (W2/A9) was claimed
fixed in the fixes doc but is only partially applied in the README. A12 remains a low-severity
documentation gap.

## Prior Findings Status

### N1 (CRITICAL) — tmp_path across procrastinate task boundary
**FIXED.**

The architecture diagram (README lines 63-64) now shows
`ingest_email_message(stream_id, mailbox, uid, uidvalidity)` with the callout "reconnect IMAP,
re-fetch UID RFC822 (no tmp_path)". Phase 3 Step 1 (lines 278-283) describes the task
re-establishing the IMAP connection and fetching via `UID FETCH <uid> RFC822`. The Decisions
section (line 489) explicitly states "no tmp_path in Postgres". No path is serialized into
job args. R12 in the risk table acknowledges the residual temp-file-orphan risk for attachments
(within-task only, acceptable).

### N2 (WARNING) — Architecture diagram contradicts A3 synchronous-RSS fix
**FIXED.**

The diagram now shows two distinct paths from `poll_stream`: RSS calls `ingest_stream_item`
inline (lines 53-55), email enqueues `ingest_email_message` to `queue="ingest"` (lines 57-59).
The label "queue='ingest' (email only)" on line 61 makes the split unambiguous.

### A9 / W2 (WARNING) — Phase rollback blocks silent on reverse-order dependency
**NOT_FIXED.**

The round-2 fixes doc stated: "Added one-sentence rollback dependency note to Phase 1–7
rollback blocks." The README does not reflect this. Phase 0 rollback (line 154) retains "Full
rollback requires rolling back later phases first." Phases 1-7 rollback lines (230, 254, 295,
318, 343, 395, 424) have no such note. The fix was described but not applied to the document.

### A12 (LOW) — Config additions not documenting env var names
**NOT_FIXED.**

Phase 0 Step 3 (line 135) still lists only Python attribute names
(stream_poll_interval_seconds, backfill_count, etc.). No env var names (e.g.
`HERMIONE_STREAM_POLL_INTERVAL_SECONDS`) and no `.env.example` mention. Unchanged from
round 2.

## Critical Issues

No critical issues found.

## Warnings

- **A9/W2 not applied:** Phases 1-7 rollback blocks still lack the reverse-order dependency
  note. Add "Phases after this one must be rolled back first." to the Rollback line in each of
  Phases 1 through 7. This is a one-line fix per phase — the fixes doc described it but it
  wasn't written into the README.

## Suggestions

- **A12:** Document the env var naming convention for the new config settings in Phase 0
  Step 3, or reference `.env.example`. Low priority for a single-user tool but avoids
  setup confusion.

## What's Good

- N1 is cleanly resolved: the ingest_email_message task signature is correct, the diagram
  shows it, and the Decisions section explicitly records the rationale.
- N2 is cleanly resolved: the diagram now accurately reflects the two-path design.
- The risk table is thorough (R11-R14 cover the edge cases surfaced in round 2).
- The auth-failure / record_stream_failure split (disable_stream_immediately vs
  record_stream_failure) is clearly specified in both Phase 6 and the Decisions section.
