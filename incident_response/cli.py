"""Command line entry point."""

import argparse
import os
import sys
from pathlib import Path

from .agent import Agent, Denied
from .evaluate import analyse, evaluate
from .simulate import database_outage


def default_state() -> Path:
    return Path(os.environ.get("INCIDENT_STATE", ".incident/state.json"))


def show_diagnosis() -> str:
    """Analyse the example outage and return the most likely cause."""
    alerts, incidents = analyse(database_outage())
    incident = incidents[0]
    affected = sorted({anomaly.service for anomaly in incident.anomalies})
    print(f"detect     {alerts} alerts from {len(affected)} services")
    print(f"correlate  {len(incidents)} incident: {', '.join(affected)}")
    for position, cause in enumerate(incident.causes, 1):
        label = "diagnose " if position == 1 else "         "
        print(
            f"{label}  {position}. {cause.service:<9} {cause.score:>5.2f}  {'; '.join(cause.reasons)}"
        )
    return incident.causes[0].service


def show_response(result: dict) -> None:
    state = result["state"]
    ready = f"{state['ready']} of {state['replicas']} pods ready"
    if result["outcome"] == "healthy":
        print(f"verify     {ready}")
        return
    if result["runbook"]:
        print(f"runbook    {result['runbook']}")
    if result["outcome"] == "fixed":
        print("decide     staging: the agent may act")
        print(f"act        {result['done']}")
        print(f"verify     {ready}")
        return
    print(f"decide     {state['environment']}: {result['reason']}")
    print("\nCASE FOR THE ENGINEER")
    print(f"service    {result['service']} ({state['image']})")
    print(f"impact     {ready}")
    print(f"evidence   {state['last_exit']}, {state['restarts']} restarts, ", end="")
    print(f"memory peak {state['memory_peak_mib']} of {state['memory_limit_mib']}Mi")
    if result.get("tried"):
        print(f"tried      {result['tried']}")
    if result["proposal"]:
        print(f"suggested  {result['proposal']['summary']}")
        print(f"approve    incident approve {result['proposal']['id']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="incident", description="Agentic incident response (simulated)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="handle the example outage from first alert to outcome")
    run.add_argument("environment", choices=["staging", "production"])
    respond = commands.add_parser("respond", help="handle one service, such as staging/billing")
    respond.add_argument("service")
    approve = commands.add_parser("approve", help="apply a suggested fix, as the engineer")
    approve.add_argument("id")
    commands.add_parser("list", help="show every service")
    commands.add_parser("audit", help="show what happened")
    commands.add_parser("reset", help="restore the sample cluster")
    measure = commands.add_parser("evaluate", help="measure how often the diagnosis is right")
    measure.add_argument("--runs", type=int, default=300)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "reset":
        default_state().unlink(missing_ok=True)
        print("sample cluster restored")
        return 0
    if args.command == "evaluate":
        for name, value in evaluate(args.runs).items():
            shown = f"{value:.1f}" if name.startswith("average") else f"{value:.1%}"
            print(f"{name:<32} {shown}")
        return 0

    agent = Agent(default_state())
    try:
        if args.command == "run":
            show_response(agent.respond(f"{args.environment}/{show_diagnosis()}"))
        elif args.command == "respond":
            show_response(agent.respond(args.service))
        elif args.command == "approve":
            result = agent.approve(args.id)
            state = result["state"]
            print(f"act        {result['done']}")
            print(f"verify     {state['ready']} of {state['replicas']} pods ready")
        elif args.command == "list":
            for name, item in agent.services.items():
                print(f"{name:<20} {item['ready']}/{item['replicas']} ready")
        elif args.command == "audit":
            for entry in agent.audit:
                print(
                    f"{entry['time']}  {entry['event']:<11}  {entry['service']:<20} {entry['detail']}"
                )
    except Denied as error:
        print(f"denied     {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
