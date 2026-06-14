# Tauri Shell — Status

**TL;DR:** Code change complete. Hermione now has a Tauri v2 shell that starts a
backend sidecar and navigates to the local FastAPI-served web UI after the
backend prints a ready line.

## Phase status

| Phase | What | Tests added | Status |
|---|---|---:|---|
| 1 | Desktop shell + backend sidecar contract | 2 | Complete |

## Verification

- Focused launcher tests: 36 passed.
- Full Python suite: 288 passed.
- Rust Tauri shell: `cargo check` passed.
- Rust formatting: `cargo fmt --check` passed.
- Desktop web build: passed.
- Tauri app bundle: built `Hermione.app`.
- Web lint: still fails on existing unrelated React lint issues.

## Architecture

```text
┌──────────────┐      waits       ┌──────────────────┐
│ Tauri window │─────────────────▶│ hermione-backend │
└──────┬───────┘                  └────────┬─────────┘
       │                                   │
       │ navigate after ready              │ starts
       ▼                                   ▼
┌──────────────┐                   ┌──────────────┐
│ FastAPI web  │◀──── /api ───────▶│ API + worker │
│ UI at /      │                   │ + Postgres   │
└──────────────┘                   └──────────────┘
```

## Not done

- DMG packaging: intentionally out of scope; bundle target is the macOS `.app`.
- Bundled Python/uv runtime: out of scope for this local shell pass.
- Installer signing/notarization: out of scope.
