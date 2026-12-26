"""MCP server. An assistant can fix staging. In production it can only prepare a case."""

from mcp.server.fastmcp import FastMCP

from .agent import Agent, Denied
from .cli import default_state
from .evaluate import analyse
from .simulate import database_outage

server = FastMCP("agentic-incident-response")


@server.tool()
def list_services() -> dict:
    """List services with their environment and ready pods."""
    return {
        name: {key: item[key] for key in ("environment", "ready", "replicas")}
        for name, item in Agent(default_state()).services.items()
    }


@server.tool()
def diagnose_outage() -> dict:
    """Group the alerts of the example outage and rank the likely causes, with reasons."""
    alerts, incidents = analyse(database_outage())
    causes = [
        {"service": cause.service, "score": cause.score, "reasons": list(cause.reasons)}
        for cause in incidents[0].causes
    ]
    return {"alerts": alerts, "incidents": len(incidents), "causes": causes}


@server.tool()
def check_service(name: str) -> dict:
    """Check one service by its exact name, such as staging/postgres. May create a proposal for a human to approve."""
    try:
        return Agent(default_state()).check(name)
    except Denied as error:
        return {"denied": str(error)}


@server.tool()
def respond_to_problem(name: str) -> dict:
    """Fix a staging service, or prepare a case for an engineer in any other environment.

    There is no tool to approve a production change. An engineer does that.
    """
    try:
        return Agent(default_state()).respond(name)
    except Denied as error:
        return {"denied": str(error)}


if __name__ == "__main__":
    server.run()
