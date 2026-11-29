"""Observability: write every step of a run to a JSONL trace file.

One line per event: model call, tool call, approval, guardrail block, run end.
When an agent does something wrong, the trace is how you debug it. You read
what the model saw, what it called, with which arguments, and what came back.

Production systems send the same events to a tracing backend (OpenTelemetry,
Langfuse, LangSmith). A JSONL file has the same information and needs no setup.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

# USD per million tokens (input, output). Used for a cost estimate per run.
PRICES = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00),
          "claude-haiku-5-5": (0.10, 0.50)}


class Tracer:
    def __init__(self, trace_dir: str | Path | None = "traces", on_event=None) -> None:
        self.run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.path = None
        if trace_dir is not None:
            Path(trace_dir).mkdir(parents=True, exist_ok=True)
            self.path = Path(trace_dir) / f"{self.run_id}.jsonl"
        self.on_event = on_event  # optional live printer (the CLI uses this)
        self.events: list[dict] = []
        self.input_tokens = 0
        self.output_tokens = 0
        self.model = None

    def event(self, kind: str, **data) -> None:
        record = {"ts": round(time.time(), 3), "run_id": self.run_id, "kind": kind, **data}
        self.events.append(record)
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps(record, default=str) + "\n")
        if self.on_event:
            self.on_event(record)

    def add_usage(self, model: str, input_tokens: int, output_tokens: int) -> None:
        self.model = model
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens

    def cost_usd(self) -> float:
        price_in, price_out = PRICES.get(self.model or "", (0.0, 0.0))
        return (self.input_tokens * price_in + self.output_tokens * price_out) / 1_000_000
