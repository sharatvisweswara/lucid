# Scheduled AI jobs

Use **Settings → Schedules** to run a prompt periodically over records Lucid has already captured. Each run gets its own conversation with a coverage summary and links to supporting documents. The backend and its scheduled worker can run while the desktop client is closed. The selected model must be reachable when an answer needs inference.

## Create a schedule

1. Open **New schedule** and give it a name and a prompt. For example, “Summarize decisions and deadlines in yesterday’s captured email. Cite the original messages.”
2. Choose **Previous calendar day** or **Previous Monday–Sunday**. Select a date basis, one or more sources, and any required accounts.
3. Select the scheduled-job default or choose a particular provider and model. An inherited schedule resolves the current default when each new run starts. A retry or follow-up keeps the model pinned to its original run. Plaid, Privacy and other financial evidence require local processing. A hosted run needs explicit consent and local clearance for its records, instructions and follow-up text.
4. Choose a recurrence and time zone. Check **Next three occurrences** before saving. **Test run** uses the current draft and model once. **Save schedule** enables future occurrences.

| Date used | Records reviewed |
| --- | --- |
| Captured by Lucid | Documents from the selected sources admitted during the window, using their Lucid creation times. |
| Email received | Captured messages from selected email sources whose IMAP server supplied a receipt timestamp. Older messages without that timestamp are reported in the coverage summary. |
| Transaction posted | Current posted transactions already imported for the selected Plaid accounts. A prompt can ask about candidate duplicates with the same account, currency, amount and merchant within two days. Open both citations to investigate. |
| Date by source · combine sources | Verified email receipt time for mail, posting date for each selected bank account, and capture time for other selected sources. |

The saved calendar zone determines the window. A daily run scheduled for Tuesday at 7 AM reviews Monday in that zone, including on daylight-saving transitions. A scheduled local time that falls inside a spring-forward gap is skipped. A repeated fall-back time runs once at its first occurrence.

## Read and manage results

New runs send the prompt and calendar window to the pinned model first. The model can discover the granted sources, search and page through records, open details and stored interpretations, or look for connections. For example, select a mailbox and one bank account, choose **Date by source**, and ask “Which emailed receipts correspond to this week’s posted charges? Cite both records and explain unmatched items.” Search results include previews. Open **Read operations** in the resulting Chat to see which operations ran and how many records each returned. The source links show which records support the answer.

Lucid fixes the acquisition boundary when the first attempt starts. Records captured after that point stay outside the run even when their receipt or posting date falls in its calendar window. A follow-up may read additional records inside the same grants and window. A removed account, archived record or changed version can prevent an old conversation from reading or replaying its evidence. Tool calls, result pages and token limits bound the work. Read counts and source freshness indicate what the model actually inspected. Before tool-driven runs, Lucid supplied the first 64 eligible records up front; existing runs retain their saved evidence.

The selected model must support structured tool calls. A local synthetic trial with Qwen3.5 4B searched then opened a fictional receipt and cited the correct amount. Llama 3.2 3B’s tool use was inconsistent in the same trial. A model that fails to retrieve or cite evidence can leave a failed run with a reason in Run history. Choose a different model on a future run if needed.

Open a schedule’s **Run history**, or find the run in **Activity**. Check the reviewed count, source freshness, omitted records and any partial coverage before drawing conclusions. **Open chat** lets you ask follow-up questions about that run’s saved evidence. Source access is checked again on each follow-up. A new scheduled occurrence opens its own conversation.

**Run now** starts a separate run with the saved definition and the current time as its anchor. **Pause** stops future occurrences. A paused schedule still accepts **Run now** when it has no other active run. **Resume** starts with the next future occurrence. Pausing or editing a schedule preserves existing run history.

After backend downtime, Lucid runs the latest eligible occurrence within the preceding 24 hours and records earlier skipped occurrences. If the model is unavailable, check the model and endpoint settings, then use **Retry run** in run details. An interrupted request may already have reached the model. Retrying can use additional resources. A retry uses the original window, profile and saved evidence.

## Operate the worker

The source-free bundle starts the `scheduled-ai` service with `./lucid start`. The same launcher includes it when stopping or migrating the backend. Its two queues handle schedule dispatch and execution. Existing ingestion queues keep their configured policy. A new installation starts with no user schedules.

Use **Settings → Models & providers** to choose the scheduled-job default independently of Chat. Catalogs use the provider credentials and model settings in the private `operator.env`. New choices use the three General tiers for each provider. Previously pinned schedules retain their model, including configured `SCHEDULED_AI_MODELS` aliases. Apply operator settings through the normal backend restart procedure. [Provider configuration](backend-deployment.md#model-providers-and-routing)

After restoring a backup, review schedules and interrupted runs before explicitly resuming future occurrences. An older backup can predate a model request that already ran.
