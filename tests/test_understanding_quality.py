"""Semantic role regressions from source review; synthetic values, no private email."""

import json
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from hermione.ingest.acquire import acquire_note
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.streams.imap import retained_email_content
from hermione.understanding.class_rules import validate_rows
from hermione.understanding.evaluate import combine_assertions, evaluate
from hermione.understanding.evidence import build_envelope
from hermione.understanding.registry import definitions
from hermione.understanding.validation import anchors, annotate


def source(body, structured=None, source_type="note"):
    acquired = acquire_note(body, "Original source")
    acquired.structured = structured or {}
    return build_envelope(
        acquired, NormalizedDocument("wrong generated summary", None), source=source_type
    )


def order(**values):
    spec = definitions()["commerce.order"]
    return {
        **dict.fromkeys(spec.fields),
        "merchant": "Shop",
        "order_id": "A-42",
        "items": [],
        "evidence": None,
        **values,
    }


def validated(body, value, structured=None):
    return combine_assertions(
        [], [value], definitions()["commerce.order"], source(body, structured)
    )[0]


def test_structured_substrings_have_exact_unicode_offsets_and_escaped_pointers():
    env = source(
        "No order in body",
        {"from/name": '"東京 Shop" <orders@example.test>', "subject": "Order A-42 confirmed"},
    )
    for value, field in [("東京 Shop", "from/name"), ("A-42", "subject")]:
        anchor = anchors(value, env)[0]
        assert anchor["pointer"] == "/structured/" + field.replace("/", "~1")
        assert env.structured[field][anchor["start"] : anchor["end"]] == value
    assert not anchors("42", source("Reference 1420", {"code": "A1420"}))
    assert not anchors("", env)


def test_url_only_identifier_cannot_supply_an_exact_match_key():
    env = source("Shop has an update: https://example.test/orders/A-42")
    row = combine_assertions([], [order()], definitions()["commerce.order"], env)[0]
    assert not row["support"]["order_id"]
    assert not row["identity_supported"]


def test_decoded_header_support_records_representation_and_never_uses_display_summary():
    acquired, normalized = retained_email_content(
        b"No order body",
        "text/plain",
        {
            "from": "=?utf-8?q?Caf=C3=A9_Shop?= <orders@example.test>",
            "subject": "Order A-42 confirmed",
            "date": "Tue, 24 Nov 2026 10:00:00 +0000",
        },
    )
    env = build_envelope(acquired, normalized, source="email")
    anchor = anchors("Café Shop", env)[0]
    assert anchor["transformation"] == "rfc2047_decoded"
    assert env.structured["from"][anchor["start"] : anchor["end"]] == "Café Shop"
    assert env.title == "Order A-42 confirmed"
    assert acquired.raw_bytes == b"No order body"


@pytest.mark.parametrize("source_type", ["email", "file", "note"])
def test_message_time_is_not_order_placement_time_across_input_modes(source_type):
    env = source("Shop: Order # A-42. Delivered today.", {"date": "Nov 24, 2026"}, source_type)
    row = combine_assertions(
        [], [order(order_date="Nov 24, 2026")], definitions()["commerce.order"], env
    )[0]
    assert row["values"]["order_date"] is None
    assert row["excluded_fields"]["order_date"]["value"] == "Nov 24, 2026"
    assert row["validation"]["order_date"]["status"] == "needs_correction"
    assert env.structured["date"] == "Nov 24, 2026"


def test_explicit_placement_date_survives_forwarded_header_and_pickup_time():
    row = validated(
        "Forwarded date: Nov 24, 2026\nShop Order # A-42\n"
        "Order Placed On: Nov 22, 2026\nReady for pickup Nov 25, 2026",
        order(order_date="Nov 22, 2026"),
    )
    assert row["values"]["order_date"] == "Nov 22, 2026"
    bad = validated(
        "Shop Order # A-42\nReady for pickup Nov 25, 2026", order(order_date="Nov 25, 2026")
    )
    assert bad["values"]["order_date"] is None


def test_estimate_and_hold_are_distinct_from_final_total_and_preserve_lexical_currency():
    text = "Shop Order # A-42\nEstimated Grand Total: $17.60\nTemporary hold:$20.25"
    row = validated(
        text,
        order(total="17.60", estimated_total="17.60", authorization_hold="20.25", currency="$"),
    )
    assert row["values"]["total"] is None
    assert row["values"]["estimated_total"] == "17.60"
    assert row["values"]["authorization_hold"] == "20.25"
    assert row["values"]["currency"] == "$"  # No invented ISO currency.
    assert row["excluded_fields"]["total"]["value"] == "17.60"


def test_amount_found_in_another_order_is_not_bound_to_this_order():
    text = "Shop Order # A-42\nTotal: $12.00\nOrder # B-77\nTotal: $24.00"
    row = validated(text, order(total="24.00"))
    assert row["values"]["total"] is None
    assert row["excluded_fields"]["total"]["code"] == "amount_belongs_to_other_object"
    assert validated(text, order(total="12.00"))["values"]["total"] == "12.00"


def test_native_source_identity_is_not_an_order_reference():
    row = validated("Shop update", order(), {"external_id": "A-42"})
    assert row["values"]["order_id"] is None
    assert not row["identity_supported"]


def test_progress_bar_does_not_claim_a_future_status_has_happened():
    body = "Shop: your package was shipped!\nOrdered\nShipped\nOut for delivery\nDelivered"
    assert validated(body, order(status="Delivered"))["values"]["status"] is None
    assert validated(body, order(status="Shipped"))["values"]["status"] == "Shipped"


def test_unspecified_children_are_retained_as_exclusions_with_correct_remaining_anchors():
    def child(name):
        return {
            "name": name,
            "sku": None,
            "quantity": None,
            "unit_price": None,
            "line_total": None,
        }

    row = validated(
        "Shop Order # A-42: 6 others, Blue Mug", order(items=[child("others"), child("Blue Mug")])
    )
    assert [x["name"] for x in row["values"]["items"]] == ["Blue Mug"]
    assert row["excluded_children"][0]["values"]["name"] == "others"
    anchor = row["support"]["items/0/name"][0]
    assert "Shop Order # A-42: 6 others, Blue Mug"[anchor["start"] : anchor["end"]] == "Blue Mug"


def test_provider_typed_date_remains_a_provider_assertion_not_a_message_header_guess():
    env = source("Shop order", {"merchant": "Shop", "order_id": "A-42", "order_date": "Nov 22"})
    rows = combine_assertions(
        [order(order_date="Nov 22")], [], definitions()["commerce.order"], env
    )
    assert rows[0]["values"]["order_date"] == "Nov 22"
    assert rows[0]["origin"] == "provider"


async def test_hold_is_not_extra_order_and_rejection_does_not_make_real_order_disappear():
    values = [order(total="12.00"), order(order_id=None, evidence="Temporary hold:$15.00")]

    class Runtime:
        async def check_classifier(self):
            return {}

        async def classify(self, state, specs):
            return {
                "answers": {
                    s.id: {"noul": 0.9 if s.id == "commerce.order" else 0.1} for s in specs
                }
            }

        async def extract(self, state, spec):
            return {"message": {"content": json.dumps({spec.id: values})}}

    result = await evaluate(
        source("Shop Order # A-42\nTotal:$12.00\nTemporary hold:$15.00"), Runtime()
    )
    extracted = result["extraction"]["commerce.order"]
    assert len(extracted["objects"]) == 1
    assert extracted["rejected_objects"][0]["rejection_code"] == "hold_is_not_order"
    assert not extracted["empty"]


def test_two_registered_class_validators_use_the_same_dispatch_contract():
    spec = definitions()["travel.reservation"]
    value = {
        **dict.fromkeys(spec.fields),
        "provider": "Clinic",
        "evidence": "Haircut appointment",
        "segments": [{**dict.fromkeys(spec.child_fields), "kind": "Haircut"}],
    }
    env = source("Clinic Haircut appointment")
    row = validate_rows(annotate([value], spec, env), spec, env)[0]
    assert row["rejection_code"] == "non_travel_appointment"
    # An unrelated registered extension is not given order/travel rules by the engine.
    unrelated = replace(spec, validator=None)
    assert (
        "rejection_code" not in validate_rows(annotate([value], unrelated, env), unrelated, env)[0]
    )


async def test_summary_prompt_preserves_direction_conditional_states_and_distinct_totals(
    monkeypatch,
):
    from types import SimpleNamespace

    import hermione.llm as llm

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock())))
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content='{"summary":"Two orders are confirmed."}'),
                finish_reason="stop",
            )
        ]
    )
    monkeypatch.setattr(llm, "_get_client", lambda: client)
    await llm.summarize(
        "Two orders. Your payment to Recipient is pending. If they register, funds arrive.",
        force=True,
        profiles=[definitions()[key].summary_focus for key in ["finance", "commerce.order"]],
    )
    prompt = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert "not money received" in prompt
    assert "first total" not in prompt or "never" in prompt
    assert "temporary holds" in prompt and "final charges" in prompt


@pytest.mark.parametrize(
    "statement",
    ["You received a $10.00 payment from the bank.", "You have received money from the bank."],
)
async def test_direction_error_is_rejected_by_assembled_summary_service(monkeypatch, statement):
    import hermione.llm as llm
    from hermione.understanding.service import summarize_evidence

    env = source("We confirm your transfer payment to Alex. If Alex registers, it will arrive.")
    monkeypatch.setattr(
        llm, "summarize", AsyncMock(return_value=llm.SummaryResult(statement, None))
    )
    report = {"selected_classes": ["finance"], "extraction": {}}
    result = await summarize_evidence(env, report)
    assert result.summary == "We confirm your transfer payment to Alex."
    assert report["summary"]["validation"]["codes"] == ["payment_direction_reversed"]
    assert report["summary"]["validation"]["rejected_output"]["summary"] == statement


@pytest.mark.parametrize(
    "statement",
    [
        "You received a confirmation of your payment to Alex.",
        "Your recipient received the payment.",
    ],
)
def test_received_message_or_recipient_does_not_mean_reader_received_money(statement):
    from hermione.llm import SummaryResult
    from hermione.understanding.class_rules import check_summary

    assert not check_summary(
        source("Your bank payment to Alex."),
        {"selected_classes": ["finance"]},
        SummaryResult(statement, None),
        definitions(),
    )


@pytest.mark.parametrize(
    "money",
    [
        {"value": "22.99", "currency": "USD"},
        {"minor_units": 2299, "minor_unit_exponent": 2, "currency": "USD"},
    ],
)
@pytest.mark.parametrize(
    "statement,rejected",
    [
        ("The merchant received $2299.", True),
        ("Paid USD 2,299.", True),
        ("Paid 2299 USD.", True),
        ("Paid $22.99.", False),
        ("Paid USD 22.99.", False),
        ("Paid 22.99 USD.", False),
    ],
)
def test_structured_money_validator_rejects_changed_scale_for_any_source(
    money, statement, rejected
):
    from hermione.llm import SummaryResult
    from hermione.understanding.class_rules import check_summary

    env = source("Payment", {"money": {"reported": money}})
    result = check_summary(
        env, {"selected_classes": ["finance"]}, SummaryResult(statement, None), definitions()
    )
    assert bool(result) == rejected
    if rejected:
        assert result[0][0] == "monetary_value_changed"
        assert "USD 22.99" in result[0][1]
    # Rules stay registered to the class; the shared engine does not infer domains.
    assert not check_summary(
        env, {"selected_classes": []}, SummaryResult(statement, None), definitions()
    )


async def test_decimal_validation_replaces_bad_generated_summary_and_preserves_evidence(
    monkeypatch,
):
    from hermione.llm import SummaryResult
    from hermione.understanding.service import summarize_evidence

    env = source("Payment", {"money": {"reported": {"value": "22.99", "currency": "USD"}}})
    monkeypatch.setattr(
        "hermione.llm.summarize", AsyncMock(return_value=SummaryResult("Received $2299.", None))
    )
    report = {"selected_classes": ["finance"], "extraction": {}}
    result = await summarize_evidence(env, report)
    assert "USD 22.99" in result.summary
    assert report["summary"]["validation"]["codes"] == ["monetary_value_changed"]
    assert report["summary"]["validation"]["rejected_output"]["summary"] == "Received $2299."


@pytest.mark.parametrize("money", [None, "22.99 USD", [], [{"value": "22.99"}]])
def test_untyped_money_fields_do_not_activate_registered_decimal_validation(money):
    from hermione.llm import SummaryResult
    from hermione.understanding.class_rules import check_summary

    assert not check_summary(
        source("Other source", {"money": money}),
        {"selected_classes": ["finance"]},
        SummaryResult("A financial update.", None),
        definitions(),
    )


@pytest.mark.parametrize(
    "generated,original,flagged",
    [
        ("Two orders with a total of $12.00.", "Total: $12.00. Total: $24.00.", True),
        (
            "Orders A-42 and B-77 have a combined total of $12.00.",
            "Total:$12.00 Total:$24.00",
            True,
        ),
        ("Order A-42 has a total of $12.00.", "Total: $12.00. Total: $24.00.", False),
        ("The first order has a total of $12.00.", "Total:$12.00 Total:$24.00", False),
        ("Two orders have a combined total of $36.00.", "Combined total: $36.00", False),
        ("Two orders have a combined total of $36.00.", "Combined total: $360.00", True),
    ],
)
def test_summary_aggregate_must_be_scoped_or_explicitly_in_source(generated, original, flagged):
    from hermione.llm import SummaryResult
    from hermione.understanding.class_rules import check_summary

    report = {
        "selected_classes": ["commerce.order"],
        "extraction": {
            "commerce.order": {
                "objects": [{"values": order()}, {"values": order(order_id="B-77")}]
            }
        },
    }
    result = check_summary(source(original), report, SummaryResult(generated, None), definitions())
    assert bool(result) is flagged


def test_navigation_label_does_not_become_entity_but_linked_subject_still_can():
    from hermione.understanding.entities import reject_reason
    from hermione.understanding.views import model_view

    view = model_view(
        "[Orders](https://example.test/a) [Summer Deals](https://example.test/b)"
        "\n\nYour parcel shipped."
    )
    assert (
        reject_reason(
            {"name": "Summer Deals", "kind": "event", "role": None, "evidence": "Summer Deals"},
            view,
        )
        == "boilerplate"
    )
    source_view = model_view(
        "Compare [Acme](https://example.test/a) and [Beta](https://example.test/b)."
    )
    assert (
        reject_reason(
            {"name": "Acme", "kind": "organization", "role": None, "evidence": "Acme"}, source_view
        )
        is None
    )


def test_conditional_registration_is_not_rewritten_as_a_known_pending_state():
    from hermione.llm import SummaryResult
    from hermione.understanding.class_rules import check_summary

    env = source(
        "Your bank payment to Alex is confirmed. If Alex is registered, it arrives tomorrow. "
        "If Alex is not registered, they must register first."
    )
    report = {"selected_classes": ["finance"]}
    assert (
        check_summary(
            env, report, SummaryResult("The payment is pending registration.", None), definitions()
        )[0][0]
        == "conditional_state_asserted"
    )
    assert not check_summary(
        env,
        report,
        SummaryResult("If Alex is registered, the payment arrives tomorrow.", None),
        definitions(),
    )


def test_partial_identifier_and_structured_url_are_not_support():
    assert not anchors("A-42", source("Order A-42-999", {"url": "https://example.test/A-42"}))


@pytest.mark.parametrize(
    "kind,role,accepted",
    [
        ("location", "provider", False),
        ("organization", "provider", True),
        ("product", "named_subject", True),
    ],
)
async def test_conflicting_entity_type_and_role_are_withheld_not_retyped(kind, role, accepted):
    from hermione.understanding.entities import extract_mentions

    class Runtime:
        async def entity_candidates(self, state):
            return {
                "done": True,
                "done_reason": "stop",
                "message": {
                    "content": json.dumps(
                        {
                            "candidates": [
                                {
                                    "name": "Town Academy",
                                    "kind": kind,
                                    "role": role,
                                    "evidence": "Town Academy",
                                }
                            ]
                        }
                    )
                },
            }

        async def verify_entity_candidates(self, state, candidates):
            return {
                "done": True,
                "done_reason": "stop",
                "message": {
                    "content": json.dumps({"verdicts": [{"id": "0", "kind": kind, "role": role}]})
                },
            }

    report = await extract_mentions("Town Academy", Runtime())
    assert bool(report["mentions"]) is accepted
    if not accepted:
        assert report["rejected"][0]["reason"] == "ambiguous_meaning"
    else:
        assert report["mentions"][0]["type"] == kind


def test_same_price_orders_highlight_the_amount_in_the_correct_order_section():
    text = "Shop Order # A-42\nTotal:$12.00\nOrder # B-77\nTotal:$12.00"
    row = validated(text, order(order_id="B-77", total="$12.00"))
    assert row["values"]["total"] == "$12.00"
    assert row["support"]["total"][0]["start"] > text.index("B-77")
