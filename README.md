![Agentic Incident Response](assets/banner.svg)

[![test](https://github.com/thesalmanahmd/agentic-incident-response/actions/workflows/test.yml/badge.svg)](https://github.com/thesalmanahmd/agentic-incident-response/actions/workflows/test.yml)

An agentic system for incident response. It turns a storm of alerts into one incident, finds what is new in the logs and explains it from your own documents, with the page number. **In staging it fixes the problem and checks the result. In production it prepares the case, and an engineer decides.**

![Architecture](assets/architecture.svg)

## The problem

One slow database makes five services alert. Automation can restart all five, but it can't tell which one is broken. The reason is somewhere in the logs, and the fix is often in a document nobody has opened for months. An engineer still has to connect them by hand, usually at the worst time.

This design gives the searching to the system and keeps the risky decision with a person.

## See it work

Needs Python 3.10 or newer. It runs on a **simulated cluster**, so you don't need a cloud account or an API key. The log and document parts work with your own files.

```bash
git clone https://github.com/thesalmanahmd/agentic-incident-response.git
cd agentic-incident-response
pip install -e .
incident run staging
incident run production
```

The same fault gets two different answers:

```
decide     staging: the agent may act
act        raise memory limit from 512Mi to 768Mi
verify     1 of 1 pods ready
```

```
decide     production: needs an engineer's decision

CASE FOR THE ENGINEER
service    production/postgres (postgres:16.4)
impact     0 of 1 pods ready
evidence   OOMKilled, 3 restarts, memory peak 1019 of 1024Mi
suggested  raise memory limit from 1024Mi to 1536Mi
approve    incident approve ad695c69
```

Then try `incident respond staging/billing`. The runbook fix doesn't help there, so the agent undoes it and calls an engineer.

## Knowledge Studio

![Knowledge Studio](assets/studio.png)

Metrics show that something broke. Logs show why, and the fix is often in a document nobody has opened for months. The studio connects the three, on your own machine:

1. **Import** several PDF, Markdown or text files at once. They become searchable passages in a [Qdrant](https://qdrant.tech) vector database.
2. **Analyse** a log file. The system finds problems that are new or keep repeating, and raises an alert.
3. **Read** the report. A small local language model explains the alert using your documents, with the file and page for each sentence.
4. **Respond.** The agent repairs staging, or prepares the production case for an engineer.

With Docker, everything starts together:

```bash
docker compose up --build
```

The first start downloads the container images and a model of about 1 GB. Then open http://127.0.0.1:8321, add the sample guides and choose the sample outage.

If Ubuntu says that `compose` is an unknown command, install it with `sudo apt install docker-compose-v2`.

Without Docker, use any OpenAI-compatible model server, such as [Ollama](https://ollama.com). Without a model server you still get the alert, the evidence and the matching pages.

```bash
pip install -e ".[studio]"
ollama pull qwen2.5:1.5b
incident studio
```

To read a log without the studio, run `incident logs app.log`. It reads syslog, `journalctl -o short-iso`, `kubectl logs --timestamps --prefix`, log4j and lines that start with an ISO time.

### What the language model may do

| Rule | Why |
|---|---|
| It explains, and has no tools | Text inside a log or document can't make it act |
| It isn't asked when no document matches | It can't guess an answer you didn't provide |
| The system adds the references, not the model | A small model often cites the wrong page |
| A sentence stays only if one source has most of its words and all of its numbers | Invented figures and advice are removed |
| It sees log patterns, without the values | Addresses, user names and most IDs stay out of the prompt |

These checks compare words and numbers. They can't prove that a sentence is right, so the report always shows the original passage.

### Log patterns on real systems

Measured against expert labels in the public [Loghub](https://github.com/logpai/loghub) collection, 2,000 lines per system. A line counts only when its whole group matches exactly.

| Logs | Average | Range |
|---|---|---|
| Eight systems never seen while designing the rules | **72%** | 2% to 100% |
| Six systems used while designing them | 81% | 36% to 100% |

Six of the eight unseen systems score between 81% and 100%. Thunderbird (23%) and Proxifier (2%) need their own rules. Run `python scripts/measure_log_patterns.py` to repeat it.

In the public OpenSSH sample, `incident logs` raises a critical alert for a real password attack: 85 "possible break-in" warnings and more than 500 failed passwords.

## How each stage works

| Stage | What happens |
|---|---|
| Detect | Compares each metric with its own recent normal, so one spike is ignored |
| Read logs | Turns lines into patterns and shows what is new or repeating |
| Correlate | Groups alerts that are close in time and linked by a dependency |
| Diagnose | Ranks the likely causes and gives a reason for each score |
| Decide | Checks the environment and the actions allowed on that service |
| Act | Staging only. Applies one runbook fix, verifies it, and undoes it if it fails |
| Hand over | Production. Gives the engineer the evidence, the runbook and a suggested fix |

## Guardrails

| Rule | Why |
|---|---|
| Only `staging` is automatic | An unknown or misspelled environment is treated like production |
| One automatic fix per service per hour | A problem that comes back needs a person, not another restart |
| A failed fix is undone | The agent leaves nothing half changed |
| Approvals work once and expire after 15 minutes | An old approval can't be reused |
| Rules are checked again at approval | The service may have changed since |
| Every step is logged | You can see what happened and when |

## How often is the diagnosis right?

Measured with `incident evaluate --runs 1000` on simulated faults:

| Measure | Result |
|---|---|
| Root cause ranked first | **68.9%** |
| Blaming the first service that changed | 49.0% |
| Faults detected | 90.7% |
| False alarms on 1,000 healthy runs | 0.0% |

The test data is messy on purpose: weak signals, late metrics, unrelated problems and missing data. Real systems will differ, so measure it on your own past incidents first.

## Connect an AI assistant

The MCP server lets an assistant diagnose the outage and respond to it. The same rules apply: it can fix staging, but it has no tool to approve a production change.

```bash
pip install -e ".[mcp]"
```

```json
{
  "mcpServers": {
    "incident-response": {
      "command": "python",
      "args": ["-m", "incident_response.mcp_server"],
      "env": { "INCIDENT_STATE": "/absolute/path/to/state.json" }
    }
  }
}
```

Set the same `INCIDENT_STATE` in your terminal to see its cases. Don't give the assistant shell access, because it could then run the approve command itself.

## Where it fits

| Stage | Project |
|---|---|
| **DevSecOps:** build, scan and sign | [devsecops-pipeline](https://github.com/thesalmanahmd/devsecops-pipeline) |
| **DevOps:** deploy from Git and repair drift | [gitops-platform](https://github.com/thesalmanahmd/gitops-platform) |
| **AIOps:** diagnose and respond | This project |

Each one runs on its own. Together they show how I design the path from a commit to a healthy service.

## Limits

- The cluster and metrics are simulated. A real version needs a Kubernetes client, real metrics, identities for approvers and protected audit storage.
- The agent acts on rules and runbooks. The language model only explains, and never decides or acts.
- The studio has no login, so it only listens on your own machine. Add sign-in and TLS before sharing it.
- Passages must be similar enough to be used. That limit was set on a few sample documents, so check it with your own.
- Scanned PDFs need OCR first. The embedding model works best with English.
- It needs a correct map of which service depends on which.

## Test

```bash
pip install -e ".[mcp,studio,dev]"
pytest
```
