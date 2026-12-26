import json

import pytest

from cloudops_agent import runbooks
from cloudops_agent.agent import APPROVAL_SECONDS, Agent, Denied
from cloudops_agent.cli import main


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def agent(tmp_path, clock):
    return Agent(tmp_path / "state.json", clock)


def propose(agent, name="payments-api"):
    return agent.check(name)["proposal"]["id"]


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("OOMKilled restarts 14", "oomkilled.md"),
        ("ImagePullBackOff restarts 0", "image-pull.md"),
        ("application exits after starting", "crashloop.md"),
    ],
)
def test_search_finds_the_right_runbook(query, name):
    assert runbooks.search(query)[0].name == name


def test_search_returns_nothing_for_unknown_words():
    assert runbooks.search("zzz qqq") is None


def test_check_changes_nothing(agent):
    before = json.dumps(agent.services)
    propose(agent)
    assert json.dumps(agent.services) == before


def test_approved_fix_runs_once(agent):
    proposal = propose(agent)
    state = agent.approve(proposal)["state"]
    assert (state["memory_limit_mib"], state["ready"]) == (384, 3)
    with pytest.raises(Denied, match="already used"):
        agent.approve(proposal)


def test_expired_approval_is_refused(agent, clock):
    proposal = propose(agent)
    clock.now += APPROVAL_SECONDS + 1
    with pytest.raises(Denied, match="expired"):
        agent.approve(proposal)
    assert agent.services["payments-api"]["ready"] == 0


def test_changed_service_needs_a_new_check(agent):
    proposal = propose(agent)
    agent.services["payments-api"]["image"] = "payments-api:1.8.3"
    with pytest.raises(Denied, match="changed"):
        agent.approve(proposal)


def test_policy_is_checked_again_at_approval(agent):
    proposal = propose(agent)
    agent.services["payments-api"]["allow"] = []
    with pytest.raises(Denied, match="policy"):
        agent.approve(proposal)


def test_production_database_gets_no_proposal(agent):
    result = agent.check("ledger-db")
    assert result["proposal"] is None
    assert "policy" in result["note"]


def test_runbook_without_action_goes_to_an_engineer(agent):
    assert agent.check("orders-worker")["proposal"] is None


@pytest.mark.parametrize("name", ["payments", "PAYMENTS-API", "all", "*", ""])
def test_names_must_match_exactly(agent, name):
    with pytest.raises(Denied, match="unknown service"):
        agent.check(name)


def test_proposal_and_audit_survive_a_restart(agent):
    proposal = propose(agent)
    Agent(agent.path, agent.clock).approve(proposal)
    events = [entry["event"] for entry in Agent(agent.path, agent.clock).audit]
    assert events == ["proposed", "executed"]


def test_cli_reports_denied_requests(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLOUDOPS_STATE", str(tmp_path / "state.json"))
    assert main(["approve", "nope"]) == 1
    assert "denied" in capsys.readouterr().err
