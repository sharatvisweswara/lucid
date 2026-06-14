# Phase 1 — Desktop Shell

## Goal

Add a Tauri desktop shell that starts the existing Hermione backend through a
sidecar and loads the FastAPI-served web UI.

## Scope

**In:** launcher sidecar command, Tauri scaffold, Rust sidecar bridge, package
scripts, focused launcher tests, and build verification.

**Out:** installer signing/notarization, bundled Python/uv runtime, new UI
screens, database changes, and DMG packaging.

## Files modified

- `.gitignore`: ignore generated Tauri artifacts.
- `docs/ARCHITECTURE.md`: document the desktop shell boundary.
- `src/hermione/launcher.py`: add desktop backend runner and ready-line contract.
- `src/hermione/cli/app.py`: add `hermione desktop-backend`.
- `tests/test_launcher.py`: cover desktop env and ready-line behavior.
- `web/package.json`, `web/package-lock.json`: add desktop/Tauri scripts and CLI.
- `src-tauri/`: add Tauri shell, config, icon, sidecar bridge, and prep script.

## Tests added

- `tests/test_launcher.py::test_build_instance_env_desktop_adds_tauri_dev_origin`
- `tests/test_launcher.py::test_desktop_ready_line_is_machine_readable`

## Rollback

Revert the files above. No schema or data migration is involved.
