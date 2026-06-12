# Threat Modeler Review — Round 2

Iteration: 2
Reviewer: threat-modeler
Date: 2026-06-11

## Round-1 finding verdicts

### TM1 (Medium) — Chat endpoint accepts role=system messages enabling prompt injection
**Verdict: FIXED**

The updated README (Phase 2, Step 2) now requires the chat endpoint to filter
`messages` by `role == "user"` and raise `HTTPException(422)` if no user message
remains. The endpoint extracts only `last_user_msg` content and passes that string
to `answer()`. The messages array is never forwarded to the LLM. The system prompt
stays hard-coded inside `hermione.llm.answer()`. A `role="system"` entry in the
caller-supplied list is silently dropped by the filter. The design assumption is
now explicit and correct.

### TM2 (Medium) — Query text is a permanent, unbounded identifier with no retention policy stated
**Verdict: PARTIALLY**

The fixes doc says "noted in threat model; no expiry today; `created_at` present
for future cleanup." However, the actual schema spec in Phase 0 does not list a
`created_at` column. The columns explicitly named are `query TEXT`, `preview TEXT`,
`mode CHECK`, and `updated_at` (referenced in the upsert SET clause and the
`RecentIntelligenceItemModel` Pydantic schema). No `created_at` appears in the
migration spec notes, the model definition instructions, or the Pydantic schema.
The risk audit mentions F1, F2, F3 but not retention. The sensitive-surface
inventory acknowledges the table stores queries but does not state the retention
posture.

The fix is half-done: the intent is recorded in the fixes doc but not reflected in
the spec itself. A reader implementing Phase 0 from the README would not know to
include `created_at`.

**Required action:** Add `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` to the
Phase 0 schema notes and to the `IntelligenceSession` model requirements, and add
a one-sentence retention note to the risk audit or sensitive-surface inventory.

### TM3 (Low) — preview column stores LLM answer snippets that may contain PII from source documents
**Verdict: PARTIALLY**

The README now has a "Sensitive surface inventory" section that acknowledges the
table stores "user-typed queries and preview snippets" as a single-user local tool.
That's progress. However, the specific assumption I flagged — that `preview` is a
second persistent copy of PII from source documents that is not subject to any
document-delete cascade — is not addressed. No mention of cascade behavior or the
implication that deleting a source document leaves its PII in `intelligence_sessions.preview`.

For a single-user local tool this is low severity and an acceptable deferral, but
the design should note it explicitly so a future implementer adding document
deletion doesn't overlook this table.

### TM4 (Low) — Dev-mode CORS with allow_credentials=True
**Verdict: FIXED**

The finding explicitly noted "no change required for this feature" and asked only
that the posture be documented. The sensitive-surface inventory now acknowledges the
table has no external exposure. The CORS posture is an existing baseline not changed
by this feature. Accepted.

## New findings

None. No trust assumptions were introduced in the round-1 revisions that I did not
already cover.

## Overall verdict

**needs_revision** — TM2 is PARTIALLY fixed. The `created_at` column that the fixes
doc promises is absent from the spec implementers will actually read. This is medium
severity: it means future cleanup jobs have no timestamp anchor, but it does not
introduce an exploit chain today. TM3 remains PARTIALLY addressed but is low severity
and acceptable to defer with a note.
