"""Synthetic services with injected faults, so results can be measured."""

import random
from dataclasses import dataclass

TOPOLOGY = {
    "web": {"api"},
    "api": {"orders", "auth"},
    "orders": {"postgres", "kafka"},
    "billing": {"kafka", "postgres"},
    "auth": {"redis"},
    "emails": {"kafka"},
    "postgres": set(),
    "kafka": set(),
    "redis": set(),
}
BASELINES = {"latency_ms": 100.0, "error_rate": 2.0, "cpu_percent": 40.0}
LENGTH = 120


@dataclass(frozen=True)
class Scenario:
    metrics: dict[tuple[str, str], list[float]]
    cause: str | None


def dependents(service: str) -> dict[str, int]:
    """Services that feel a fault, with their distance from it."""
    distance = {service: 0}
    queue = [service]
    while queue:
        current = queue.pop(0)
        for name, needs in TOPOLOGY.items():
            if current in needs and name not in distance:
                distance[name] = distance[current] + 1
                queue.append(name)
    return distance


def _inject(metrics: dict, rng: random.Random, cause: str, start: int) -> None:
    for service, hops in dependents(cause).items():
        # Some services do not visibly react, and metrics arrive late.
        if hops and rng.random() < 0.25:
            continue
        begin = start + hops * rng.randint(0, 2) + rng.randint(0, 5)
        size = 1 + rng.uniform(0.25, 1.6) * 0.85**hops
        for metric in rng.sample(sorted(BASELINES), rng.randint(1, 3)):
            for index in range(begin, LENGTH):
                metrics[service, metric][index] *= size


def scenario(seed: int, faulty: bool = True) -> Scenario:
    rng = random.Random(seed)
    metrics = {
        (service, metric): [rng.gauss(level, level * 0.08) for _ in range(LENGTH)]
        for service in TOPOLOGY
        for metric, level in BASELINES.items()
    }
    # Harmless one-sample spikes, as real monitoring has.
    for key in rng.sample(sorted(metrics), 6):
        metrics[key][rng.randrange(40, LENGTH)] *= 3
    if not faulty:
        return Scenario(metrics, None)

    cause = rng.choice(sorted(TOPOLOGY))
    start = rng.randrange(50, 90)
    _inject(metrics, rng, cause, start)
    # One run in five has a second, unrelated problem at about the same time.
    if rng.random() < 0.2:
        other = rng.choice(sorted(set(TOPOLOGY) - {cause}))
        metric = rng.choice(sorted(BASELINES))
        for index in range(start + rng.randint(-4, 4), LENGTH):
            metrics[other, metric][index] *= 1.7
    # One run in ten has no metrics from the broken service at all.
    if rng.random() < 0.1:
        metrics = {key: values for key, values in metrics.items() if key[0] != cause}
    return Scenario(metrics, cause)


def database_outage() -> Scenario:
    """The example used by `incident run`: PostgreSQL slows down and takes others with it."""
    rng = random.Random(3)
    metrics = {
        (service, metric): [rng.gauss(level, level * 0.05) for _ in range(LENGTH)]
        for service in TOPOLOGY
        for metric, level in BASELINES.items()
    }
    # The database reports last, so blaming the first alert would be wrong.
    for service, start in {
        "web": 50,
        "api": 51,
        "orders": 51,
        "billing": 52,
        "postgres": 53,
    }.items():
        for metric in ("latency_ms", "error_rate"):
            for index in range(start, LENGTH):
                metrics[service, metric][index] *= 3
    return Scenario(metrics, "postgres")
