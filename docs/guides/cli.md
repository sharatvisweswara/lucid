# CLI Reference

Entry point: `lucid` (or `task cli` during development). Start the backend first,
then configure the CLI with its trusted origin before running API-backed commands:

```sh
lucid endpoint set http://127.0.0.1:8000
lucid endpoint show
lucid endpoint test
```

Use the actual trusted backend origin if it differs. `set` verifies and saves it;
`test` checks connectivity without changing the saved setting.

---

## ingest

### `lucid ingest file <path>`

Ingest a local file into the knowledge base.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `path` | yes | Path to the file to ingest |

**Example**

```
lucid ingest file ~/Downloads/paper.pdf
```

---

### `lucid ingest url <url>`

Fetch and ingest a URL into the knowledge base.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `url` | yes | URL to fetch and ingest |

**Example**

```
lucid ingest url https://example.com/article
```

---

### `lucid ingest note <text>`

Ingest a short text note into the knowledge base.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `text` | yes | Note body |

**Options**

| Flag | Default | Description |
|---|---|---|
| `--title TEXT` | _(empty)_ | Optional title for the note |

**Example**

```
lucid ingest note "Meeting notes from 2026-06-06" --title "Weekly sync"
```

---

## docs

### `lucid docs list`

List all indexed documents, showing ID, title, and processing status.

**Options**

| Flag | Default | Description |
|---|---|---|
| `--limit INT` | `50` | Maximum number of documents to return |
| `--status TEXT` | _(all)_ | Filter by status: `pending`, `processing`, `ready`, or `failed` |

**Example**

```
lucid docs list
lucid docs list --status ready --limit 20
```

---

## inbox

### `lucid inbox list --segment snoozed`

List Focus, Archive, or Snoozed Inbox items. Snoozed rows include their canonical
UTC schedule.

### `lucid inbox snooze <document-id> --until <RFC3339>`

Snooze an active Inbox item until an absolute future timestamp with an explicit
UTC offset.

### `lucid inbox unsnooze <document-id> --expected-until <RFC3339>`

Cancel the exact schedule returned by `inbox list`. A stale value safely returns
a conflict instead of cancelling a newer reminder.

---

## query

### `lucid query search <query>`

Search the knowledge base using hybrid retrieval. Returns ranked results with titles, scores, summaries, and best-matching chunk.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `query` | yes | Search query string |

**Options**

| Flag | Default | Description |
|---|---|---|
| `--limit INT` | `5` | Maximum number of results to return |
| `--source TEXT` | _(all)_ | Filter by source type: `url`, `file`, or `note` |

**Example**

```
lucid query search "transformer attention mechanism" --limit 10 --source url
```

---

### `lucid query answer <question>`

Ask a question and receive an answer grounded in the knowledge base. Retrieves relevant chunks as context and generates a response.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `question` | yes | Question to answer |

**Options**

| Flag | Default | Description |
|---|---|---|
| `--limit INT` | `10` | Maximum number of chunks to use as context |
| `--source TEXT` | _(all)_ | Filter by source type: `url`, `file`, or `note` |

**Example**

```
lucid query answer "What did the paper say about fine-tuning?" --source file
```

---

## graph

### `lucid graph entities`

List extracted entities, sorted by document count (most referenced first).

**Options**

| Flag | Default | Description |
|---|---|---|
| `--query TEXT` | _(all)_ | Filter by name (substring match) |
| `--type TEXT` | _(all)_ | Filter by entity type: `person`, `organization`, `project`, `product`, `location`, or `event` |
| `--limit INT` | `20` | Maximum number of results |

**Example**

```
lucid graph entities --type person --limit 50
lucid graph entities --query "OpenAI"
```

---

### `lucid graph entity <entity-id>`

Show all documents that mention a given entity.

If `<entity-id>` is a retained source ID from an earlier merge, the command
reports the canonical entity ID before showing its documents.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `entity-id` | yes | Positive integer entity ID (from `graph entities`) |

**Example**

```
lucid graph entity 42
```

---

### `lucid graph entity merge <source-id> <target-id> --yes`

Merge an exact duplicate source entity into the exact canonical entity to keep.
This transfers the source's document evidence and retains the source ID as a
resolvable redirect. It is destructive to evidence placement, so the command
refuses unless `--yes` is supplied.

Both IDs must be positive integer entity IDs. The result names both the source
and canonical IDs; replaying the same merge is safe and reports the existing
canonical result. For retry tracking across clients, pass an optional
`--idempotency-key <key>`; omitting it preserves the merge's intrinsic
same-source/same-target replay behavior.

**Example**

```
lucid graph entity merge 7 9 --yes
lucid graph entity merge 7 9 --yes --idempotency-key merge-open-ai-7-9
```

---

### `lucid graph entity alias add <entity-id> <name>`

Add an alternate spelling to an exact canonical entity ID. Quote names that
contain spaces. Alias addition does not change existing document mentions.

**Example**

```
lucid graph entity alias add 9 "Open AI Labs"
```

---

### `lucid graph entity alias list <entity-id>`

List manual aliases and retained merged-source spellings. A retired entity ID
is resolved and reported as its canonical ID.

**Example**

```
lucid graph entity alias list 7
```

---

### `lucid graph entity alias remove <entity-id> <alias-id> --yes`

Remove one manual alias by its exact canonical entity and alias IDs. This
operation refuses unless `--yes` is supplied. Merged-source spellings are
provenance records and have no removable alias ID.

**Example**

```
lucid graph entity alias remove 9 11 --yes
```

---

### `lucid graph doc-entities <document-id>`

List entities extracted from a specific document.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `document-id` | yes | UUID of the document |

**Example**

```
lucid graph doc-entities 550e8400-e29b-41d4-a716-446655440000
```

---

### `lucid graph links <document-id>`

Show typed document-to-document relationships for a given document. Each link shows direction (`outgoing`/`incoming`), relationship type, score, the related document title, and supporting evidence.

**Arguments**

| Name | Required | Description |
|---|---|---|
| `document-id` | yes | UUID of the document |

**Example**

```
lucid graph links 550e8400-e29b-41d4-a716-446655440000
```

---

## Backend operations

The `lucid` CLI is a client: every command above talks to a backend over
HTTP. Running and migrating the backend is done with separate entrypoints, not
through this CLI:

| Entrypoint | Purpose |
|---|---|
| `lucid-api` | Serve the FastAPI HTTP API. |
| `lucid-worker` | Run the background worker (parsing, embedding, summarization, entity extraction, stream polling). |
| `lucid-migrate` | Apply all backend schema — relational migrations (which seed the source types) plus procrastinate's task-queue schema. Idempotent. |

Source-type seeding is part of the migrations, so a freshly migrated database
is ready to ingest with no extra step. For local development these run via
`task api`, `task worker`, and `task migrate`; the Dockerized backend runs them
as the `api`, `worker`, and one-shot `migrate` services. See the
[backend deployment guide](backend-deployment.md).
