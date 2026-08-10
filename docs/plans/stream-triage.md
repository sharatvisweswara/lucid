# Stream item triage

## Status

Core flow implemented. The ledger, inbox/quarantine queue, admit/reject review
actions, undo for rejected quarantine items, and stream-specific labels/scores
are present in code and tests. Deterministic end-to-end coverage now proves the
visible review state, admission into the document/inbox/library surfaces, and
reject/undo disposition behavior, as well as RSS polling into a ready Library
item through a local fixture. The feedback learning loop remains deferred,
and the deeper review-loop product decisions below remain useful design context.
This document is referenced by `docs/architecture/personal-streams.md`.

## Problem

The generic ingestion pipeline treats every item the same: normalize, chunk,
embed, summarize, extract entities, index. Streams change that. A polled mailbox
delivers urgent messages, informational notices, things needing a reply, and cold
sales outreach worth ignoring. Two capabilities are needed that the uniform
pipeline doesn't provide:

1. Deciding whether an item should enter the library at all.
2. Attaching stream-specific judgments to the items that do (urgent, needs-reply,
   informational, promotional, and so on).

## Two distinct concepts

These are separate and stay separate in the design.

- **Admission control** is a gate that can keep an item out of the library.
- **Labeling** annotates admitted items with stream-specific signals; it never
  rejects anything.

Conflating them forces rejection logic into the classifier, where it can't be
audited or tuned. A junk sales email is *rejected*; a manager's question is
*admitted and labeled* "needs-reply, urgent."

## Where triage runs

The gate sits after normalize and before chunk/embed. At that point the full text
and all metadata exist, but none of the serialized local-LLM budget (the
concurrency-1 ingest stage) has been spent. Rejecting there wastes only a cheap
parse.

Gates run cheapest-first, so junk never reaches the expensive stages:

1. **Dedup** — indexed lookup against the ledger. Free.
2. **Deterministic metadata rules** — no LLM. For email these are strong:
   `List-Unsubscribe`, `Precedence: bulk`/`list`, `Auto-Submitted`, sender-domain
   allow/deny lists, DKIM. Most cold outreach is caught here at zero model cost.
3. **Classifier** — an optional lightweight LLM call producing scores, only for
   items that survive steps 1–2.
4. **Policy decision** — maps scores plus deterministic signals plus per-stream
   config to a disposition.
5. **Full enrichment** — embed, summarize, extract entities. Only for admitted
   items.

Even step 3 is far cheaper than step 5 (one small classification prompt versus
embedding every chunk plus summary and entity calls), so triage protects
throughput on a serialized local model.

## Classifier and policy are separate

The classifier returns structured scores and labels. A separate deterministic
policy layer turns those into the disposition. The LLM never emits the final
admit/quarantine/reject verdict.

This separation is what makes the feedback loop possible. A decision must be a
replayable function of stored inputs. If the model returns `reject`, the ledger
holds an opaque verdict that can't be re-examined or re-tuned. If it returns
`{promotional: 0.82, urgent: 0.05, needs_reply: 0.10}` and the policy says
"promotional ≥ 0.6 → quarantine," the ledger stores both the scores and the rule
that fired. A later human correction can then be traced to the exact threshold to
adjust, with no change to the model.

Separating them gives:

- **Re-decidability.** Stored scores let a revised policy be replayed over
  historical ledger rows to see how admit/reject rates would change before
  committing.
- **Tuning without re-running the model.** Thresholds live in policy and
  per-stream config; adjusting rates is a config change, not a re-classification.
- **Clean signal combination.** Blending LLM scores with header rules, allow/deny
  lists, and stream config is policy logic, so the model never needs to know about
  allow-lists.
- **Independence.** The classifier can be swapped or upgraded; scores stay the
  stable interface.
- **Testability.** A pure function from scores to disposition is reproducible and
  unit-testable.

The triage hook therefore has two internal responsibilities — classify (a no-op,
cheap rules, or an LLM call producing scores) and decide (a deterministic policy).
A given stream handler may implement only one. The hook is generic; per-kind
handlers supply the behavior, and streams that don't care register no-ops.

## Dispositions

| Disposition | In library? | Enriched/indexed? | Raw kept? | Recoverable? |
|---|---|---|---|---|
| `indexed` | yes | yes | yes (on `documents`) | n/a |
| `quarantined` | no | no | yes (on the ledger) | yes, via human review |
| `rejected` | no | no | no (reason only) | no |

`quarantined` items are not chunked, embedded, or stored as documents, so they're
invisible to retrieval and can never appear in an answer. The only way one moves
is an explicit human review decision.

`rejected` is reserved for high-precision deterministic rules where a false
positive is very unlikely. Rejected items never go through review, so only the
logged reason is kept; the content is dropped.

Raw retention tracks recoverability: keep the payload where a human could later
say "admit this," drop it where we're confident enough not to.

## The ledger

One row per `(stream_id, external_id)` ever seen. It's both the dedup memory and
the record the future review and feedback features read.

| Field | Purpose |
|---|---|
| `stream_id`, `external_id` | Identity and dedup key (unique together) |
| `disposition` | `indexed` / `quarantined` / `rejected` |
| `scores` (JSONB) | Classifier output (labels and scores) |
| `decided_by_rule` | Which rule or threshold produced the disposition |
| `classifier_version`, `policy_version` | So a replayed decision is interpretable against the logic that was live at the time |
| `document_id` (nullable) | Set when `indexed` |
| `raw_content` / raw ref (nullable) | Retained for `quarantined` items so admit can run offline |
| `decided_at` | Timestamp |
| `reviewed_at`, `review_decision`, `review_reason_code` (nullable) | Empty until the review loop exists |

### Interaction with the streams dedup decision

`docs/architecture/personal-streams.md` currently settles dedup as stable-id
columns on `documents`, with the note "revisit only if we need to track entries
we deliberately chose *not* to ingest." Triage is exactly that case: quarantined
and rejected items are never documents, so dedup memory can't live on
`documents`. The ledger supersedes that decision and becomes the dedup store. The
streams doc should be reconciled to point dedup at the ledger once it's free to
edit.

## Per-stream configuration

Triage rules are configured per subscription in `streams.config`, not hardcoded:
allow/deny lists, a "drop bulk" flag, whether to run the LLM classifier,
thresholds, and label policy. One noisy newsletter and one important work mailbox
get different policies over the same machinery.

## Trust progression

The LLM classifier gates from day one, but its negative or low-confidence verdicts
route to `quarantine`, not hard `reject`. Quarantine is reversible and feeds the
review loop, so a fresh classifier can't silently lose anything important. Hard
`reject` stays with the high-precision deterministic rules. A classifier earns
the authority to hard-reject a given pattern or sender only once the ledger shows
it reliable there.

## Implemented: review action

A human can review quarantined items and decide admit or reject. Admission runs
the pipeline against retained raw content; rejection records the decision and
can be undone from the Quarantine surface. The deterministic e2e harness covers
both outcomes. Review reasons use the existing controlled UI selection; turning
those decisions into learning signals remains deferred.

Quarantined items are the source of future feedback signal because they are the
only declined items a human explicitly inspects. Implicit signals from
indexed-but-ignored items remain out of scope.

## Deferred: feedback loop

Confirmed review decisions improve admit/reject rates over time, cheapest
mechanism first:

- Promote corrections into deterministic allow/deny rules. A sender repeatedly
  quarantined-then-admitted graduates to the allow-list; one repeatedly rejected
  graduates to the deny-list. Zero-cost and auditable next time.
- Tune classifier thresholds against the ledger's hit rate.
- Keep a small rolling set of corrected examples as few-shot exemplars in the
  classifier prompt. Local-friendly, no training.
- Only if volume ever justifies it, train a small local classifier on ledger
  features. Likely never necessary for a single user.

## Open forks (deferred with the feedback loop)

- Whether a confirmed review decision **auto-updates** the allow/deny lists or
  only **suggests** an update the user approves. Auto is less work but can drift;
  suggested keeps the user in control but needs a review step.
- The reason-code vocabulary.

## Relationship to the streams design

Triage is its own concern that plugs into the stream pipeline at the gate point.
The streams doc owns the registry, scheduling, dedup-by-identity, and per-kind
acquire adapters; this doc owns what happens to a normalized item before it's
allowed to consume enrichment. The one overlap to reconcile is the dedup store
moving from `documents` columns to the ledger.
</content>
