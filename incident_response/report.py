"""From a log file to an alert and a report an engineer can act on."""

from .assistant import RULES, Offline, ask_model, keep_supported, number
from .knowledge import Knowledge
from .logs import alerts, findings, parse


def build(name: str, text: str, knowledge: Knowledge, model=ask_model) -> dict:
    """Analyse a log. The rules find the facts, and the model only explains them."""
    lines = parse(text, name.rsplit(".", 1)[0])
    if not lines:
        raise ValueError("no log lines with a time were found")
    result = {
        "file": name,
        "lines": len(lines),
        "patterns": len(findings(lines)),
        "from": min(line.time for line in lines),
        "to": max(line.time for line in lines),
        "alert": None,
        "others": [],
        "guidance": [],
        "explanation": "",
        "note": "",
    }
    raised = alerts(lines)
    if not raised:
        return result | {"markdown": markdown(result)}

    found = raised[0]
    result["others"] = [
        f"{item.severity}, {item.kind}: {item.service}: {item.title}" for item in raised[1:]
    ]

    # Patterns leave out names, addresses and values, so those do not reach the model.
    evidence = [
        {
            "time": item.first_time,
            "service": item.service,
            "count": item.count,
            "text": item.pattern,
        }
        for item in found.evidence[:8]
    ]
    result["alert"] = {
        "severity": found.severity,
        "kind": found.kind,
        "service": found.service,
        "started": found.started,
        "title": found.title,
        "evidence": evidence,
    }
    same = [item["text"] for item in evidence if item["service"] == found.service][:3]
    sources = knowledge.search(" ".join(same).replace("<*>", ""), limit=3)
    result["guidance"] = [vars(source) for source in sources]
    if not sources:
        result["note"] = "No imported document covers this problem."
    else:
        facts = "\n".join(f"{e['service']}: {e['text']} ({e['count']} times)" for e in evidence)
        prompt = (
            f"SOURCES\n{number(sources)}\n\nLOG PATTERNS\n{facts}\n\nQUESTION\n"
            "What most likely happened, and what do the sources say to check or do first?"
        )
        try:
            text, dropped = keep_supported(model(RULES, prompt), sources, facts)
            result["explanation"] = text
            if dropped:
                result["note"] = f"{dropped} unsupported sentence(s) removed from the explanation."
        except Offline as error:
            result["note"] = f"No explanation: {error}. The facts below do not need it."
    return result | {"markdown": markdown(result)}


def markdown(result: dict) -> str:
    out = [
        f"# Incident report: {result['file']}",
        "",
        f"{result['lines']} lines, {result['patterns']} patterns",
        "",
        f"{result['from']} to {result['to']}",
        "",
    ]
    found = result["alert"]
    if not found:
        return "\n".join([*out, "No alert. Nothing unusual was found in this file.", ""])
    out += [
        "## Alert",
        "",
        f"- Severity: **{found['severity']}**",
        f"- Service: **{found['service']}**",
        f"- Started: {found['started']}",
        f"- Signal: `{found['title']}`",
        f"- Why: {'a problem not seen earlier in this file' if found['kind'] == 'new' else 'the same problem keeps repeating'}",
        "",
        "## Evidence",
        "",
        "| First seen | Service | Count | Pattern |",
        "|---|---|---|---|",
    ]
    for item in found["evidence"]:
        safe = item["text"].replace("|", "\\|")
        out.append(f"| {item['time']} | {item['service']} | {item['count']} | `{safe}` |")
    out += [""] + [f"Also raised: `{other}`" for other in result["others"]]
    if result["explanation"]:
        out += [
            "",
            "## Explanation",
            "",
            "Written by the local model. Check it against the sources.",
            "",
        ]
        out.append(result["explanation"])
    if result["guidance"]:
        out += ["", "## From your documents", ""]
        for index, source in enumerate(result["guidance"], 1):
            out += [f"**[{index}] {source['file']}, page {source['page']}**", ""]
            out += [f"> {line}".rstrip() for line in source["text"].splitlines()] + [""]
    if result["note"]:
        out += ["", result["note"]]
    out += ["", "## Decision", "", "An engineer decides what to change in production.", ""]
    return "\n".join(out)
