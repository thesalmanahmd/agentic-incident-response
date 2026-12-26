"""Compare our log patterns with expert labels from the public Loghub collection.

    python scripts/measure_log_patterns.py

It downloads 2,000 labelled lines per system. A line counts as right only when its whole group
is exactly the group the experts made.
"""

import csv
import io
import urllib.request
from collections import defaultdict

from incident_response.logs import pattern

SOURCE = "https://raw.githubusercontent.com/logpai/loghub/master/{0}/{0}_2k.log_structured.csv"
USED_FOR_TUNING = ["Apache", "HDFS", "Linux", "OpenSSH", "OpenStack", "Zookeeper"]
UNSEEN = ["BGL", "HPC", "Hadoop", "HealthApp", "Mac", "Proxifier", "Spark", "Thunderbird"]


def accuracy(system: str) -> float:
    with urllib.request.urlopen(SOURCE.format(system), timeout=60) as reply:
        rows = list(csv.DictReader(io.StringIO(reply.read().decode("utf-8", errors="replace"))))
    ours, experts = defaultdict(set), defaultdict(set)
    for index, row in enumerate(rows):
        ours[pattern(row["Content"])].add(index)
        experts[row["EventId"]].add(index)
    correct = {frozenset(group) for group in experts.values()}
    return sum(len(group) for group in ours.values() if frozenset(group) in correct) / len(rows)


for title, systems in (("used while tuning", USED_FOR_TUNING), ("never seen before", UNSEEN)):
    scores = {system: accuracy(system) for system in systems}
    print(f"{title}: average {sum(scores.values()) / len(scores):.0%}")
    for system, score in scores.items():
        print(f"  {system:<12} {score:.0%}")
