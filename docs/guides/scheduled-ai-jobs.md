# Scheduled AI jobs

Use **Settings → Schedules** to run a prompt periodically over records Lucid has already captured. Each run gets its own conversation with a coverage summary and links to supporting documents. The backend and its scheduled worker can run while the desktop client is closed. The selected model must be reachable when an answer needs inference.

## Create a schedule

1. Open **New schedule** and give it a name and a prompt. For example, “Summarize decisions and deadlines in yesterday’s captured email. Cite the original messages.”
2. Choose **Previous calendar day** or **Previous Monday–Sunday**. Lucid discovers sources automatically for every new run, including runs of existing schedules. A local model can search across your library sources and selected bank accounts whose access remains available. Unavailable or revoked accounts are excluded.
3. Select the scheduled-job default or choose a particular provider and model. An inherited schedule resolves the current default when each new run starts. A retry or follow-up keeps the model pinned to its original run. Plaid, Privacy and other financial evidence require local processing. A hosted run needs explicit consent and local clearance for its records, instructions and follow-up text.
4. Choose a recurrence and time zone. Check **Next three occurrences** before saving. **Test run** uses the current draft and model once. **Save schedule** enables future occurrences.

Lucid uses the IMAP server’s verified receipt time for connected email, the posting date for bank transactions, and Lucid’s capture time for eligible locally imported email and other sources. Local-run coverage identifies connected emails without a verified receipt time, stale sources and incomplete bank history. Hosted-run coverage is intentionally limited and omits these details.

The saved calendar zone determines the window. A daily run scheduled for Tuesday at 7 AM reviews Monday in that zone, including on daylight-saving transitions. A scheduled local time that falls inside a spring-forward gap is skipped. A repeated fall-back time runs once at its first occurrence.

## Scheduled-job tools

A new run begins with the prompt, calendar window and read-only tool definitions. The model chooses which tools to call and which records to open. For example, if you ask “Which receipts match last week’s posted charges?”, a local model can find the charges, look for emailed receipts with the same merchant or amount, open the candidates, and cite both sides of each match. The tools read data Lucid has already captured.

| Tool | Arguments | What it returns |
| --- | --- | --- |
| `list_sources` | None | Source handles, kinds and date basis. Local runs also include record counts for the window, last successful sync and history warnings. |
| `search_records` | Optional `query`, `source`, `kind`, `amount`, `currency`, `category`, `on_or_after`, `before`, `cursor`, `limit` | Numbered previews of matching records. Search text is a case-insensitive literal. Bank amounts use the exact signed value. The date filters narrow the run window. |
| `read_record` | `reference`, optional `offset` | Text from a record the run already found, up to 2,048 characters at a time. Follow `next_offset` to keep reading. |
| `inspect_record` | `reference`, optional `offset` | The record’s stored interpretation, including available summaries, entity mentions, classifications and extracted fields. Corrected fields reflect the saved evidence version. Follow `next_offset` for more. |
| `correlate_records` | `reference`, `relation`, optional `source`, `cursor`, `limit` | Candidates related by an existing link (`linked`), shared entity (`shared_entity`), amount and currency (`amount`), or merchant (`merchant`). Open the candidates to verify a match. |

Search and correlation return six previews by default, up to 16 per call. Use a returned `next_cursor` with the same filters to continue. Each `reference` is a numbered citation within the run. The model’s tool-call and token budgets bound the amount it can inspect.

A local run can discover financial sources alongside mail and other connections. The Library source also makes manually captured notes, files, URLs and imported email available locally. A hosted run needs your opt-in and can read eligible nonfinancial connector sources. Manually captured Library records stay local. The run’s coverage shows this limitation. Use a local model when your prompt needs financial data.

## Read and manage results

Open **Read operations** in the resulting Chat to see which tools ran and how many records they returned. Follow the numbered citations to inspect the supporting evidence.

Each new occurrence discovers the current sources and connected accounts. The initial attempt fixes the run’s evidence snapshot. Later imports belong to future runs, even if their receipt or posting dates fall inside the earlier window. Retries and follow-ups retain that run’s sources, dates and model. Runs created before automatic discovery keep their original access. A removed account, archived record or changed version can prevent replaying its evidence.

The selected model must support structured tool calls. A local synthetic trial with Qwen3.5 4B searched then opened a fictional receipt and cited the correct amount. Llama 3.2 3B’s tool use was inconsistent in the same trial. A model that fails to retrieve or cite evidence can leave a failed run with a reason in Run history. Choose a different model on a future run if needed.

Open a schedule’s **Run history**, or find the run in **Activity**. Check the reviewed count and any partial coverage before drawing conclusions. Local-run coverage also reports source freshness and omitted records. **Open chat** lets you ask follow-up questions about that run’s saved evidence. Source access is checked again on each follow-up. A new scheduled occurrence opens its own conversation.

**Run now** starts a separate run with the saved definition and the current time as its anchor. **Pause** stops future occurrences. A paused schedule still accepts **Run now** when it has no other active run. **Resume** starts with the next future occurrence. Pausing or editing a schedule preserves existing run history.

After backend downtime, Lucid runs the latest eligible occurrence within the preceding 24 hours and records earlier skipped occurrences. If the model is unavailable, check the model and endpoint settings, then use **Retry run** in run details. An interrupted request may already have reached the model. Retrying can use additional resources. A retry uses the original window, profile and saved evidence.

## Operate the worker

The source-free bundle starts the `scheduled-ai` service with `./lucid start`. The same launcher includes it when stopping or migrating the backend. Its two queues handle schedule dispatch and execution. Existing ingestion queues keep their configured policy. A new installation starts with no user schedules.

Use **Settings → Models & providers** to choose the scheduled-job default independently of Chat. Catalogs use the provider credentials and model settings in the private `operator.env`. Ollama uses `LLM_OLLAMA_BASE_URL`, `LLM_OLLAMA_API_KEY` and `LLM_OLLAMA_MODEL`. OpenRouter uses `LLM_OPENROUTER_API_KEY`. Direct OpenAI uses `LLM_OPENAI_API_KEY`. The bundled `configuration-inventory.env.example` lists the available settings. New choices use the three General tiers for each provider. Previously pinned schedules retain their model, including configured `SCHEDULED_AI_MODELS` aliases. Apply operator settings through the normal backend restart procedure.

After restoring a backup, review schedules and interrupted runs before explicitly resuming future occurrences. An older backup can predate a model request that already ran.
