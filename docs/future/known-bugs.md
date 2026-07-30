# Known Bugs

Track observed product defects here until they are shaped and dispatched as a
single scoped maintenance batch. This is not the roadmap; each item needs
reproduction evidence and acceptance criteria before implementation.

## Open

### RSS feed item titles fall back to the host publisher name

- Observed: 2026-07-30
- Surface: Inbox and detail pane
- Severity: High data-quality impact; deferred while P0 workflow work is active.
- Reproduction: add the "Stories by Netflix Technology Blog on Medium" RSS
  source and allow it to sync. Distinct entries are displayed with the title
  `Medium`, while their article-specific titles appear in the extracted body.
- Expected: use the feed entry's article title; use the publisher/host name only
  as a fallback when no entry title is available.
- Investigation prompts: compare the parsed RSS entry fields with the document
  title chosen during stream ingestion; preserve the source title separately
  from the publisher label in the UI.
- Dispatch criterion: combine with other observed ingestion/data-quality defects
  once each has a reproduction and explicit acceptance criteria.

### Dockerized PDF ingestion fails before normalization

- Observed: 2026-07-30
- Surface: File/URL PDF ingestion in the Dockerized backend stack.
- Severity: High; blocks a core supported source type.
- Reproduction: ingest
  `https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf` through
  `POST /api/ingest/url` in the clean Compose stack. The document enters
  `failed` status during Docling's standard PDF pipeline initialization.
- Actual: `docling_ibm_models` imports OpenCV, which raises
  `ImportError: libxcb.so.1: cannot open shared object file`.
- Expected: the backend image includes the required runtime libraries, or PDF
  pipeline configuration avoids an unavailable dependency; a text-native PDF
  should reach `ready` state with normalized content and chunks.
- Investigation prompts: identify the minimal Debian runtime package set for
  the installed OpenCV wheel and verify both text-native and scanned PDFs.
- Dispatch criterion: include a Docker-backed PDF ingestion regression test and
  validate the image from a clean build.

### Desktop "Open source" link does not open the external URL

- Observed: 2026-07-30
- Surface: Document detail pane in the Tauri desktop app.
- Severity: Medium; provenance is visible but cannot be followed from the
  native client.
- Reproduction: open an ingested URL-backed document in the desktop app and
  select **Open source**. No browser window or external URL is opened.
- Actual: `ItemDetailPane` renders a browser-style
  `<a href=... target="_blank">` link. The browser e2e test asserts only that
  the link is visible, so it does not exercise Tauri's external-navigation
  behavior.
- Expected: selecting **Open source** opens the document URL in the user's
  default browser and preserves the desktop app state.
- Investigation prompts: use Tauri's supported external-open mechanism and
  permissions, then add a desktop-aware seam/test around the navigation action.
- Dispatch criterion: verify against a real Tauri dev build and retain browser
  behavior for the web deployment.
