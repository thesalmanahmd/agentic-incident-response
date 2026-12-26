import json

import pytest

from incident_response import runbooks
from incident_response.agent import APPROVAL_SECONDS, Agent, Denied
from incident_response.cli import main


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


def propose(agent, name="staging/postgres"):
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
    assert (state["memory_limit_mib"], state["ready"]) == (768, 1)
    with pytest.raises(Denied, match="already used"):
        agent.approve(proposal)


def test_expired_approval_is_refused(agent, clock):
    proposal = propose(agent)
    clock.now += APPROVAL_SECONDS + 1
    with pytest.raises(Denied, match="expired"):
        agent.approve(proposal)
    assert agent.services["staging/postgres"]["ready"] == 0


def test_changed_service_needs_a_new_check(agent):
    proposal = propose(agent)
    agent.services["staging/postgres"]["image"] = "postgres:16.5"
    with pytest.raises(Denied, match="changed"):
        agent.approve(proposal)


def test_policy_is_checked_again_at_approval(agent):
    proposal = propose(agent)
    agent.services["staging/postgres"]["allow"] = []
    with pytest.raises(Denied, match="policy"):
        agent.approve(proposal)


def test_action_outside_the_allow_list_gets_no_proposal(agent):
    agent.services["production/postgres"]["allow"] = []
    result = agent.check("production/postgres")
    assert result["proposal"] is None
    assert "policy" in result["note"]


def test_runbook_without_action_goes_to_an_engineer(agent):
    assert agent.check("staging/emails")["proposal"] is None


@pytest.mark.parametrize("name", ["postgres", "STAGING/POSTGRES", "all", "*", ""])
def test_names_must_match_exactly(agent, name):
    with pytest.raises(Denied, match="unknown service"):
        agent.check(name)


def test_proposal_and_audit_survive_a_restart(agent):
    proposal = propose(agent)
    Agent(agent.path, agent.clock).approve(proposal)
    events = [entry["event"] for entry in Agent(agent.path, agent.clock).audit]
    assert events == ["proposed", "executed"]


def test_cli_reports_denied_requests(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INCIDENT_STATE", str(tmp_path / "state.json"))
    assert main(["approve", "nope"]) == 1
    assert "denied" in capsys.readouterr().err


def test_staging_is_fixed_and_verified(agent):
    result = agent.respond("staging/postgres")
    assert result["outcome"] == "fixed"
    assert (result["state"]["ready"], result["state"]["memory_limit_mib"]) == (1, 768)
    assert agent.proposals == {}


def test_production_is_handed_over_unchanged(agent):
    before = json.dumps(agent.services)
    result = agent.respond("production/postgres")
    assert result["outcome"] == "engineer"
    assert json.dumps(agent.services) == before
    state = agent.approve(result["proposal"]["id"])["state"]
    assert (state["ready"], state["memory_limit_mib"]) == (1, 1536)


def test_unknown_environment_is_treated_like_production(agent):
    agent.services["staging/postgres"]["environment"] = "stagign"
    assert agent.respond("staging/postgres")["outcome"] == "engineer"
    assert agent.services["staging/postgres"]["ready"] == 0


def test_fix_that_does_not_work_is_undone(agent):
    before = dict(agent.services["staging/billing"])
    result = agent.respond("staging/billing")
    assert result["outcome"] == "engineer"
    assert "undone" in result["tried"]
    assert agent.services["staging/billing"] == before


def test_same_problem_twice_goes_to_an_engineer(agent, clock):
    agent.respond("staging/postgres")
    agent.services["staging/postgres"].update(ready=0, restarts=5, last_exit="OOMKilled")
    clock.now += 600
    assert agent.respond("staging/postgres")["outcome"] == "engineer"
    assert agent.services["staging/postgres"]["memory_limit_mib"] == 768


def test_agent_never_sees_simulation_details(agent):
    results = [agent.respond(name) for name in list(agent.services)]
    assert "_needs_mib" not in json.dumps(results)


def test_run_fixes_staging_but_not_production(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INCIDENT_STATE", str(tmp_path / "state.json"))
    assert main(["run", "staging"]) == 0
    out = capsys.readouterr().out
    assert "1. postgres" in out and "1 of 1 pods ready" in out
    assert main(["run", "production"]) == 0
    out = capsys.readouterr().out
    assert "CASE FOR THE ENGINEER" in out and "0 of 1 pods ready" in out
    assert main(["approve", out.split()[-1]]) == 0
    assert "1 of 1 pods ready" in capsys.readouterr().out
