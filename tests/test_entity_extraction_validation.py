"""Synthetic entity regressions: no private email content or provider calls."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from hermione.llm import _parse_entity_json, extract_entities


def _entity(name, entity_type="organization", description=None):
    return {"name": name, "type": entity_type, "description": description}


def _response(entities):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"entities": entities})),
                finish_reason="stop",
            )
        ]
    )


async def test_delivery_tracking_query_and_phone_are_not_named_entities():
    # The defect is a URL-query-only token, not a corrupted Unicode escape.
    tracking_url = "https://tracking.example.invalid/open?token=q731." + "abcdef0123" * 44
    text = (
        "Northstar Dispatch completed the delivery.\n"
        f"[View report]({tracking_url})\n"
        "Reference telephone: 202-555-0147."
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=_response(
                        [
                            _entity("q731"),
                            _entity("202-555-0147", "location", "Phone number"),
                            _entity("Northstar Dispatch"),
                        ]
                    )
                )
            )
        )
    )
    with patch("hermione.llm._get_client", return_value=client):
        result = await extract_entities(text, title="Delivery completed")

    assert result == [_entity("Northstar Dispatch")]
    messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert "q731" not in messages[1]["content"]
    assert "abcdef0123" not in messages[1]["content"]
    assert "View report" in messages[1]["content"]
    assert "phone" in messages[0]["content"].lower()


@pytest.mark.parametrize(
    ("text", "candidate"),
    [
        ("https://track.example.invalid/path/Acme?token=1", "Acme"),
        ("www.example.invalid?q=Acme", "Acme"),
        ("[Read report](/redirect?token=Acme)", "Acme"),
        ("[Read report][ref]\n[ref]: https://example.invalid?q=Acme", "Acme"),
        ('<a href="https://example.invalid?q=Acme">Read report</a>', "Acme"),
        ("https://example.invalid?q=%41cme", "Acme"),
        ("https://example.invalid?q=Q731extra", "Q731"),
        (r"Report separator: \u0001.", "u0001"),
        (r"Report separator: \x01.", "x01"),
        ("Report separator: &#x001;.", "x001"),
        ("Report separator: %01.", "%01"),
        ("Acme\x01Labs", "AcmeLabs"),
    ],
)
def test_parser_requires_name_evidence_outside_transport_artifacts(text, candidate):
    assert (
        _parse_entity_json(json.dumps({"entities": [_entity(candidate)]}), source_text=text) == []
    )


@pytest.mark.parametrize(
    ("text", "name", "entity_type"),
    [
        ("GPT-4 is the product under review.", "GPT-4", "product"),
        ("3M manufactures the material.", "3M", "organization"),
        ("U2 announced a tour.", "U2", "organization"),
        ("Project Q731 is the migration we are planning.", "Q731", "project"),
        (
            "Project Q731 is underway. https://example.invalid?q=Q731.abc123",
            "Q731",
            "project",
        ),
        (
            "[Acme Labs](https://example.invalid?q=1) completed the work.",
            "Acme Labs",
            "organization",
        ),
        ("François is the lead.", "François", "person"),
        ("Fran&#231;ois is the lead.", "François", "person"),
        ("ＯｐｅｎＡＩ builds products.", "OpenAI", "organization"),
        ("ACME\nLabs completed the work.", "Acme Labs", "organization"),
    ],
)
def test_parser_preserves_explicit_named_subjects(text, name, entity_type):
    candidate = _entity(name, entity_type)
    assert _parse_entity_json(json.dumps({"entities": [candidate]}), source_text=text) == [
        candidate
    ]


@pytest.mark.parametrize(
    "candidate",
    [
        _entity(None),
        _entity(123),
        _entity(["Acme"]),
        _entity({"name": "Acme"}),
        _entity("Acme", ["organization"]),
        _entity("Acme", description={"description": "Company"}),
        _entity("Acme\x01"),
        _entity(r"\u0001"),
        _entity("+1 (202) 555-0147", "location"),
        _entity("2025550147", "person"),
        _entity("https://example.invalid", "organization"),
    ],
)
def test_parser_rejects_malformed_or_non_name_values_without_coercion(candidate):
    assert _parse_entity_json(json.dumps({"entities": [candidate]})) == []


@pytest.mark.parametrize("text", ["", "The delivery was completed.", "AcmeExtra did it."])
def test_parser_does_not_invent_missing_evidence(text):
    assert _parse_entity_json(json.dumps({"entities": [_entity("Acme")]}), source_text=text) == []


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not JSON",
        '{"entities": [invalid]}',
        '{"entities": {"name": "Acme"}}',
        '{"entities": [null, 1, "Acme", {}, {"type": "organization"}]}',
    ],
)
def test_malformed_outputs_cannot_supply_entities(raw):
    assert _parse_entity_json(raw, source_text="Acme completed the work.") == []


async def test_title_is_valid_evidence_and_unseen_tail_is_not():
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(return_value=_response([_entity("3M"), _entity("TailCo")]))
            )
        )
    )
    with patch("hermione.llm._get_client", return_value=client):
        assert await extract_entities("Delivery. " * 1000 + "TailCo", title="3M delivery") == [
            _entity("3M")
        ]


async def test_tracking_url_does_not_consume_prose_budget():
    text = "https://example.invalid?opaque=" + "a" * 9000 + "\n3M completed the work."
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=AsyncMock(return_value=_response([_entity("3M")])))
        )
    )
    with patch("hermione.llm._get_client", return_value=client):
        assert await extract_entities(text) == [_entity("3M")]
    messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert "3M completed the work." in messages[1]["content"]
