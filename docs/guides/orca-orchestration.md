# Orca Orchestration Notes

Use this note when a future session needs to dispatch supervised workers from
this repo. It records the path that worked on 2026-07-30 and the failure modes
that cost time.

## What Worked

- Use the `orchestration` skill first, then load the live Orca guide with
  `/usr/local/bin/orca skills get orchestration`. The local skill is only a
  stub; the binary prints the version-matched command reference.
- Resolve Orca to `/usr/local/bin/orca` in this macOS session when
  `ORCA_CLI_COMMAND` and `ORCA_DEV_REPO_ROOT` are unset.
- Check runtime state with `/usr/local/bin/orca status --json` before creating
  tasks or terminals.
- If the runtime is not reachable, launch it with
  `/usr/local/bin/orca open --json`. In this environment it required escalated
  execution; sandboxed Orca RPCs reported `runtime_unavailable` even after a
  successful launch.
- Use escalated Orca RPCs consistently after launch. `orca open` reported a
  ready runtime, but non-escalated `terminal create` and `task-create` could
  not connect to it.
- Create a worker in the active worktree for scoped work that depends on the
  current checkout:
  `/usr/local/bin/orca terminal create --worktree active --title <name> --command codex --json`.
- Wait for the Codex TUI before injecting work:
  `/usr/local/bin/orca terminal wait --terminal <handle> --for tui-idle --timeout-ms 60000 --json`.
- If a new Codex terminal stops on the update prompt, send `2` plus Enter to
  skip the update. Do not update tooling in the middle of repo work unless the
  user explicitly asks.
- Create a tracked task with
  `/usr/local/bin/orca orchestration task-create --spec '<task brief>' --json`,
  then inject it with
  `/usr/local/bin/orca orchestration dispatch --task <task_id> --to <handle> --inject --json`.
- Verify provenance before claiming orchestration:
  `/usr/local/bin/orca orchestration task-list --brief --json` and
  `/usr/local/bin/orca orchestration dispatch-show --task <task_id> --json`.
- Wait for completion with
  `/usr/local/bin/orca orchestration check --wait --types worker_done,escalation,decision_gate --timeout-ms 900000 --json`.
- Treat `check --wait` keepalives as normal. Use read-only
  `/usr/local/bin/orca terminal read --terminal <handle> --json` for liveness
  if a worker is quiet for a few minutes.
- For roadmap execution, the effective loop was implementation worker, separate
  review-and-fix worker, then commit worker. The review worker caught and fixed
  a real lifecycle regression that the first implementation worker missed.
- For parallel independent roadmap items, agent-first worktree creation worked
  well:
  `/usr/local/bin/orca worktree create --repo id:<repo_id> --name <task-name> --no-parent --agent codex --json`.
  This created a top-level Orca worktree from `origin/main`, checked out a
  branch named like `sharatvisweswara/<task-name>`, and returned the one agent
  handle to dispatch to.
- Before creating any top-level worker, commit the intended coordinator state,
  push `main` to `origin`, and verify local `main` and `origin/main` resolve to
  the same commit. Orca uses the remote baseline, so this prevents workers from
  starting without recently committed code or documentation.
- Separate worktree workers can be dispatched concurrently with normal
  orchestration tasks. The useful pattern was: create both worktrees, wait for
  both Codex TUIs, inject both tasks, then use one coordinator-side
  `check --wait` loop and validate each returned payload before acting on it.
- Let worktree workers commit their own scoped branch work when the task brief
  says so. Merging those commits back to `main` from the main checkout was
  straightforward after confirming each worker worktree was clean.
- Fast-forward merge worked when `main` had not diverged from the worker branch.
  When two workers touched `docs/roadmap.md`, the second merge produced a normal
  content conflict; resolving the adjacent plan-index rows and committing the
  merge preserved both workers' documentation updates.
- After merging worktree branches, run a combined targeted validation pass in the
  main checkout. Worker-local validation proves each branch; main validation
  catches integration or conflict-resolution mistakes.
- Close completed worktree worker terminals with
  `/usr/local/bin/orca terminal close --terminal <handle> --json` after their
  branches are merged and final status is clean.

## What Did Not Work

- Do not dispatch a top-level worktree from an unpushed local `main`. Its
  `origin/main` baseline can omit recent commits, leaving workers unable to see
  the current task context. Push and verify the remote branch first.
- Do not assume Orca runtime RPCs work in the default sandbox. In this session
  sandboxed calls returned `runtime_unavailable`; the same commands worked with
  escalation.
- Do not use `orca orchestration task-list` without filtering or tight output
  limits as a primary status view. The global task list is large and can produce
  noisy, truncated output. Use `dispatch-show --task <id>` for the task you
  just created.
- Do not treat the first `worker_done` returned by `check --wait` as
  necessarily belonging to the worker you are currently waiting on. Older
  unread messages may be delivered first; inspect `payload.taskId` and
  `payload.dispatchId`.
- Do not create a fresh worktree just for convenience. The active worktree path
  worked for sequential implementation, review, and commit workers.
- Do not avoid separate worktrees when the user explicitly asks for them. In
  that case, create top-level worktrees with `--no-parent` for independent tasks
  rather than sharing the active checkout.
- Do not dispatch into a terminal blocked by the Codex update prompt. Clear the
  prompt first, then wait for `tui-idle`.
- Do not claim a worker was orchestrated unless `task-create`,
  `dispatch --inject`, and `dispatch-show` prove the task and dispatch exist.
- Do not assume `worker_done` means the code is already on `main`. Worktree
  workers can commit on their own branches; the coordinator still needs to
  verify branch status and merge back.
- Do not expect all merge-backs to be fast-forward. Parallel workers commonly
  conflict in roadmap or plan docs even when their code changes are independent.
- Do not leave worktree worker terminals open after completion unless continued
  inspection is needed. Close the terminal handle explicitly; remove/archive the
  worktree separately only if requested.

## Lifecycle Identity Failure Recovery

Orca may accept task creation and worker dispatch but reject worker-originated
`worker_done` and `check` commands with `legacy_read_only`, for example:

> This retained legacy coordinator could not prove its original process identity.

This is an orchestration-authority failure, not evidence that a worker failed or
that its code should be discarded. In the 2026-07-30 inbox bulk-actions run,
the Run was recorded as current but each dispatched worker showed
`launch_token_hash: null`; the worker lifecycle calls were rejected while
coordinator-side inspection and `task-update` still worked.

When this happens:

1. Do not repeatedly retry the worker's lifecycle command or redispatch the
   task. Read the worker directly with
   `/usr/local/bin/orca orchestration worker-read --dispatch <dispatch_id> --json`
   and inspect its commit, changed files, and reported validation.
2. Confirm the work independently in the shared checkout (`git show`,
   `git status --short`, and the relevant test command). Only then reconcile the
   tracked task with `/usr/local/bin/orca orchestration task-update --id
   <task_id> --status completed --result '<verification JSON>' --json`.
3. Inspect the dispatch with `worker-show`. A missing launch-token hash and a
   rejected worker lifecycle command identify this failure mode; terminal-handle
   changes after settlement are not the root cause.
4. Close the completed worker terminal only after direct verification and task
   reconciliation.

The current retained coordinator cannot repair this authority chain itself:
`orca orchestration run-use --takeover-legacy` requires an Orca-recognized live
coordinator terminal and will reject the affected session. For future supervised
work, start a fresh coordinator agent terminal under the current Orca runtime,
then create or bind a new Run before dispatching workers. Do not claim automatic
`worker_done` provenance for a run that needed this fallback; record the manual
verification in the task result instead.

## Command Pattern

### Active Worktree Worker

```bash
/usr/local/bin/orca status --json
/usr/local/bin/orca open --json
/usr/local/bin/orca terminal create --worktree active --title <name> --command codex --json
/usr/local/bin/orca terminal wait --terminal <handle> --for tui-idle --timeout-ms 60000 --json
/usr/local/bin/orca orchestration task-create --spec '<scoped task brief>' --json
/usr/local/bin/orca orchestration dispatch --task <task_id> --to <handle> --inject --json
/usr/local/bin/orca orchestration dispatch-show --task <task_id> --json
/usr/local/bin/orca orchestration check --wait --types worker_done,escalation,decision_gate --timeout-ms 900000 --json
```

### Separate Worktree Worker

Use this when the user asks for separate worktrees, or when isolation is required
by the task.

First make the intended base commit available to Orca:

```bash
git status --short
git push origin main
git rev-parse main origin/main
```

Proceed only when the two revisions match.

```bash
/usr/local/bin/orca repo show --repo path:/Users/sharat/Projects/hermione --json
/usr/local/bin/orca worktree create --repo id:<repo_id> --name <task-name> --no-parent --agent codex --json
/usr/local/bin/orca terminal wait --terminal <startupTerminal.handle> --for tui-idle --timeout-ms 60000 --json
/usr/local/bin/orca orchestration task-create --spec '<scoped task brief, including worktree path and branch>' --json
/usr/local/bin/orca orchestration dispatch --task <task_id> --to <startupTerminal.handle> --inject --json
/usr/local/bin/orca orchestration dispatch-show --task <task_id> --json
/usr/local/bin/orca orchestration check --wait --types worker_done,escalation,decision_gate --timeout-ms 900000 --json
```

For concurrent worktree workers, repeat the worktree-create/task-create/dispatch
sequence once per worker, then keep calling `check --wait`. A returned
notification is event-driven from the worker, not manual polling, but it may
deliver older unread lifecycle messages first. Always confirm the payload IDs
before merging or reporting completion.

### Merge Back To Main

```bash
git status --short
git log -1 --format=%H%n%s <worker-branch>
git -C <worker-worktree-path> status --short
git merge --ff-only <worker-branch>
```

If fast-forward fails because `main` advanced, use a normal merge:

```bash
git merge <worker-branch>
# Resolve conflicts.
git add <resolved-files>
git commit --no-edit
```

After every merge or merge conflict resolution, run a targeted integration
validation command in the main checkout and confirm `git status --short` is
clean.

If a worker completion arrives, confirm it matches the active task:

```json
{
  "payload": {
    "taskId": "<task_id>",
    "dispatchId": "<dispatch_id>"
  }
}
```

## Prompting Notes

Good worker prompts included:

- The exact roadmap or plan item.
- The repo path and files/docs to read first.
- Explicit non-goals and scope boundaries.
- Concrete acceptance criteria.
- Required tests or validation commands.
- Whether the worker may commit. For implementation and review workers, say
  "Do not commit"; reserve commits for a dedicated commit worker.
- For separate worktree workers, include the exact worktree path, branch name,
  whether the worker should commit, and "do not push" unless publishing is part
  of the requested workflow.
