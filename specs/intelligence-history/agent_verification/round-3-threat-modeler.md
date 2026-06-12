# Threat Modeler Review — Round 3

Feature: intelligence-history
Iteration: 3
Reviewer: threat-modeler

## Prior finding verdicts

### TM2 — Missing `created_at` column in schema spec
**Status: FIXED**

README line 89 now explicitly specifies `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` with the
annotation "present for future retention cleanup; do not omit." An implementer reading only the
README will include the column.

### TM3 — Preview column contains PII with no cascade-delete on document removal
**Status: FIXED**

README lines 95–97 now include: "Note: `preview` may contain PII extracted from source documents;
if a source document is deleted, its preview snippet in this table is not auto-cleaned. Documented
for future follow-up; out of scope here." The gap is named and explicitly deferred, which is the
correct posture for a local single-user tool at this stage.

## New findings

None. No new trust boundaries, channel confidentiality assumptions, or authorization gaps were
introduced by the round-2 changes.

## Overall verdict

approve
