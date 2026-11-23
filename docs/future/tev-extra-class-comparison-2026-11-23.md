# Tev 0.8B: other/unknown and informational-article additions

## Result

Adding these labels did **not** correct the Netflix false order/reservation tags.
The four existing probabilities were identical before and after adding categories,
in both current app-style independent requests and native multi-question requests.
The new labels introduced additional false positives on this targeted screen.
No live app configuration, category registry, stored document results, summaries,
extraction behavior or cutoff was changed.

## Frozen experiment

- Cached `hermione-tev-8k` (Tev1 0.8B), context 8,192; same four existing definitions and 0.5 cutoffs.
- Same original Netflix article and original visa email as the previous comparison,
  plus six authored controls: order, hotel booking, bank statement, dinner invitation,
  mixed order/booking, and membership application. Original source text, not generated summaries.
- Three cumulative arms: original four categories; add other/unknown; then add informational article too.
- Other/unknown means **none of the defined categories applies**, including insufficient
  evidence for any category. Its definition lists the categories and is updated in
  the third arm to exclude informational articles too. It does not represent a
  calibrated uncertainty measurement. Definition text and expected labels were frozen before inference.
- Informational article means informational/educational article, blog post, news,
  explainer or research discussion; individual messages and transactional/application
  notices are explicitly excluded. Informational articles may also carry applicable
  personal-topic categories: this remains multi-label, with no argmax, veto or probability normalization.
- Evaluate both sequential one-question requests (the app behavior) and a separate
  multi-question native API diagnostic. Byte-identical requests within this study
  are cached and referenced across arms; unchanged single-question scores are reused,
  not claimed to be independently repeated. Historical source hash matches are retained.
- 48 document/arm/mode observations, 80 unique native requests, zero failures.
  Every native request/response, source hash and cross-arm cache reference is retained.
  All 48 outputs and their referenced requests passed finite-score and completeness audits.

## Netflix original-source scores

Current app-style requests; cutoff 50%:

| Category | Baseline | + Other/unknown | + Other and article |
|---|---:|---:|---:|
| Finance | 24.68% | 24.68% | 24.68% |
| Travel | 7.79% | 7.79% | 7.79% |
| Order | **52.82%** | **52.82%** | **52.82%** |
| Reservation | **54.45%** | **54.45%** | **54.45%** |
| Other/unknown | — | **75.66%** | **81.00%** |
| Informational article | — | — | **97.11%** |

The article is recognized, but the two erroneous personal labels remain. Other/unknown
also fires despite its incompatibility with the selected known categories. Sending
all questions in one request produces the same selected labels. The batched backend
has small numerical differences from one-question requests (largest existing-class
absolute difference across the cohort: 0.02223), but **zero change when adding
questions within the batched mode**.

## Eight-case results

An exact result requires the entire selected set, including new labels, to match
that arm's frozen expected set. This is a stricter and changing target; the original
personal-category accuracy is shown separately to make that distinction clear.

| Variant | Original four categories correct | Complete expanded label set correct |
|---|---:|---:|
| Baseline | 5/8 | 5/8 |
| Add other/unknown | 5/8 | 2/8 |
| Add other/unknown + informational article | 5/8 | 0/8 |

The same counts hold in both request modes. The 0/8 is **not** evidence that the
original four categories worsened: they stayed unchanged. It reflects errors in
the added labels alongside the original errors.

The article label fired on Netflix correctly, but also incorrectly on the visa
notice (68.88%), bank statement, hotel booking, order confirmation and mixed
order/booking control: five false article positives among seven non-article cases.
The visa notice also acquired other/unknown (55.45%) while retaining travel (84.44%).
The dinner invitation and membership application did not receive the expected other
label. Only one positive informational article is present, so article sensitivity
cannot be generalized from this screen.

## Interpretation and next step

Independent binary questions do not gain a competing alternative merely because a
new question is added. The native multi-question test also showed no such competition
for these requests. An article label can be useful as a separate document-form facet,
but this Tev prompt/model combination is too broad on the tested transactional notices.
An unknown state can instead be derived when no accepted topic applies; that is a
separate policy choice, not a model probability and not implemented here. Suppressing
all personal labels whenever article wins would lose genuine finance/travel articles
and undermine the requested multi-label behavior.

These additions do not change the previous recommendation of D3 4B at 8K for the
next local trial. This is a targeted eight-case screen, not population accuracy,
not a calibrated probability study, and not a reason to expand the app taxonomy
without further representative originals. Exact candidate definitions are retained
in the frozen protocol, allowing analysis or a revised experiment without losing raw data.

## Resource use and evidence

Requests used the existing cross-process model-admission lock and `keep_alive=0`.
They ran sequentially, including the bounded multi-question requests; no hosted
model calls or downloads were needed. Peak Ollama-reported model allocation was
approximately 2.17 GiB (not measured process RSS), memory pressure stayed normal,
and swap did not grow. No resource recovery was needed. The batched API reports
aggregate input usage across questions (maximum 20,012 tokens for the six-question
article request); it does not represent a single 20K source fitted into 8K context.
The same complete source is supplied as in the prior study, around 3.2K tokens for
Netflix, with no windowing or truncation introduced here.

- [Frozen exact definitions/protocol](/private/tmp/hermione-tev-extra-classes-20261123/protocol.json).
- [Per-document scores and audits](/private/tmp/hermione-tev-extra-classes-20261123/summary.json).
- [Raw private requests and responses](/private/tmp/hermione-tev-extra-classes-20261123/raw.private.jsonl).
- [Resource samples](/private/tmp/hermione-tev-extra-classes-20261123/resources.json).
- [Private evidence archive](/private/tmp/hermione-tev-extra-classes-20261123/evidence.private.tar.gz).

Archive: 47,941 bytes; 15 hashed payloads; SHA-256 `d12df0abb6332518818de764dea9ab4207727c2e1f97c0dcb8488778be133742`. Read-back checksum verification passed.
