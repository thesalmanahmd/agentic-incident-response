"""Anomaly detection with a rolling median, which one-off spikes cannot distort."""

from dataclasses import dataclass
from statistics import median

WINDOW = 30
THRESHOLD = 6.0
CONSECUTIVE = 3


@dataclass(frozen=True)
class Anomaly:
    service: str
    metric: str
    start: int
    score: float


def score(history: list[float], value: float) -> float:
    """Distance from normal, in robust standard deviations."""
    middle = median(history)
    spread = 1.4826 * median(abs(point - middle) for point in history)
    # A flat series has no spread. Allow 1% of its level, so tiny changes stay quiet.
    return abs(value - middle) / max(spread, abs(middle) * 0.01, 1e-9)


def detect(service: str, metric: str, values: list[float]) -> Anomaly | None:
    """Return the first sustained anomaly. Single spikes are ignored."""
    baseline = list(values[:WINDOW])
    streak: list[float] = []
    for index in range(WINDOW, len(values)):
        current = score(baseline, values[index])
        if current >= THRESHOLD:
            streak.append(current)
            if len(streak) == CONSECUTIVE:
                return Anomaly(service, metric, index - CONSECUTIVE + 1, max(streak))
            continue
        streak.clear()
        # Only normal points join the baseline, so an incident never becomes normal.
        baseline = [*baseline[1:], values[index]]
    return None
