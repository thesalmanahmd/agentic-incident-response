"""The agent: inspect, consult a runbook, propose, wait for approval, act."""

import json
import secrets
import time
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path

from . import runbooks

APPROVAL_SECONDS = 15 * 60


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

    def check(self, name: str) -> dict:
        """Read a service, find the runbook and propose a fix if one is allowed."""
        service = self._service(name)
        result = {"service": name, "state": dict(service), "runbook": None, "proposal": None}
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
            observed=dict(service),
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
        elif service != proposal.observed:
            reason = "service changed since the proposal, check it again"
        if reason:
            self._save("refused", proposal.service, reason)
            raise Denied(reason)

        if proposal.action == "raise_memory":
            service["memory_limit_mib"] = service["memory_limit_mib"] * 3 // 2
        service.update(ready=service["replicas"], restarts=0, last_exit=None)
        self._save("executed", proposal.service, proposal.summary)
        return {"service": proposal.service, "done": proposal.summary, "state": dict(service)}
