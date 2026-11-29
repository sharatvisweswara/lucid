"""Email triage — admission control and labeling for stream items.

Pipeline (cheapest-first):
  1. Deny list  → rejected (no LLM)
  2. Allow list → indexed  (no LLM)
  3. Bulk headers → quarantined (no LLM)
  4. LLM classifier → scores → policy decision
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from email.message import Message

import httpx

from lucid.ingest.streams.imap import decode_mail_header
from lucid.models.knowledge import EmailTriageConfig, TriageDisposition
from lucid.pipeline_models import current_provider, generation_parameters, own_http_client, routed

log = logging.getLogger(__name__)

CLASSIFIER_VERSION = "v1"
POLICY_VERSION = "v1"

_EMAIL_RE = re.compile(r"<([^>]+)>")


def _extract_email_address(from_header: str) -> str:
    """Pull the bare address out of a From header ('Name <addr>' or 'addr')."""
    m = _EMAIL_RE.search(from_header)
    if m:
        return m.group(1).strip().lower()
    return from_header.strip().lower()


def _sender_domain(email_addr: str) -> str:
    if "@" in email_addr:
        return email_addr.split("@", 1)[1].lower()
    return ""


@dataclass
class TriageScores:
    promotional: float = 0.0
    urgent: float = 0.0
    needs_reply: float = 0.0
    informational: float = 0.0

    def to_dict(self) -> dict:
        return {
            "promotional": self.promotional,
            "urgent": self.urgent,
            "needs_reply": self.needs_reply,
            "informational": self.informational,
        }


@dataclass
class TriageResult:
    disposition: TriageDisposition
    decided_by_rule: str
    scores: TriageScores | None = None
    labels: list[str] = field(default_factory=list)
    classifier_version: str | None = None
    shadow_decision: dict | None = None


def _check_deny(
    sender_email: str,
    sender_domain: str,
    cfg: EmailTriageConfig,
) -> str | None:
    """Return rule name if sender matches a deny list, else None."""
    deny_senders = {s.lower() for s in (cfg.deny_senders or [])}
    if sender_email in deny_senders:
        return "deny_sender"
    deny_domains = {d.lower() for d in (cfg.deny_domains or [])}
    if sender_domain and sender_domain in deny_domains:
        return "deny_domain"
    return None


def _check_allow(
    sender_email: str,
    sender_domain: str,
    cfg: EmailTriageConfig,
) -> str | None:
    """Return rule name if sender matches an allow list, else None."""
    allow_senders = {s.lower() for s in (cfg.allow_senders or [])}
    if sender_email in allow_senders:
        return "allow_sender"
    allow_domains = {d.lower() for d in (cfg.allow_domains or [])}
    if sender_domain and sender_domain in allow_domains:
        return "allow_domain"
    return None


def _detect_bulk_header(msg: Message) -> str | None:
    """Return a rule name if the message has bulk/list/automated headers, else None."""
    if msg.get("List-Unsubscribe"):
        return "bulk_header:list_unsubscribe"
    precedence = (msg.get("Precedence") or "").strip().lower()
    if precedence in ("bulk", "list"):
        return f"bulk_header:precedence_{precedence}"
    auto_submitted = (msg.get("Auto-Submitted") or "").strip().lower()
    if auto_submitted and auto_submitted != "no":
        return "bulk_header:auto_submitted"
    # Trust MTA's DKIM verdict if stamped in Authentication-Results
    auth_results = (msg.get("Authentication-Results") or "").lower()
    if "dkim=fail" in auth_results:
        return "bulk_header:dkim_fail"
    return None


_CLASSIFY_PROMPT = """\
Classify this email. Return a JSON object with four float scores (0.0–1.0).

promotional: marketing, sales, newsletters, cold outreach, advertisements
urgent: time-sensitive, requires immediate attention
needs_reply: expects a response from the recipient
informational: status updates, notifications, FYIs

Scores are independent. Return ONLY the JSON object.
Example: {"promotional": 0.9, "urgent": 0.0, "needs_reply": 0.0, "informational": 0.1}
"""


def _clean_classifier_json(raw: str) -> str:
    """Normalize common LLM wrappers around an expected JSON object."""
    cleaned = raw.strip()
    if "```" in cleaned:
        cleaned = re.sub(r"^```(?:json)?\s*\n?", "", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"\n?```\s*$", "", cleaned, flags=re.MULTILINE)
        cleaned = cleaned.strip()
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _get_body_text(msg: Message, max_chars: int = 2000) -> str:
    """Extract a short text snippet from the message body for classification."""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in part.get(
                "Content-Disposition", ""
            ):
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(errors="replace")[:max_chars]
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode(errors="replace")[:max_chars]
    return ""


def _triage_input(msg):
    return "\n".join(
        [
            decode_mail_header(msg.get("From") or ""),
            decode_mail_header(msg.get("Subject") or ""),
            _get_body_text(msg),
        ]
    )


@routed("email_triage", evidence=_triage_input)
async def _classify(msg: Message) -> TriageScores:
    """Call the LLM to score the message. Returns neutral scores on failure."""
    subject = decode_mail_header(msg.get("Subject") or "")
    from_header = decode_mail_header(msg.get("From") or "")
    body = _get_body_text(msg)

    if not (subject.strip() or from_header.strip() or body.strip()):
        log.debug("triage classifier skipped: no meaningful content in message")
        return TriageScores()

    content = f"From: {from_header}\nSubject: {subject}\n\n{body}"

    from openai import AsyncOpenAI  # noqa: PLC0415

    provider = current_provider()
    client = AsyncOpenAI(
        base_url=provider.base_url,
        api_key=provider.api_key,
        timeout=30.0,
        max_retries=0,
        http_client=own_http_client(httpx.AsyncClient(trust_env=False, follow_redirects=False)),
    )
    try:
        resp = await client.chat.completions.create(
            model=provider.model,
            messages=[
                {"role": "system", "content": _CLASSIFY_PROMPT},
                {"role": "user", "content": content},
            ],
            **generation_parameters(provider, 0.0, 64),
        )
        raw = resp.choices[0].message.content or ""
        cleaned = _clean_classifier_json(raw)
        if not cleaned:
            log.warning(
                "triage classifier returned empty content; defaulting to neutral scores"
                " (subject=%r, from=%r, raw=%r)",
                subject[:80],
                from_header[:80],
                raw[:200],
            )
            return TriageScores()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            log.warning(
                "triage classifier returned invalid JSON; defaulting to neutral scores: %r",
                cleaned[:200],
            )
            return TriageScores()
        return TriageScores(
            promotional=float(data.get("promotional", 0.0)),
            urgent=float(data.get("urgent", 0.0)),
            needs_reply=float(data.get("needs_reply", 0.0)),
            informational=float(data.get("informational", 0.0)),
        )
    except Exception:
        log.warning("triage classifier failed; defaulting to neutral scores", exc_info=True)
        return TriageScores()


_SHADOW_BODY_CHARS = 2000
_TRUNCATION_MARKER = "\n[TRUNCATED: incomplete email evidence]"


def _shadow_body_excerpt(msg: Message) -> tuple[str, bool]:
    """Keep coverage separate from the legacy classifier's prefix extraction.

    Join inline plain-text parts, excluding attachment subtrees. HTML-only or
    undecodable bodies are incomplete evidence; they must not become valid votes.
    """
    parts: list[str] = []
    incomplete = False
    remaining = _SHADOW_BODY_CHARS + 1

    def visit(part: Message) -> None:
        nonlocal incomplete, remaining
        if "attachment" in (part.get("Content-Disposition") or "").lower():
            return
        if part.is_multipart():
            for child in part.get_payload():
                visit(child)
            return
        if part.get_content_type() != "text/plain":
            return
        payload = part.get_payload(decode=True)
        if payload is None:
            incomplete = True
            return
        try:
            content = payload.decode(part.get_content_charset() or "utf-8")
        except (LookupError, UnicodeDecodeError):
            content = payload.decode(errors="replace")
            incomplete = True
        if parts:
            remaining -= 1
        if len(content) > max(remaining, 0):
            incomplete = True
        parts.append(content[: max(remaining, 0)])
        remaining -= len(content)

    visit(msg)
    body = "\n".join(parts)
    incomplete = incomplete or not parts or len(body) > _SHADOW_BODY_CHARS
    if incomplete:
        body = body[: _SHADOW_BODY_CHARS - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER
    return body, incomplete


async def _evaluate_shadow(msg: Message) -> dict | None:
    from lucid.config import settings

    if not settings.decision_shadow_enabled:
        return None
    # This entire boundary is best-effort: extraction/import/runtime errors must
    # never alter the authoritative classifier result. Cancellation is not caught.
    try:
        from lucid.decisions.service import evaluate_shadow

        body, incomplete = _shadow_body_excerpt(msg)
        subject = decode_mail_header(msg.get("Subject") or "")
        sender = decode_mail_header(msg.get("From") or "")
        incomplete = incomplete or len(subject) > 512 or len(sender) > 320
        async with asyncio.timeout(settings.decision_shadow_timeout_seconds):
            return await evaluate_shadow(
                subject=subject[:512],
                sender=sender[:320],
                body=body,
                deciders=settings.decision_shadow_deciders,
                timeout_seconds=settings.decision_shadow_timeout_seconds,
                language=settings.decision_shadow_language,
                body_truncated=incomplete,
            )
    except Exception:
        # Deliberately omit exception text, tracebacks and source/config values.
        log.warning("email shadow evaluation failed; baseline decision retained")
        return {
            "version": 1,
            "status": "unknown",
            "code": "shadow_integration_error",
            "coverage": {"complete": False},
            "degraded": True,
            "participating_ids": [],
        }


def _derive_labels(scores: TriageScores) -> list[str]:
    """Derive human-readable labels from classifier scores."""
    labels: list[str] = []
    if scores.promotional >= 0.3:
        labels.append("promotional")
    if scores.urgent >= 0.5:
        labels.append("urgent")
    if scores.needs_reply >= 0.5:
        labels.append("needs_reply")
    if scores.informational >= 0.5:
        labels.append("informational")
    return labels


def _apply_policy(
    scores: TriageScores,
    threshold: float,
) -> tuple[TriageDisposition, str]:
    """Map classifier scores to a disposition."""
    if scores.promotional >= threshold:
        return TriageDisposition.quarantined, f"classifier:promotional>={threshold:.2f}"
    return TriageDisposition.indexed, "classifier:admitted"


async def triage_email_message(
    msg: Message,
    cfg: EmailTriageConfig | None,
) -> TriageResult:
    """Run the full triage pipeline on an email message.

    Returns a TriageResult with disposition, the rule that fired, classifier
    scores (if the LLM ran), and derived labels.
    """
    from_header = (msg.get("From") or "").strip()
    sender_email = _extract_email_address(from_header)
    sender_domain = _sender_domain(sender_email)

    # Step 1: deny lists — hard reject, no LLM
    if cfg:
        deny_rule = _check_deny(sender_email, sender_domain, cfg)
        if deny_rule:
            return TriageResult(
                disposition=TriageDisposition.rejected,
                decided_by_rule=deny_rule,
            )

    # Step 2: allow lists — fast admit, no LLM
    if cfg:
        allow_rule = _check_allow(sender_email, sender_domain, cfg)
        if allow_rule:
            return TriageResult(
                disposition=TriageDisposition.indexed,
                decided_by_rule=allow_rule,
            )

    # Step 3: bulk headers — quarantine, no LLM
    if cfg is None or cfg.drop_bulk:
        bulk_rule = _detect_bulk_header(msg)
        if bulk_rule:
            return TriageResult(
                disposition=TriageDisposition.quarantined,
                decided_by_rule=bulk_rule,
                labels=["promotional"],
            )

    # Step 4: LLM classifier
    if cfg is None or cfg.run_classifier:
        scores = await _classify(msg)
        threshold = cfg.promotional_threshold if cfg else 0.6
        disposition, rule = _apply_policy(scores, threshold)
        labels = _derive_labels(scores)
        return TriageResult(
            disposition=disposition,
            decided_by_rule=rule,
            scores=scores,
            labels=labels,
            classifier_version=CLASSIFIER_VERSION,
            shadow_decision=await _evaluate_shadow(msg),
        )

    # No classifier configured — admit by default
    return TriageResult(
        disposition=TriageDisposition.indexed,
        decided_by_rule="no_classifier",
    )
