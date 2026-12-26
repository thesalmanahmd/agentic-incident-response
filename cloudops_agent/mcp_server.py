"""MCP server. Assistants can read and propose, but there is no approve tool."""

from mcp.server.fastmcp import FastMCP

from .agent import Agent, Denied
from .cli import default_state

server = FastMCP("cloudops-agent")


@server.tool()
def list_services() -> dict:
    """List services with their environment and ready pods."""
    return {
        name: {key: item[key] for key in ("environment", "ready", "replicas")}
        for name, item in Agent(default_state()).services.items()
    }


@server.tool()
def check_service(name: str) -> dict:
    """Diagnose one service by its exact name. May create a proposal for a human to approve."""
    try:
        return Agent(default_state()).check(name)
    except Denied as error:
        return {"denied": str(error)}


if __name__ == "__main__":
    server.run()
