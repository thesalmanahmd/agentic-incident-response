"""Group related anomalies and rank the likely root cause."""

from dataclasses import dataclass

from .detect import Anomaly

MAX_GAP = 10

# service -> services it depends on
Topology = dict[str, set[str]]


@dataclass(frozen=True)
class Cause:
    service: str
    score: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Incident:
    start: int
    anomalies: tuple[Anomaly, ...]
    causes: tuple[Cause, ...]


def upstream(service: str, topology: Topology) -> set[str]:
    """Everything a service depends on, directly or not. Safe with cycles."""
    seen: set[str] = set()
    queue = list(topology.get(service, ()))
    while queue:
        current = queue.pop()
        if current not in seen:
            seen.add(current)
            queue.extend(topology.get(current, ()))
    return seen - {service}


def _related(a: Anomaly, b: Anomaly, topology: Topology) -> bool:
    if abs(a.start - b.start) > MAX_GAP:
        return False
    return (
        a.service == b.service
        or a.service in upstream(b.service, topology)
        or b.service in upstream(a.service, topology)
    )


def _rank(group: list[Anomaly], topology: Topology) -> tuple[Cause, ...]:
    services = {anomaly.service for anomaly in group}
    first = {s: min(a.start for a in group if a.service == s) for s in services}
    begin = min(first.values())
    others = max(len(services) - 1, 1)
    causes = []
    for service in services:
        explained = sum(service in upstream(other, topology) for other in services)
        broken_upstream = len(upstream(service, topology) & services)
        early = 1 - (first[service] - begin) / (MAX_GAP * others)
        # Dependencies say more than timing, because metrics arrive with delays.
        total = 0.6 * explained / others + 0.4 * max(early, 0) - 0.3 * broken_upstream / others
        reasons = [f"{explained} affected services depend on it"]
        if first[service] == begin:
            reasons.append("changed first")
        if not broken_upstream:
            reasons.append("its own dependencies look healthy")
        causes.append(Cause(service, round(total, 3), tuple(reasons)))
    return tuple(sorted(causes, key=lambda cause: (-cause.score, cause.service)))


def correlate(anomalies: list[Anomaly], topology: Topology) -> list[Incident]:
    """Merge anomalies that are close in time and linked by a dependency."""
    groups: list[list[Anomaly]] = []
    for anomaly in sorted(anomalies, key=lambda a: (a.start, a.service, a.metric)):
        linked = [g for g in groups if any(_related(anomaly, other, topology) for other in g)]
        merged = [anomaly, *(item for group in linked for item in group)]
        groups = [group for group in groups if group not in linked] + [merged]
    incidents = [
        Incident(min(a.start for a in group), tuple(group), _rank(group, topology))
        for group in groups
    ]
    return sorted(incidents, key=lambda incident: incident.start)
