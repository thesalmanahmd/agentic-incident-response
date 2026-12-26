import asyncio

import pytest

pytest.importorskip("mcp")

from incident_response import mcp_server


def test_assistants_cannot_approve():
    tools = asyncio.run(mcp_server.server.list_tools())
    assert {tool.name for tool in tools} == {
        "list_services",
        "diagnose_outage",
        "check_service",
        "respond_to_problem",
    }


def test_check_returns_a_proposal(tmp_path, monkeypatch):
    monkeypatch.setenv("INCIDENT_STATE", str(tmp_path / "state.json"))
    assert mcp_server.check_service("staging/postgres")["proposal"]["action"] == "raise_memory"
    assert "denied" in mcp_server.check_service("postgres")


def test_assistant_cannot_change_production(tmp_path, monkeypatch):
    monkeypatch.setenv("INCIDENT_STATE", str(tmp_path / "state.json"))
    assert mcp_server.respond_to_problem("production/postgres")["outcome"] == "engineer"
    assert mcp_server.list_services()["production/postgres"]["ready"] == 0
    assert mcp_server.respond_to_problem("staging/postgres")["outcome"] == "fixed"


def test_diagnosis_names_the_database():
    assert mcp_server.diagnose_outage()["causes"][0]["service"] == "postgres"
