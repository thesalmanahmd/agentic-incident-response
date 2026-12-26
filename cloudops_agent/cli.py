"""Command line entry point."""

import argparse
import os
import sys
from pathlib import Path

from .agent import Agent, Denied


def default_state() -> Path:
    return Path(os.environ.get("CLOUDOPS_STATE", ".cloudops/state.json"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cloudops", description="Cloud operations agent (simulated)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show every service")
    check = commands.add_parser("check", help="diagnose one service")
    check.add_argument("service")
    approve = commands.add_parser("approve", help="run one proposal")
    approve.add_argument("id")
    commands.add_parser("audit", help="show what happened")
    commands.add_parser("reset", help="restore the sample cluster")
    args = parser.parse_args(argv)

    if args.command == "reset":
        default_state().unlink(missing_ok=True)
        print("sample cluster restored")
        return 0

    agent = Agent(default_state())
    try:
        if args.command == "list":
            for name, item in agent.services.items():
                print(
                    f"{name:<15} {item['environment']:<11} {item['ready']}/{item['replicas']} ready"
                )
        elif args.command == "check":
            result = agent.check(args.service)
            state = result["state"]
            print(f"status    {state['ready']} of {state['replicas']} pods ready")
            if state["last_exit"]:
                print(f"reason    {state['last_exit']}, {state['restarts']} restarts")
            if result["runbook"]:
                print(f"runbook   {result['runbook']}")
            if result["proposal"]:
                print(f"proposal  {result['proposal']['summary']}")
                print(f"approve   cloudops approve {result['proposal']['id']}")
            else:
                print(f"result    {result['note']}")
        elif args.command == "approve":
            result = agent.approve(args.id)
            state = result["state"]
            print(f"done      {result['done']}")
            print(f"status    {state['ready']} of {state['replicas']} pods ready")
        elif args.command == "audit":
            for entry in agent.audit:
                print(
                    f"{entry['time']}  {entry['event']:<9} {entry['service']:<15} {entry['detail']}"
                )
    except Denied as error:
        print(f"denied    {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
