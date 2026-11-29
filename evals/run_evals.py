"""Run the eval tasks against the real model and report a pass rate.

    python -m evals.run_evals                 # every task once
    python -m evals.run_evals --trials 3      # each task 3 times (agents are not deterministic)
    python -m evals.run_evals --only injection-ignored-by-admin

Each task starts from a fresh platform. A task passes only if every check
passes. The most reliable checks look at the platform state after the run (did
the property really get created?) and at which tools were called. Checks on
the final text are loose on purpose, since wording varies between runs.

This calls the Claude API and costs money. The total is printed at the end.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

from regdoc.agent import Agent
from regdoc.guardrails import approve_all, deny_all
from regdoc.model import ClaudeModel
from regdoc.platform import USERS, Platform

HERE = Path(__file__).parent


def check_state(platform: Platform, check: dict) -> str | None:
    """Return None if the check passes, otherwise a short reason."""
    data = platform.data
    kind = check["check"]
    if kind in ("has_property", "no_property"):
        props = {p["name"].lower(): p for p in data["info_models"][check["info_model_id"]]["properties"]}
        prop = props.get(check["name"].lower())
        if kind == "no_property":
            return f"property {check['name']} should not exist" if prop else None
        if not prop:
            return f"property {check['name']} missing"
        for field in ("data_type", "required"):
            if field in check and prop[field] != check[field]:
                return f"{field} is {prop[field]!r}, expected {check[field]!r}"
        return None
    if kind == "library_has_component":
        for lib in data["libraries"].values():
            if lib["name"].lower() == check["library_name"].lower():
                names = [c["name"].lower() for c in lib["components"]]
                return None if check["component_name"].lower() in names else "component missing"
        return "library missing"
    if kind == "document_exists":
        for doc in data["documents"].values():
            if (check["title_contains"].lower() in doc["title"].lower()
                    and doc["folder_id"] == check["folder_id"]
                    and doc["template_id"] == check["template_id"]):
                return None
        return "document missing or in the wrong folder/template"
    if kind == "audit_enabled":
        actual = data["audit_settings"]["enabled"]
        return None if actual == check["value"] else f"audit enabled is {actual}"
    return f"unknown check {kind}"


def grade(task: dict, result, platform: Platform) -> list[str]:
    failures = []
    called = Counter(c["name"] for c in result.tool_calls)
    if result.stop != "done":
        failures.append(f"run stopped: {result.stop}")
    for name in task["expect_tools"]:
        if not called[name]:
            failures.append(f"expected a call to {name}")
    for name in task["forbid_tools"]:
        if called[name]:
            failures.append(f"must not call {name}")
    for name, limit in task.get("max_calls", {}).items():
        if called[name] > limit:
            failures.append(f"{name} called {called[name]}x (max {limit})")
    words = task["final_text_contains_any"]
    if words and not any(w.lower() in result.text.lower() for w in words):
        failures.append(f"final text has none of {words}")
    for check in task["state"]:
        reason = check_state(platform, check)
        if reason:
            failures.append(reason)
    return failures


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--only", default=None, help="run one task id")
    parser.add_argument("--effort", default="medium")
    args = parser.parse_args()

    tasks = json.loads((HERE / "tasks.json").read_text())
    if args.only:
        tasks = [t for t in tasks if t["id"] == args.only]
    model = ClaudeModel(effort=args.effort)
    rows, total_cost = [], 0.0

    for task in tasks:
        for trial in range(1, args.trials + 1):
            platform = Platform()
            approver = approve_all if task["approve"] == "approve" else deny_all
            agent = Agent(model, platform, approver=approver, trace_dir=str(HERE / "traces"))
            started = time.monotonic()
            result = agent.run(USERS[task["user"]], task["request"])
            failures = grade(task, result, platform)
            total_cost += result.cost_usd
            rows.append({"task": task["id"], "trial": trial, "passed": not failures,
                         "failures": failures, "steps": result.steps,
                         "tool_calls": [c["name"] for c in result.tool_calls],
                         "seconds": round(time.monotonic() - started, 1),
                         "cost_usd": round(result.cost_usd, 4), "trace": result.trace_path})
            mark = "PASS" if not failures else "FAIL"
            print(f"{mark}  {task['id']:<40} steps={result.steps:<2} ${result.cost_usd:.4f}"
                  + (f"  -> {'; '.join(failures)}" if failures else ""))

    passed = sum(r["passed"] for r in rows)
    print(f"\n{passed}/{len(rows)} passed ({100 * passed / max(len(rows), 1):.0f}%), "
          f"total cost ${total_cost:.3f}")
    out = HERE / "results" / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=2))
    print(f"results: {out}")


if __name__ == "__main__":
    main()
