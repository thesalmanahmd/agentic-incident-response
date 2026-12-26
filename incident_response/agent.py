"""The agent: inspect, consult a runbook, then act or hand over, depending on the environment."""

import json
import secrets
import time
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path

from . import runbooks

APPROVAL_SECONDS = 15 * 60
REPEAT_SECONDS = 60 * 60
AUTOMATIC = {"staging"}  # everything else goes to an engineer


class Denied(Exception):
    """The request breaks a rule. Nothing was changed."""


@dataclass
class Proposal:
    id: str
    service: str
    action: str
    summary: str
    observed: dict
    expires: float


class Agent:
    """Works on a simulated cluster kept in one JSON file."""

    def __init__(self, state: Path, clock=time.time):
        self.path = Path(state)
        self.clock = clock
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            cluster = resources.files(__package__).joinpath("data/cluster.json")
            data = {
                "services": json.loads(cluster.read_text(encoding="utf-8")),
                "proposals": {},
                "audit": [],
            }
        self.services = data["services"]
        self.proposals = {key: Proposal(**value) for key, value in data["proposals"].items()}
        self.audit = data["audit"]

    def _save(self, event: str, service: str, detail: str) -> None:
        self.audit.append(
            {"time": round(self.clock()), "event": event, "service": service, "detail": detail}
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "services": self.services,
            "proposals": {key: asdict(value) for key, value in self.proposals.items()},
            "audit": self.audit,
        }
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def _service(self, name: str) -> dict:
        # Exact names only. A near match must never select a target.
        if name not in self.services:
            raise Denied(f"unknown service: {name}")
        return self.services[name]

    @staticmethod
    def _visible(service: dict) -> dict:
        # Keys that start with "_" drive the simulation. The agent must not see them.
        return {key: value for key, value in service.items() if not key.startswith("_")}

    def check(self, name: str) -> dict:
        """Read a service, find the runbook and propose a fix if one is allowed."""
        service = self._service(name)
        result = {
            "service": name,
            "state": self._visible(service),
            "runbook": None,
            "proposal": None,
        }
        if service["ready"] == service["replicas"]:
            result["note"] = "healthy"
            return result

        match = runbooks.search(f"{service['last_exit']} restarts {service['restarts']}")
        if match is None:
            result["note"] = "no runbook matches, ask an engineer"
            return result
        book, _ = match
        result["runbook"] = book.title
        if book.action is None:
            result["note"] = "the runbook needs an engineer"
            return result
        if book.action not in service["allow"]:
            result["note"] = f"policy does not allow {book.action} on {name}"
            self._save("blocked", name, book.action)
            return result

        proposal = Proposal(
            id=secrets.token_hex(4),
            service=name,
            action=book.action,
            summary=self._describe(book.action, service),
            observed=self._visible(service),
            expires=self.clock() + APPROVAL_SECONDS,
        )
        self.proposals[proposal.id] = proposal
        self._save("proposed", name, proposal.summary)
        result["proposal"] = asdict(proposal)
        return result

    @staticmethod
    def _describe(action: str, service: dict) -> str:
        if action == "raise_memory":
            limit = service["memory_limit_mib"]
            return f"raise memory limit from {limit}Mi to {limit * 3 // 2}Mi"
        return "restart all pods"

    def approve(self, proposal_id: str) -> dict:
        """Run one approved proposal. Rules are checked again at this point."""
        proposal = self.proposals.pop(proposal_id, None)
        if proposal is None:
            raise Denied("unknown or already used approval")
        service = self._service(proposal.service)
        reason = None
        if self.clock() > proposal.expires:
            reason = "approval expired"
        elif proposal.action not in service["allow"]:
            reason = "policy no longer allows this action"
        elif self._visible(service) != proposal.observed:
            reason = "service changed since the proposal, check it again"
        if reason:
            self._save("refused", proposal.service, reason)
            raise Denied(reason)

        healthy = self._apply(service, proposal.action)
        self._save("executed", proposal.service, proposal.summary)
        return {
            "service": proposal.service,
            "done": proposal.summary,
            "healthy": healthy,
            "state": self._visible(service),
        }

    @staticmethod
    def _apply(service: dict, action: str) -> bool:
        """Change the simulated service and report whether it recovered."""
        if action == "raise_memory":
            service["memory_limit_mib"] = service["memory_limit_mib"] * 3 // 2
        if service["_needs_mib"] <= service["memory_limit_mib"]:
            service.update(ready=service["replicas"], restarts=0, last_exit=None)
            return True
        return False

    def respond(self, name: str) -> dict:
        """Fix staging automatically. Prepare production for an engineer."""
        result = self.check(name)
        service = self._service(name)
        if result.get("note") == "healthy":
            return {**result, "outcome": "healthy"}
        if result["proposal"] is None:
            return self._hand_over(result, result["note"])
        if service["environment"] not in AUTOMATIC:
            return self._hand_over(result, "needs an engineer's decision")

        proposal = self.proposals.pop(result["proposal"]["id"])
        result["proposal"] = None
        since = self.clock() - REPEAT_SECONDS
        if any(
            entry["service"] == name and entry["event"] == "autofixed" and entry["time"] >= since
            for entry in self.audit
        ):
            return self._hand_over(result, "already fixed once in the last hour, the cause remains")

        before = dict(service)
        if self._apply(service, proposal.action):
            self._save("autofixed", name, proposal.summary)
            return {
                **result,
                "outcome": "fixed",
                "done": proposal.summary,
                "state": self._visible(service),
            }
        service.clear()
        service.update(before)
        self._save("undone", name, proposal.summary)
        result["tried"] = f"{proposal.summary}, did not help, undone"
        return self._hand_over(result, "the runbook fix did not work")

    def _hand_over(self, result: dict, reason: str) -> dict:
        self._save("handed over", result["service"], reason)
        return {**result, "outcome": "engineer", "reason": reason}
