# Reviewing document connections

Connections are available only for an explicitly enabled pilot cohort. Normal
capture, corrections and search continue while the pilot is disabled.

On a participating document, **Related documents** shows suggested counterparts,
relevant fields and original passages. Open either original inline. Choose
**Confirm connection**, **Not related**, or **Later** (seven days). Confirmed
connections offer **Undo connection**. Rejected/deferred cards can be restored
without confirming them. Changed evidence requires fresh review.

**Suggestions** is a separate review list, with pending, confirmed, not-related
and later tabs. There is no bulk confirmation. **Source updates** shows each
confirmed participant's own observations, retaining reported date roles and
Added to Hermione time rather than interpreting ambiguous dates as a chronology.

## Enable a bounded cohort

First obtain approval for concrete retained document IDs and any current-policy
reanalysis. No new connector, missing email body capture or hosted inference is
implied. Set these in the backend operator file, shared by API and worker:

```
ASSOCIATIONS_ENABLED=true
ASSOCIATION_PILOT_DOCUMENTS=["<approved-document-uuid>","<approved-document-uuid>"]
ASSOCIATION_OBJECT_BATCH=25
ASSOCIATION_CANDIDATE_BATCH=50
ASSOCIATION_VISIBLE_PER_OBJECT=10
ASSOCIATION_PILOT_PAIR_LIMIT=50
```

The hard maxima are 30 documents and the values shown above. Setup defaults to
disabled with an empty cohort. Restart API/worker after an approved configuration
change. Explicit **Check related documents** queues bounded native work; later
effective-input publication and the existing scheduler reconcile eligible work.
Policy-stale analysis must be explicitly retried; enabling matching does not
silently reanalyze the library. No model is called per candidate pair.

Missing scope, ambiguous objects, incomplete evidence and budget/cursor limits
are reported. Review unmatched documents too: accepted suggestions alone cannot
measure missed counterparts. Do not widen a cohort just to create a positive pair.

Disable with `ASSOCIATIONS_ENABLED=false`. This stops generation and assisted
confirmed reads, without changing library capture. Saved decisions remain in the
database. Re-enabling still checks current sources and interpretations.

## API and AI clients

All routes are under `/api`:

- `GET /documents/{id}/associations`: cards, coverage and source updates.
- `POST /documents/{id}/associations/refresh`: queue an approved document.
- `GET /associations`: paged review list, `state=open|confirmed|rejected|deferred|all`.
- `GET /associations/{id}`: current applicability and review version.
- `POST /associations/{id}/review`: action, expected input hash/review version and
  UUID idempotency key; defer also supplies its date.
- `GET /confirmed-associations`: current confirmed facts only.

MCP exposes `confirmed_document_connections`; chat has a current confirmed-read
tool. Ask uses scoped current confirmed context and fences changes during
inference/cache use. An outdated answer asks for an explicit refresh. User
confirmation concerns the connection, not blanket verification of source claims.
Existing entity/manual links have their own provenance.

Back up using the existing backup/restore guide. Its inert Settings helper now
serializes typed cohort UUIDs to JSON and retains the approved configuration in
archives. The phase 3–4 evidence includes a synthetic same-schema transactional
restore, not released-version upgrade or private-pilot acceptance.
