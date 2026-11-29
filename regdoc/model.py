"""The model layer: one function, "given the conversation and tools, what next?"

ClaudeModel calls the real Claude API. ScriptedModel replays canned turns, so
tests can check the loop and guardrails without an API key or any cost.
Both return a ModelTurn, so agent.py doesn't care which one it has.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    input: Any


@dataclass
class ModelTurn:
    stop_reason: str  # "end_turn", "tool_use", "max_tokens", "refusal", ...
    content: list  # raw content blocks, appended back to the conversation unchanged
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class ClaudeModel:
    def __init__(self, model: str = "claude-opus-5-5", effort: str = "medium",
                 max_tokens: int = 16000) -> None:
        import anthropic  # imported here so tests run without the package configured

        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens

    def create(self, system: str, messages: list, tools: list[dict]) -> ModelTurn:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            # Opus 5.5 always thinks (adaptively). Effort sets how hard. Its default is
            # "medium"; set it explicitly so a default change never surprises us.
            output_config={"effort": self.effort},
            # If a safety classifier declines the request, the API retries it on a
            # fallback model inside the same call instead of failing the run.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        tool_calls = [ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"]
        text = "".join(b.text for b in response.content if b.type == "text")
        return ModelTurn(
            stop_reason=response.stop_reason,
            # Keep every block (including thinking blocks) exactly as returned.
            # The API needs them back unchanged on the next request.
            content=response.content,
            text=text,
            tool_calls=tool_calls,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


class ScriptedModel:
    """Fake model for tests. Each script step is a list of ("text", str) or
    ("tool", name, args) items, returned in order, one step per call."""

    def __init__(self, script: list[list[tuple]]) -> None:
        self.script = list(script)
        self.calls: list[dict] = []  # what the agent sent, for assertions

    def create(self, system: str, messages: list, tools: list[dict]) -> ModelTurn:
        self.calls.append({"system": system, "messages": list(messages), "tools": tools})
        step = self.script.pop(0) if self.script else [("text", "Done.")]
        content, tool_calls, text = [], [], ""
        for i, item in enumerate(step):
            if item[0] == "text":
                content.append({"type": "text", "text": item[1]})
                text += item[1]
            else:
                call_id = f"toolu_{len(self.calls)}_{i}"
                content.append({"type": "tool_use", "id": call_id, "name": item[1], "input": item[2]})
                tool_calls.append(ToolCall(call_id, item[1], item[2]))
        return ModelTurn(stop_reason="tool_use" if tool_calls else "end_turn",
                         content=content, text=text, tool_calls=tool_calls, model="scripted")
