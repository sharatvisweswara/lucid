# MCP Server

Hermione exposes its knowledge base through an MCP server. Any MCP-compatible client — Claude Desktop, Cursor, etc. — can connect and use the tools below.

## Starting the server

**During development:**

```bash
task mcp
```

**In production / as a long-running process:**

```bash
uv run hermione-mcp
```

The entry point is `hermione.mcp.server:main`, registered as the `hermione-mcp` console script in `pyproject.toml`.

## Configuring Claude Desktop

Add the following to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS):

```json
{
  "mcpServers": {
    "hermione": {
      "command": "uv",
      "args": ["run", "hermione-mcp"],
      "cwd": "/path/to/hermione"
    }
  }
}
```

Replace `/path/to/hermione` with the absolute path to this repo. Restart Claude Desktop after saving.

## Tools

### `ingest_url`

Fetches and ingests a URL into the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | The URL to fetch and ingest |

Returns a confirmation string with the assigned document ID, or an error message if ingestion failed.

---

### `ingest_note`

Ingests a short text note directly into the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | The note content |
| `title` | string | no | Optional title for the note |

Returns a confirmation string with the assigned document ID, or an error message if ingestion failed.

---

### `list_documents`

Lists documents in the knowledge base with their IDs, titles, and processing status.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `limit` | integer | no | Max documents to return (default: 50) |
| `status` | string | no | Filter by status: `pending`, `processing`, `ready`, `failed` |

Returns a list of lines in the format `id — title (status)`.

---

### `search`

Searches the knowledge base using hybrid retrieval. Returns one result per matching document, including its summary and the best-matching chunk.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes | Search query |
| `limit` | integer | no | Max results to return (default: 5) |
| `source_type` | string | no | Filter by source type (e.g. `url`, `note`) |

Returns a formatted list of results. Each result includes the document title, relevance score, source metadata, summary, and best-matching chunk.

---

### `retrieve_chunks`

Retrieves raw text chunks for use as RAG context. Unlike `search`, this returns individual chunks rather than one result per document.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes | Search query |
| `limit` | integer | no | Max chunks to return (default: 20) |
| `source_type` | string | no | Filter by source type |

Returns a list of chunks, each prefixed with its source document title and relevance score.

---

### `answer`

Asks a question and returns an answer grounded in the knowledge base. Internally retrieves relevant chunks and passes them as context to a language model.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes | The question to answer |
| `source_type` | string | no | Filter context to a specific source type |

Returns the generated answer followed by a list of source document titles.

---

### `search_entities`

Searches for named entities extracted from ingested documents.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | no | Name or keyword to search for |
| `entity_type` | string | no | Filter by type: `person`, `organization`, `project`, `product`, `topic`, `concept`, `location`, `event` |
| `limit` | integer | no | Max entities to return (default: 20) |

Returns a list of matching entities with their type, ID, document count, and optional description.

---

### `entity_documents`

Returns all documents that mention a given entity.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `entity_id` | integer | yes | Entity ID (from `search_entities`) |

Returns a list of document titles and IDs with mention counts.

---

### `document_entities`

Returns all entities extracted from a given document.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `document_id` | string | yes | Document UUID |

Returns a list of entities with their type, ID, and description.

---

### `document_links`

Returns typed relationships between a document and other documents in the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `document_id` | string | yes | Document UUID |

Returns a list of links. Each link includes the relationship type, direction (`outgoing` or `incoming`), the related document title, a confidence score, and an evidence string if available.

## Resources

No MCP resources are currently exposed. All access is through tools.
