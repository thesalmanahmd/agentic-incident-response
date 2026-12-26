"""Log analytics: turn thousands of lines into patterns and show what is new."""

import re
from collections import Counter
from dataclasses import dataclass

# Values that change from line to line. The order matters: specific shapes come first.
_DAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
_MASKS = [
    (re.compile(p), r)
    for p, r in [
        (r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "<*>"),  # UUID
        (rf"\b{_DAY} {_MONTH}\b", "<*>"),
        (r"(\b[A-Za-z_][\w.]*)=[^\s,;)\]]+", r"\1=<*>"),  # key=value
        (r"(\buser )(?!<)[^\s:\[(]+", r"\1<*>"),
        (r"(\bfor )\S+(?= from )", r"\1<*>"),
        (r"\b0x[0-9a-fA-F]+\b", "<*>"),
        (r"\bblk_-?\d+\b", "<*>"),
        (r"(?<![\w.])(?:/[\w.\-]+){2,}/?", "<*>"),  # path
        (r"\b(?:[\w\-]+\.){2,}[A-Za-z]{2,}\b", "<*>"),  # host name
        (r"(?<![A-Za-z])-?\d+(?:[.,:]\d+)*", "<*>"),  # numbers, times and IP addresses
        (r"<\*>(?:[,:/]?<\*>)+", "<*>"),
    ]
]
_ISO = r"(?P<time>\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)\S*"
_FORMATS = [
    # kubectl logs --timestamps --prefix
    re.compile(rf"^\[(?:pod/)?(?P<service>[^\]]+)\] {_ISO}\s+(?P<message>.*)$"),
    # journalctl -o short-iso
    re.compile(rf"^{_ISO} \S+ (?P<service>[\w.\-/]+)\[\d+\]: (?P<message>.*)$"),
    # syslog, which has no year
    re.compile(
        r"^(?P<month>[A-Z][a-z]{2}) +(?P<day>\d{1,2}) (?P<clock>\d\d:\d\d:\d\d) \S+ "
        r"(?P<service>[\w.\-/()]+?)(?:\[\d+\])?: (?P<message>.*)$"
    ),
    # log4j style: time - LEVEL [thread] - message
    re.compile(rf"^{_ISO} +- +(?P<message>[A-Z]+ .*)$"),
    # time service message
    re.compile(rf"^{_ISO}\s+(?P<service>[a-z][\w.\-/]*):?\s+(?P<message>.*)$"),
    re.compile(rf"^{_ISO}\s+(?P<message>.*)$"),
]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_PROBLEM = re.compile(
    r"\b(?:error|fatal|panic|critical|warn(?:ing)?|fail(?:ed|ure)?|exception|timed out|timeout|"
    r"refused|denied|killed|out of memory|oomkilled|no space left|corrupt(?:ed)?|break-in)\b",
    re.IGNORECASE,
)
_CRITICAL = re.compile(
    r"\b(?:fatal|panic|critical|out of memory|oomkilled|signal 9|no space left|corrupt(?:ed)?|break-in)\b",
    re.IGNORECASE,
)
_QUIET = re.compile(r"(?:INFO|DEBUG|TRACE)\b")
REPEATED = 20  # a problem seen this often is worth an alert even if it is not new


@dataclass(frozen=True)
class Line:
    time: str
    service: str
    message: str


@dataclass(frozen=True)
class Finding:
    pattern: str
    count: int
    first_time: str
    service: str
    example: str


def pattern(message: str) -> str:
    """Replace the parts that vary, so equal events look equal."""
    for mask, replacement in _MASKS:
        message = mask.sub(replacement, message)
    return " ".join(message.split())


def parse(text: str, service: str = "log") -> list[Line]:
    """Read common log formats. Lines without a time, such as stack traces, are skipped."""
    lines = []
    for raw in text.splitlines():
        match = next((found for form in _FORMATS if (found := form.match(raw))), None)
        if match is None:
            continue
        parts = match.groupdict()
        if "month" in parts:
            if parts["month"] not in _MONTHS:
                continue
            month = _MONTHS.index(parts["month"]) + 1
            time = f"{month:02}-{int(parts['day']):02} {parts['clock']}"
        else:
            time = parts["time"].replace("T", " ")
        lines.append(Line(time, parts.get("service") or service, parts["message"].strip()))
    return lines


def findings(lines: list[Line]) -> list[Finding]:
    """Group equal events, in the order they started."""
    counts: Counter = Counter()
    first: dict[tuple[str, str], Line] = {}
    for line in sorted(lines, key=lambda item: item.time):
        key = (line.service, pattern(line.message))
        counts[key] += 1
        first.setdefault(key, line)
    return [
        Finding(key[1], counts[key], line.time, line.service, line.message)
        for key, line in first.items()
    ]


@dataclass(frozen=True)
class Alert:
    severity: str  # critical or warning
    kind: str  # new or repeated
    service: str
    started: str
    title: str
    evidence: tuple[Finding, ...]


def alerts(lines: list[Line]) -> list[Alert]:
    """Raise at most two alerts: one for new problems, one for problems that keep repeating.

    The first quarter of the file shows what is usual. The most serious alert comes first.
    """
    lines = sorted(lines, key=lambda item: item.time)
    usual = {(line.service, pattern(line.message)) for line in lines[: len(lines) // 4]}
    problems = [
        item
        for item in findings(lines)
        if _PROBLEM.search(item.example) and not _QUIET.match(item.example)
    ]
    new = [item for item in problems if (item.service, item.pattern) not in usual]
    repeated = [item for item in problems if item not in new and item.count >= REPEATED]
    raised = []
    for kind, chosen in (("new", new), ("repeated", repeated)):
        if not chosen:
            continue
        serious = [item for item in chosen if _CRITICAL.search(item.example)]
        lead = serious[0] if serious else chosen[0]
        evidence = [lead] + [item for item in chosen if item is not lead]
        raised.append(
            Alert(
                "critical" if serious else "warning",
                kind,
                lead.service,
                chosen[0].first_time,
                lead.pattern,
                tuple(evidence),
            )
        )
    return sorted(
        raised,
        key=lambda item: (item.severity != "critical", -sum(e.count for e in item.evidence)),
    )
