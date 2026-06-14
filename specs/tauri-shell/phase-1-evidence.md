# Phase 1 — Evidence

## RED

```text
$ uv run pytest tests/test_launcher.py -q
2 failed, 34 passed in 3.17s

Failures:
- build_instance_env() got an unexpected keyword argument 'desktop'
- build_api_command() got an unexpected keyword argument 'static_web' (removed
  during self-review as a no-op surface)
```

## GREEN

```text
$ uv run pytest tests/test_launcher.py -q
36 passed in 3.92s
```

```text
$ uv run ruff check src/hermione/launcher.py src/hermione/cli/app.py tests/test_launcher.py
All checks passed!
```

```text
$ cargo fmt --check
passed
```

```text
$ cargo check
Finished `dev` profile [unoptimized + debuginfo] target(s) in 2.89s
```

```text
$ npm run build:desktop
✓ built in 182ms
Warning: Some chunks are larger than 500 kB after minification.
```

```text
$ npm run tauri:build
Finished 1 bundle at:
/Users/sharat/Projects/hermione/src-tauri/target/release/bundle/macos/Hermione.app
```

```text
$ task test
288 passed in 588.27s (0:09:48)
```

## Known unrelated verification result

```text
$ npm run lint
failed
```

The lint failure is in pre-existing React files not touched by this change:
`web/src/pages/IntelligencePage.tsx` has one `react-hooks/set-state-in-effect`
error, with warnings in `VirtualList.tsx`, `InboxPage.tsx`, and
`QuarantinePage.tsx`.
