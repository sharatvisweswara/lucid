"""Pure domain tests for selective email capture configuration and signals."""

import pytest
from pydantic import ValidationError

from hermione.config import Settings, settings
from hermione.ingest.streams.email_capture import (
    EmailCaptureConfig,
    EmailCaptureStrategy,
    canonicalize_mailbox,
    flag_signal_snapshot,
    parse_email_capture_config,
    validate_watched_mailboxes,
)


def test_missing_capture_config_defaults_to_starred_with_configured_backfill_limit():
    capture = parse_email_capture_config({}, default_initial_backfill_count=37)

    assert capture.strategy is EmailCaptureStrategy.starred
    assert capture.initial_backfill_count == 37


def test_capture_all_requires_an_explicit_strategy():
    capture = parse_email_capture_config({"email_capture": {"strategy": "all"}})

    assert capture.strategy is EmailCaptureStrategy.all


def test_present_capture_config_uses_the_configured_backfill_default():
    capture = parse_email_capture_config(
        {"email_capture": {"strategy": "starred"}},
        default_initial_backfill_count=37,
    )

    assert capture.initial_backfill_count == 37


def test_capture_config_validates_the_dynamic_application_default(monkeypatch):
    monkeypatch.setattr(settings, "stream_backfill_count", 501)

    with pytest.raises(ValidationError):
        EmailCaptureConfig()


@pytest.mark.parametrize(
    "config",
    [
        {"email_capture": {"strategy": "flagged"}},
        {"email_capture": {"strategy": "all", "unexpected": True}},
        {"email_capture": {"strategy": "starred", "initial_backfill_count": -1}},
        {"email_capture": {"strategy": "starred", "initial_backfill_count": 501}},
        {"email_capture": {"strategy": "starred", "initial_backfill_count": "20"}},
        {"email_capture": None},
    ],
)
def test_capture_config_rejects_unknown_strategies_and_invalid_values(config):
    with pytest.raises(ValidationError):
        parse_email_capture_config(config)


def test_watched_mailboxes_allow_normal_names_and_reject_control_characters():
    assert validate_watched_mailboxes(["INBOX", "Knowledge/Receipts"]) == [
        "INBOX",
        "Knowledge/Receipts",
    ]

    with pytest.raises(ValueError, match="control"):
        validate_watched_mailboxes(["INBOX\rINJECTED"])


def test_mailbox_canonicalization_is_stable_for_identity_and_cursor_keys():
    assert canonicalize_mailbox("inBoX") == "INBOX"
    assert canonicalize_mailbox("Cafe\u0301/Receipts") == "Caf\u00e9/Receipts"
    assert canonicalize_mailbox("Knowledge") == "Knowledge"
    assert canonicalize_mailbox("knowledge") == "knowledge"

    assert validate_watched_mailboxes(["Inbox", "Cafe\u0301/Receipts"]) == [
        "INBOX",
        "Caf\u00e9/Receipts",
    ]


@pytest.mark.parametrize("mailboxes", [[], [""], ["INBOX\nInjected"], ["a" * 256]])
def test_watched_mailboxes_reject_unsafe_values(mailboxes):
    with pytest.raises(ValueError):
        validate_watched_mailboxes(mailboxes)


def test_flag_signal_uses_only_the_standard_imap_flagged_flag():
    assert flag_signal_snapshot(["\\Seen", "\\Flagged"]) == {
        "matched": True,
        "flag": "\\Flagged",
    }
    assert flag_signal_snapshot(["starred", "Important", "$label1"]) == {
        "matched": False,
        "flag": "\\Flagged",
    }
    assert flag_signal_snapshot(["\\FLAGGED"]) == {
        "matched": True,
        "flag": "\\Flagged",
    }


def test_selective_imap_budgets_have_defaults_and_hard_caps():
    configured = Settings(_env_file=None)

    assert configured.imap_new_metadata_batch_size == 200
    assert configured.imap_signal_recheck_batch_size == 200
    assert configured.imap_capture_batch_size == 20

    with pytest.raises(ValidationError):
        Settings(_env_file=None, imap_new_metadata_batch_size=1001)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, imap_signal_recheck_batch_size=1001)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, imap_capture_batch_size=101)
