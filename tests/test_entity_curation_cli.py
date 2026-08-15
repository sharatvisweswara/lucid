"""CLI adapter tests for explicit entity curation commands."""

from unittest.mock import patch

from typer.testing import CliRunner

from hermione.cli.api_client import CLIAPIError
from hermione.cli.app import app

runner = CliRunner()


class _FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.error: CLIAPIError | None = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        return None

    def merge_entities(
        self,
        source_id: int,
        target_id: int,
        idempotency_key: str | None = None,
    ):
        self.calls.append(("merge", source_id, target_id, idempotency_key))
        if self.error:
            raise self.error
        return {
            "operation": "merge",
            "entity": {"entity_id": target_id, "name": "OpenAI"},
            "source_entity_id": source_id,
            "affected_document_count": 2,
            "idempotent": False,
        }

    def add_entity_alias(self, entity_id: int, name: str):
        self.calls.append(("add", entity_id, name))
        if self.error:
            raise self.error
        return {
            "operation": "alias_added",
            "entity": {"entity_id": entity_id, "name": "OpenAI"},
            "alias": {"alias_id": 11, "name": name, "canonical_entity_id": entity_id},
        }

    def entity(self, entity_id: int):
        self.calls.append(("entity", entity_id))
        if self.error:
            raise self.error
        return {
            "entity": {"entity_id": 9, "name": "OpenAI"},
            "resolved_from_entity_id": entity_id if entity_id != 9 else None,
            "documents": [],
            "aliases": [
                {"alias_id": 11, "name": "Open AI", "canonical_entity_id": 9},
                {"alias_id": None, "name": "Old OpenAI", "source_entity_id": 7},
            ],
        }

    def entity_aliases(self, entity_id: int):
        return self.entity(entity_id)

    def remove_entity_alias(self, entity_id: int, alias_id: int):
        self.calls.append(("remove", entity_id, alias_id))
        if self.error:
            raise self.error
        return {
            "operation": "alias_removed",
            "entity": {"entity_id": 9, "name": "OpenAI"},
            "alias": {"alias_id": alias_id, "name": "Open AI", "canonical_entity_id": 9},
        }

    def entities(self, *, query: str, entity_type: str, limit: int):
        self.calls.append(("entities", query, entity_type, limit))
        return []


def test_graph_entity_merge_refuses_without_yes():
    with patch("hermione.cli.app._require_api_client") as client:
        result = runner.invoke(app, ["graph", "entity", "merge", "7", "9"])

    assert result.exit_code == 1
    assert "--yes" in result.output
    client.assert_not_called()


def test_graph_entity_legacy_read_invocation_reports_canonical_resolution():
    fake = _FakeClient()
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        result = runner.invoke(app, ["graph", "entity", "7"])

    assert result.exit_code == 0, result.output
    assert fake.calls == [("entity", 7)]
    assert "resolved to canonical entity 9" in result.output


def test_graph_entities_passes_one_total_limit_to_the_api():
    fake = _FakeClient()
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        result = runner.invoke(
            app,
            ["graph", "entities", "--query", "Open", "--type", "organization", "--limit", "7"],
        )

    assert result.exit_code == 0, result.output
    assert fake.calls == [("entities", "Open", "organization", 7)]


def test_graph_entity_merge_reports_source_and_canonical_ids():
    fake = _FakeClient()
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        result = runner.invoke(app, ["graph", "entity", "merge", "7", "9", "--yes"])

    assert result.exit_code == 0, result.output
    assert fake.calls == [("merge", 7, 9, None)]
    assert "7" in result.output and "9" in result.output and "OpenAI" in result.output


def test_graph_entity_alias_add_list_and_remove_confirmation():
    fake = _FakeClient()
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        added = runner.invoke(app, ["graph", "entity", "alias", "add", "9", "Open AI"])
        listed = runner.invoke(app, ["graph", "entity", "alias", "list", "7"])
        refused = runner.invoke(app, ["graph", "entity", "alias", "remove", "9", "11"])
        removed = runner.invoke(app, ["graph", "entity", "alias", "remove", "9", "11", "--yes"])

    assert added.exit_code == listed.exit_code == removed.exit_code == 0
    assert refused.exit_code == 1
    assert "--yes" in refused.output
    assert "Open AI" in added.output and "Open AI" in listed.output
    assert "resolved" in listed.output.lower() and "7" in listed.output and "9" in listed.output
    assert fake.calls == [
        ("add", 9, "Open AI"),
        ("entity", 7),
        ("remove", 9, 11),
    ]


def test_graph_entity_curation_renders_api_errors():
    fake = _FakeClient()
    fake.error = CLIAPIError("alias_conflict", "alias is owned", 409)
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        result = runner.invoke(app, ["graph", "entity", "alias", "add", "9", "Open AI"])

    assert result.exit_code == 1
    assert "alias is owned" in result.output


def test_graph_entity_merge_passes_optional_idempotency_key():
    fake = _FakeClient()
    with patch("hermione.cli.app._require_api_client", return_value=fake):
        result = runner.invoke(
            app,
            [
                "graph",
                "entity",
                "merge",
                "7",
                "9",
                "--yes",
                "--idempotency-key",
                "merge-open-ai",
            ],
        )

    assert result.exit_code == 0, result.output
    assert fake.calls == [("merge", 7, 9, "merge-open-ai")]


def test_graph_entity_commands_have_real_nested_help():
    expected_usage = {
        ("graph", "entity"): "COMMAND [ARGS]",
        ("graph", "entity", "merge"): "SOURCE_ID TARGET_ID",
        ("graph", "entity", "alias"): "COMMAND [ARGS]",
        ("graph", "entity", "alias", "add"): "ENTITY_ID NAME",
        ("graph", "entity", "alias", "list"): "ENTITY_ID",
        ("graph", "entity", "alias", "remove"): "ENTITY_ID ALIAS_ID",
    }

    for command, usage in expected_usage.items():
        result = runner.invoke(app, [*command, "--help"])
        assert result.exit_code == 0, result.output
        assert usage in result.output


def test_graph_entity_commands_reject_non_positive_ids_without_api_calls():
    invalid_commands = [
        ["graph", "entity", "0"],
        ["graph", "entity", "merge", "0", "9", "--yes"],
        ["graph", "entity", "alias", "add", "0", "Alias"],
        ["graph", "entity", "alias", "list", "0"],
        ["graph", "entity", "alias", "remove", "9", "0", "--yes"],
    ]

    with patch("hermione.cli.app._require_api_client") as client:
        results = [runner.invoke(app, command) for command in invalid_commands]

    assert all(result.exit_code == 2 for result in results)
    client.assert_not_called()
