# Roadmap Management

This guide defines how a product-manager agent should maintain Hermione's
roadmap and turn it into execution without letting planning drift away from the
working product.

## PM Mandate

The PM owns clarity, sequence, and closure:

- Keep `docs/roadmap.md` as the current product source of truth.
- Translate ambiguous requests into user outcomes, constraints, and acceptance
  criteria.
- Keep at most one active milestone focus and a short list of current execution
  candidates.
- Ensure every implementation-ready initiative has a plan in `docs/plans/`.
- Move completed plans to `docs/history/` after verification, and update the
  roadmap item they satisfied.
- Preserve strategic context in `docs/vision.md`, but do not use the vision doc
  as an active backlog.

## Cadence

Run this loop at the start of each roadmap session, after any shipped milestone
work, and whenever a new request changes product priorities.

1. Read `docs/roadmap.md`, `docs/vision.md`, and any linked active plan docs.
2. Check whether the "Last PM review" date and "Current Focus" section still
   reflect the repository state.
3. Compare open roadmap items against shipped code, tests, and completed plan
   notes.
4. Decide whether each active item should stay active, move down, split, or be
   retired.
5. Confirm that the next implementation candidate has explicit acceptance
   criteria and validation expectations.
6. Update the roadmap and plan docs in the same change whenever priority or
   completion state changes.

## Intake Rules

New work enters in one of three places:

- `docs/roadmap.md`: user-visible outcomes, milestone-level product bets, and
  prioritized backlog items.
- `docs/plans/`: implementation-ready plans with scope, build order,
  acceptance criteria, risks, and validation.
- `docs/future/`: useful ideas that are not yet worth prioritizing, shaping, or
  tracking in the roadmap.

Do not add a roadmap item just because it is technically interesting. Tie it to
one of these product outcomes:

- Higher daily capture or triage throughput.
- More trustworthy retrieval, citations, or recovery.
- Better corpus coverage from sources the user actually uses.
- Lower setup or maintenance cost for a local-first system.
- Clearer exploration of entities, relationships, timelines, or collections.

## Priority Policy

Use the existing P0/P1/P2 labels for Milestone 5 and apply the same meaning to
future backlogs:

- **P0:** Blocks or materially improves the core daily workflow. Should have a
  near-term execution plan and validation path.
- **P1:** Meaningfully useful, but not a blocker for the current focus.
- **P2:** Valuable later, dependent on more corpus volume, or mostly polish.

Limit active P0s. If everything is P0, the PM has not made a product decision.

## Definition of Ready

An item is ready for implementation when it has:

- A clear user outcome.
- A bounded scope with explicit non-goals.
- Acceptance criteria that can be checked by tests, browser verification, CLI
  output, or a documented manual flow.
- Dependencies and sequencing called out.
- A target doc owner: roadmap only, existing plan, or new plan.

If any of these are missing, shape the item before implementation.

## Definition of Done

A roadmap item is done only when:

- The user-visible behavior is implemented.
- Relevant tests or manual verification have passed.
- The docs that describe the behavior are updated.
- The roadmap checkbox or milestone status reflects reality.
- Any linked plan is either updated with outcome notes or moved to
  `docs/history/`.

Do not mark future adjacent work complete just because related code changed.

## Execution Workflow

Use `software-dev-loop` for implementation work tied to an approved plan:

1. Select the smallest incomplete task from the active plan.
2. Restate scope and acceptance criteria.
3. Implement, review, validate, and commit that one task.
4. Update the plan only after the task is verified.
5. Update the roadmap when the product outcome is actually shipped.

If a roadmap item has no execution plan, draft one in `docs/plans/` before
implementation. For tiny documentation-only changes, update the roadmap directly
and record the rationale in the change summary.

## External Tracking

GitHub issues or Linear tickets may mirror roadmap items, but they are not the
source of truth unless the repo explicitly changes this policy. When external
tracking is used:

- Keep issue titles outcome-oriented, not file-oriented.
- Link each issue to the roadmap milestone and plan doc.
- Close issues only after the roadmap definition of done is met.
- Avoid duplicating long plan text in issues; link to the local plan.

## Review Checklist

Use this checklist before and after roadmap edits:

- Does the current focus match the actual best next product bet?
- Are active items few enough to drive decisions?
- Are P0s genuinely daily-workflow or trust-loop critical?
- Are platform expansions blocked behind their prerequisites?
- Is completed work reflected in roadmap status?
- Are stale plans moved to `docs/history/` or clearly marked as superseded?
- Can the next implementation task be started without product ambiguity?
