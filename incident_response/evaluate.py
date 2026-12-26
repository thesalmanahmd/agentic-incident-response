"""Find incidents in metrics, and measure how often the ranking is right."""

from .correlate import Incident, correlate
from .detect import detect
from .simulate import TOPOLOGY, Scenario, scenario


def analyse(case: Scenario) -> tuple[int, list[Incident]]:
    found = [detect(service, metric, values) for (service, metric), values in case.metrics.items()]
    anomalies = [anomaly for anomaly in found if anomaly]
    return len(anomalies), correlate(anomalies, TOPOLOGY)


def evaluate(runs: int) -> dict[str, float]:
    top1 = top3 = first = detected = alerts = incidents_total = false_alarms = 0
    for seed in range(runs):
        case = scenario(seed)
        count, incidents = analyse(case)
        alerts += count
        incidents_total += len(incidents)
        if incidents:
            detected += 1
            # Judge the largest incident, which is the one people would open first.
            largest = max(incidents, key=lambda i: len(i.anomalies))
            ranked = [cause.service for cause in largest.causes]
            top1 += ranked[0] == case.cause
            top3 += case.cause in ranked[:3]
            # Baseline: blame whichever service changed first.
            everything = [a for incident in incidents for a in incident.anomalies]
            first += min(everything, key=lambda a: (a.start, a.service)).service == case.cause
        false_alarms += bool(analyse(scenario(100_000 + seed, faulty=False))[1])
    return {
        "faults detected": detected / runs,
        "root cause ranked first": top1 / runs,
        "root cause in top three": top3 / runs,
        "baseline: first to change": first / runs,
        "false alarms on healthy runs": false_alarms / runs,
        "average alerts per fault": alerts / runs,
        "average incidents per fault": incidents_total / runs,
    }
