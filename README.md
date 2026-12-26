![agentic-incident-response](assets/banner.svg)

[![test](https://github.com/thesalmanahmd/agentic-incident-response/actions/workflows/test.yml/badge.svg)](https://github.com/thesalmanahmd/agentic-incident-response/actions/workflows/test.yml)

An agentic system for incident response. It turns a storm of alerts into one incident, finds the likely root cause and picks the runbook. **In staging it fixes the problem and checks the result. In production it prepares the case, and an engineer decides.**

![Architecture](assets/architecture.svg)

## The problem

One slow database makes five services alert. Automation can restart all five, but it can't tell which one is broken. An engineer still has to work that out by hand, usually at the worst time.

This design gives the searching to the system and keeps the risky decision with a person.

## See it work

Needs Python 3.10 or newer. It runs on a **simulated cluster**, so you don't need a cloud account or an API key.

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

## How each stage works

| Stage | What happens |
|---|---|
| Detect | Compares each metric with its own recent normal, so one spike is ignored |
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
- The agent follows rules and runbooks. There is no language model inside; you connect one through MCP.
- It needs a correct map of which service depends on which.

## Test

```bash
pip install -e ".[mcp,dev]"
pytest
```
