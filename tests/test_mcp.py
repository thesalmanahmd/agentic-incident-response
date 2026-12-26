import asyncio

import pytest

pytest.importorskip("mcp")

from cloudops_agent import mcp_server


def test_assistants_cannot_approve():
    tools = asyncio.run(mcp_server.server.list_tools())
    assert {tool.name for tool in tools} == {"list_services", "check_service"}


def test_check_returns_a_proposal(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDOPS_STATE", str(tmp_path / "state.json"))
    assert mcp_server.check_service("payments-api")["proposal"]["action"] == "raise_memory"
    assert "denied" in mcp_server.check_service("payments")
