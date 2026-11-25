"""Reviewed semantic validators, registered by class rather than pipeline branches."""

import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation


def _context(anchor, envelope):
    if not anchor.get("part_id"):
        return ""
    part = next(p for p in envelope.parts if p.id == anchor["part_id"])
    return re.sub(r"[*_`>]", "", part.text[max(0, anchor["start"] - 120) : anchor["start"]])


def _exclude(row, field, code):
    value = row["values"].get(field)
    if value is not None:
        row["excluded_fields"][field] = {
            "value": value,
            "code": code,
            "support": row["support"].get(field, []),
        }
        row["values"][field] = None
        row["validation"][field] = {"status": "needs_correction", "code": code}


def _date_role(row, field, envelope, cue):
    if not row["values"].get(field) or field in row.get("provider_fields", []):
        return
    support = row["support"].get(field, [])
    if not any(
        a["pointer"] == f"/structured/{field}" or re.search(cue, _context(a, envelope), re.I)
        for a in support
    ):
        _exclude(row, field, "event_date_not_stated")


_REFERENCE = re.compile(r"\border\s*(?:#|(?:number|id)\s*[:#]?)\s*([A-Z0-9][A-Z0-9-]{1,63})", re.I)


def _belongs_to_order(anchor, row, envelope):
    if not anchor.get("part_id") or not row["values"].get("order_id"):
        return True  # Absence of this check is not verified object binding.
    part = next(p for p in envelope.parts if p.id == anchor["part_id"])
    before = part.text[max(0, anchor["start"] - 4000) : anchor["start"]]
    refs = list(_REFERENCE.finditer(before))
    return not refs or refs[-1][1] == row["values"]["order_id"]


def orders(row, envelope):
    value = row["values"]
    quote = value.get("evidence") or ""
    if (
        not value.get("order_id")
        and not value.get("items")
        and re.search(r"\b(?:temporary|authori[sz]ation)\s+hold\b", quote, re.I)
    ):
        row["rejection_code"] = "hold_is_not_order"
        return
    _date_role(
        row,
        "order_date",
        envelope,
        r"\b(?:order\s+(?:placed(?:\s+on)?|date)|ordered(?:\s+on)?|date\s+ordered|"
        r"purchase(?:d(?:\s+on)?|\s+date))\s*[:\-]?\s*$",
    )
    if value.get("order_id") and "order_id" not in row.get("provider_fields", []):
        support = row["support"].get("order_id", [])
        if support and all(a["pointer"] == "/structured/external_id" for a in support):
            _exclude(row, "order_id", "source_identity_not_object_identity")
    # Progress navigation can contain every status at once. Require an assertion,
    # not just occurrence of the copied status word.
    text = envelope.title + "\n" + "\n".join(p.text for p in envelope.parts)
    status = (value.get("status") or "").casefold().strip(" .!")
    assertions = {
        "ordered": r"\b(?:thanks? for your order|order (?:confirmed|received|placed))\b",
        "shipped": r"\b(?:package|order) (?:was|has been|is) shipped\b|^shipped \d",
        "delivered": r"\b(?:package|order) (?:was|has been|is) delivered\b|^delivered \d",
        "out for delivery": r"\b(?:package|order) is out for delivery\b|^out for delivery",
        "cancelled": r"\b(?:order|items?) (?:was|were|is|have been) cancelled\b",
    }
    if (
        status in assertions
        and "status" not in row.get("provider_fields", [])
        and not re.search(assertions[status], text, re.I | re.M)
    ):
        _exclude(row, "status", "status_not_asserted")
    patterns = {
        "total": r"\b(?:grand\s+)?total\s*(?:was|is|:)?\s*[$€£¥]?\s*$",
        "estimated_total": r"\bestimated\s+(?:grand\s+)?total\s*:?\s*[$€£¥]?\s*$",
        "authorization_hold": r"\b(?:temporary|authori[sz]ation)\s+hold\s*:?\s*[$€£¥]?\s*$",
    }
    for field, cue in patterns.items():
        if not value.get(field) or field in row.get("provider_fields", []):
            continue
        anchors = row["support"].get(field, [])
        matching = [
            a
            for a in anchors
            if a["pointer"] == f"/structured/{field}"
            or re.search(cue, _context(a, envelope), re.I)
        ]
        if field == "total":
            matching = [
                a
                for a in matching
                if not re.search(
                    r"\bestimated\s+(?:grand\s+)?total\s*:?\s*[$€£¥]?\s*$",
                    _context(a, envelope),
                    re.I,
                )
            ]
        if not matching:
            _exclude(row, field, "amount_role_not_stated")
        else:
            owned = [a for a in matching if _belongs_to_order(a, row, envelope)]
            if not owned:
                _exclude(row, field, "amount_belongs_to_other_object")
            else:
                row["support"][field] = owned
    kept = []
    old_support = row["support"].copy()
    old_validation = row["validation"].copy()
    for index, child in enumerate(value["items"]):
        if re.fullmatch(
            r"(?:\d+\s+)?(?:others?|more|additional items)", child.get("name") or "", re.I
        ):
            row.setdefault("excluded_children", []).append(
                {"values": child, "code": "unspecified_items"}
            )
            continue
        new = len(kept)
        for name in child:
            old, new_key = f"items/{index}/{name}", f"items/{new}/{name}"
            if old in old_support:
                row["support"][new_key] = old_support[old]
                row["validation"][new_key] = old_validation[old]
        kept.append(child)
    value["items"] = kept
    for mapping in [row["support"], row["validation"]]:
        for key in list(mapping):
            if key.startswith("items/") and int(key.split("/")[1]) >= len(kept):
                del mapping[key]


def reservations(row, envelope):
    value = row["values"]
    if (
        not row.get("provider_fields")
        and value["segments"]
        and all(
            re.fullmatch(
                r"(?:haircut|salon|counseling|medical|therapy|school)"
                r"(?:[ -](?:appointment|session|meeting))?",
                x.get("kind") or "",
                re.I,
            )
            for x in value["segments"]
        )
    ):
        row["rejection_code"] = "non_travel_appointment"
        return
    for field, cue in [
        (
            "start_date",
            r"\b(?:check[ -]?in|depart(?:s|ure)?(?:\s+date)?|start\s+date|arrival)\s*:?\s*$",
        ),
        ("end_date", r"\b(?:check[ -]?out|return(?:\s+date)?|end\s+date)\s*:?\s*$"),
    ]:
        _date_role(row, field, envelope, cue)


VALIDATORS = {"order-v1": orders, "reservation-v1": reservations}


def validate_rows(rows, spec, envelope):
    result = deepcopy(rows)
    for row in result:
        row["excluded_fields"] = {}
        row["validation"] = {
            field: {
                "status": (
                    "transformed"
                    if any(a.get("transformation", "identity") != "identity" for a in support)
                    else "supported"
                    if support
                    else "unsupported"
                )
            }
            for field, support in row["support"].items()
        }
        if spec.validator:
            VALIDATORS[spec.validator](row, envelope)
        row["missing_identity"] = [key for key in spec.identity if not row["values"][key]]
        row["identity_supported"] = (
            not row.get("rejection_code")
            and not row["missing_identity"]
            and all(
                row["validation"].get(key, {}).get("status") in {"supported", "transformed"}
                for key in spec.identity
            )
        )
        row["unsupported_fields"] = [
            key
            for key, val in row["validation"].items()
            if val["status"] not in {"supported", "transformed"}
        ]
    return result


def financial_direction(envelope, report, summary):
    monetary = monetary_values(envelope, summary)
    if monetary:
        return monetary
    text = envelope.title + "\n" + "\n".join(p.text for p in envelope.parts)
    outgoing = re.search(r"your(?:\s+[\w®™-]+){0,2}\s+payment\s+to\b", text, re.I)
    generated = (summary.summary or "") + "\n" + (summary.abstract or "")
    reversed_direction = re.search(
        r"\byou (?:have )?received (?!an? (?:confirmation|notification|message|email)\b)"
        r"[^!?\n]{0,90}\b(?:payment|money|funds)\b",
        generated,
        re.I,
    )
    incoming_source = re.search(
        r"\byou (?:have )?received [^!?\n]{0,90}\b(?:payment|money|funds)\b", text, re.I
    )
    conditional_registration = re.search(r"\bif\b[^.!?\n]{0,100}\bregist", text, re.I)
    asserted_registration = re.search(
        r"\b(?:pending|awaiting|waiting for) (?:the recipient's )?registration\b|"
        r"\brecipient (?:is not|isn't|has not|hasn't) registered\b",
        generated,
        re.I,
    )
    code = None
    if reversed_direction and not incoming_source:
        code = "payment_direction_reversed"
    elif (
        conditional_registration
        and asserted_registration
        and not re.search(r"\bif\b[^.!?\n]{0,100}\bregist", generated, re.I)
    ):
        code = "conditional_state_asserted"
    if outgoing and code:
        # Copy the source's complete payment-to sentence; never invent a status,
        # recipient registration state, amount, date or movement direction.
        for part in envelope.parts:
            for sentence in re.split(r"\n\s*\n|(?<=[.!?])\s+", part.text):
                if len(sentence.strip()) <= 600 and re.search(
                    r"your(?:\s+[\w®™-]+){0,2}\s+payment\s+to\b", sentence, re.I
                ):
                    return code, sentence.strip()
        return (
            code,
            "The source describes an outgoing payment; "
            "see the original for its status and conditions.",
        )
    return None


def monetary_values(envelope, summary):
    """Validate decimal monetary facts from any structured source, via its class rule."""
    money = envelope.structured.get("money")
    if not isinstance(money, dict):
        return None
    values = money.values()
    known = []
    for item in values:
        if not isinstance(item, dict):
            continue
        currency = item.get("currency")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
            continue
        exact = item.get("value")
        if not isinstance(exact, str):
            # Retained typed observations already declare their unit exponent.
            # Validate them exactly too; no source-specific branch or model math.
            exponent = item.get("minor_unit_exponent")
            minor = item.get("minor_units")
            if type(exponent) is not int or not 0 <= exponent <= 6 or type(minor) is not int:
                continue
            exact = f"{Decimal(minor).scaleb(-exponent):.{exponent}f}"
        try:
            value = Decimal(exact)
        except InvalidOperation:
            continue
        if value.is_finite():
            known.append((currency, abs(value), exact))
    if not known:
        return None
    codes = "|".join(sorted({re.escape(code) for code, _, _ in known}))
    number = r"-?\d[\d,]*(?:\.\d+)?"
    pattern = re.compile(
        rf"(?:(?P<code>\b(?:{codes}))|(?P<symbol>[$€£¥]))\s*(?P<number>{number})"
        rf"|(?P<suffix_number>{number})\s*(?P<suffix_code>\b(?:{codes}))\b"
    )
    generated = (summary.summary or "") + "\n" + (summary.abstract or "")
    symbols = {
        "$": {"USD", "CAD", "AUD", "NZD", "SGD", "HKD"},
        "€": {"EUR"},
        "£": {"GBP"},
        "¥": {"JPY", "CNY"},
    }
    for match in pattern.finditer(generated):
        value = abs(Decimal((match["number"] or match["suffix_number"]).replace(",", "")))
        currencies = (
            symbols.get(match["symbol"], set())
            if match["symbol"]
            else {match["code"] or match["suffix_code"]}
        )
        if not any(code in currencies and amount == value for code, amount, _ in known):
            code, _, exact = known[0]
            # Deterministic source fallback, not a second model's arithmetic.
            return "monetary_value_changed", f"{envelope.title}. Reported amount: {code} {exact}."
    return None


def order_totals(envelope, report, summary):
    rows = report.get("extraction", {}).get("commerce.order", {}).get("objects", [])
    if len(rows) < 2:
        return None
    generated = (summary.summary or "") + "\n" + (summary.abstract or "")
    original = "\n".join(part.text for part in envelope.parts)
    refs = [row["values"]["order_id"] for row in rows if row["values"].get("order_id")]
    for aggregate in re.finditer(
        r"\b(?:a|the|grand|combined) total(?:\s+of|\s*:)\s*"
        r"(?P<amount>[$€£¥]?\d[\d,]*(?:\.\d+)?)",
        generated,
        re.I,
    ):
        prefix = re.split(
            r"[;\n]|\.\s|,\s+(?=order\b)", generated[: aggregate.start()], flags=re.I
        )[-1]
        scoped = False
        if refs and len([ref for ref in refs if ref in prefix]) == 1:
            scoped = (
                re.search(
                    r"\border\s+#?(?:"
                    + "|".join(re.escape(ref) for ref in refs)
                    + r")[^.;\n]{0,50}$",
                    prefix,
                    re.I,
                )
                is not None
            )
        explicit_one = re.search(r"\b(?:one|first|second|third) order[^.;\n]{0,30}$", prefix, re.I)
        explicit_combined = re.search(
            r"\b(?:combined|overall) total(?:\s+of|\s*:)\s*"
            + re.escape(aggregate["amount"])
            + r"(?![\d.,])",
            original,
            re.I,
        )
        if not scoped and not explicit_one and not explicit_combined:
            return (
                "unscoped_multi_object_total",
                "The source lists separate orders; see each order's details below.",
            )
    return None


SUMMARY_VALIDATORS = {
    "financial-direction-v1": financial_direction,
    "order-totals-v1": order_totals,
}


def check_summary(envelope, report, summary, registry):
    corrections = []
    for name in report.get("selected_classes", []):
        validator = registry[name].summary_validator
        if validator:
            correction = SUMMARY_VALIDATORS[validator](envelope, report, summary)
            if correction:
                corrections.append(correction)
    return corrections
