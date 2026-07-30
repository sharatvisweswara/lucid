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

## What Did Not Work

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
- Do not dispatch into a terminal blocked by the Codex update prompt. Clear the
  prompt first, then wait for `tui-idle`.
- Do not claim a worker was orchestrated unless `task-create`,
  `dispatch --inject`, and `dispatch-show` prove the task and dispatch exist.

## Command Pattern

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

