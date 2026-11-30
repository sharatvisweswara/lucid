"""Synthetic source-grounding regressions for the verified entity stage."""

import pytest

from lucid.understanding.entities import ground_candidate, reject_reason
from lucid.understanding.views import model_view


def named(name, kind="organization"):
    return {"name": name, "kind": kind, "role": None, "evidence": name}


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
    assert reject_reason(named(candidate), model_view(text)) is not None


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
        ("ＯｐｅｎＡＩ builds products.", "ＯｐｅｎＡＩ", "organization"),
        ("Acme Labs completed the work.", "Acme Labs", "organization"),
    ],
)
def test_parser_preserves_explicit_named_subjects(text, name, entity_type):
    view = model_view(text)
    grounded, _ = ground_candidate(named(name, entity_type), view)
    assert reject_reason(grounded, view) is None
