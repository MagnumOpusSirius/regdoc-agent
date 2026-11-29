"""Chat with the agent in the terminal, as one of the demo users.

    python cli.py --user maya          # admin
    python cli.py --user arjun         # medical writer (author)
    python cli.py --user vera          # read-only viewer

Every write asks you to approve it. Every run writes a trace to traces/.
"""

from __future__ import annotations

import argparse
import json

from regdoc.agent import Agent
from regdoc.model import ClaudeModel
from regdoc.platform import USERS, Platform

DIM, BOLD, YELLOW, RED, RESET = "\033[2m", "\033[1m", "\033[33m", "\033[31m", "\033[0m"


def ask_approval(user, tool_name, args) -> bool:
    print(f"\n{YELLOW}{BOLD}Approve write?{RESET} {tool_name}({json.dumps(args)})")
    return input("  [y/N] ").strip().lower() in ("y", "yes")


def show(event: dict) -> None:
    kind = event["kind"]
    if kind == "model_call":
        for call in event["tool_calls"]:
            print(f"{DIM}  -> {call['name']}({json.dumps(call['input'])}){RESET}")
    elif kind == "tool_blocked":
        print(f"{RED}  x {event['tool']} blocked ({event['reason']}): {event['message']}{RESET}")
    elif kind == "tool_call" and event["possible_injection"]:
        print(f"{RED}  ! {event['tool']} returned text that looks like a prompt injection{RESET}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", choices=sorted(USERS), default="maya")
    parser.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    args = parser.parse_args()
    user = USERS[args.user]
    agent = Agent(ClaudeModel(effort=args.effort), Platform(), approver=ask_approval, on_event=show)
    history: list = []
    print(f"{BOLD}RegDoc agent{RESET} as {user.name}. Ctrl-D to quit.")
    while True:
        try:
            request = input(f"\n{BOLD}you>{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not request:
            continue
        result = agent.run(user, request, history)
        print(f"\n{result.text}")
        print(f"{DIM}[{result.stop}, {result.steps} steps, {len(result.tool_calls)} tool calls, "
              f"${result.cost_usd:.4f}, trace: {result.trace_path}]{RESET}")


if __name__ == "__main__":
    main()
