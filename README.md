![cloudops-agent](assets/banner.svg)

[![test](https://github.com/thesalmanahmd/cloudops-agent/actions/workflows/test.yml/badge.svg)](https://github.com/thesalmanahmd/cloudops-agent/actions/workflows/test.yml)

A small sample of how I design AI agents for cloud operations. The agent inspects a service, finds the matching runbook and proposes a fix. A human approves it before anything changes.

It runs on a **simulated cluster with made-up data**, so you can try it safely without a cloud account or an API key.

## How it works

```mermaid
flowchart LR
  A[Check service] --> B[Search runbooks]
  B --> C{Policy allows it?}
  C -- no --> D[Hand to an engineer]
  C -- yes --> E[Proposal]
  E --> F{Human approves?}
  F -- no --> G[Expires after 15 minutes]
  F -- yes --> H[Check rules again]
  H --> I[Apply and audit]
```

## Try it

Needs Python 3.10 or newer.

```bash
git clone https://github.com/thesalmanahmd/cloudops-agent.git
cd cloudops-agent
pip install -e .

cloudops list
cloudops check payments-api
cloudops approve <id>
cloudops audit
```

Then try `cloudops check ledger-db`. It has the same fault, but it is a production database, so policy blocks the fix.

## Connect an AI assistant

The MCP server lets an assistant list services, diagnose them and propose fixes. It has no approve tool, so approval stays in your terminal.

```bash
pip install -e ".[mcp]"
```

```json
{
  "mcpServers": {
    "cloudops": {
      "command": "python",
      "args": ["-m", "cloudops_agent.mcp_server"],
      "env": { "CLOUDOPS_STATE": "/absolute/path/to/state.json" }
    }
  }
}
```

Set the same `CLOUDOPS_STATE` in your terminal so that you can approve what the assistant proposes. An assistant that also has shell access could run the approve command itself, so don't give it one.

## Safety rules

| Rule | Why |
|---|---|
| Exact service names only | A near match must never pick the wrong target |
| Each service lists its allowed actions | Production can be read-only |
| Approvals work once and expire | An old approval cannot be replayed |
| Rules are checked again at approval | The service may have changed since the proposal |
| Proposals, refusals and changes are logged | You can see what happened |

## Limits

- Diagnosis uses local text search over three sample runbooks. There is no language model inside; you connect one through MCP.
- It does not talk to a real cluster. That would need a Kubernetes client, real identities for approvers and tamper-resistant audit storage.

## Test

```bash
pip install -e ".[mcp,dev]"
pytest
```
