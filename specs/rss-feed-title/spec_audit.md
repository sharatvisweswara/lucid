# Spec Audit

## Problem

RSS subscriptions created from the web UI persist the feed URL as the visible stream label because the API create path does not resolve the feed's channel title when `title` is omitted.

## Expected behavior

When creating an RSS stream with only a URL, the backend should fetch the feed title and persist it as `streams.title` when available. If the feed title cannot be resolved, creation should still succeed and fall back to the URL.

## Scope

- `src/hermione/api/routers/streams.py`
- `src/hermione/ingest/streams/rss.py`
- `tests/test_api.py`
- `tests/test_rss_acquire.py`

## Risk

Low. This is a creation-time metadata fix for existing RSS streams, not a schema or polling change.
