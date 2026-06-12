# RSS Feed Title Fix

Update RSS stream creation so the backend resolves the feed title when the caller omits one.

## Plan

1. Add a shared helper for resolving an RSS feed title from a URL.
2. Use that helper in the HTTP stream create route when `kind == "rss"` and no title is provided.
3. Add tests covering the helper and the API create path.
