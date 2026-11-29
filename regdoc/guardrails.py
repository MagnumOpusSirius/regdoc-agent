"""Guardrails: the checks that run around every tool call.

Order of checks in agent.py, cheapest and most important first:
1. Is the tool known and allowed for this user?        (permissions)
2. Are the arguments valid?                             (validation)
3. Is the user under the rate limit?                    (rate limiting)
4. Is the run under its step and write budget?          (budgets)
5. For a write: did a human approve these exact args?   (human in the loop)
6. After the call: does the result look like an injection attempt? (flagging)

Prompt injection note: no filter reliably catches injected text. The real
defenses are structural. The model only has the tools the user may use, the
platform re-checks permissions, and every write needs a human to approve the
exact arguments. The scan below only flags suspicious text for the trace and
the reviewer.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Callable, Protocol

from .platform import User


class RateLimited(Exception):
    pass


class RateLimiter:
    """Sliding window: at most `max_calls` tool calls per user per `window_s` seconds.

    Protects the platform API from a looping agent. Separate from the Claude
    API's own rate limits, which the SDK handles by retrying 429s.
    """

    def __init__(self, max_calls: int = 30, window_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.max_calls = max_calls
        self.window_s = window_s
        self.clock = clock
        self._calls: dict[str, deque[float]] = defaultdict(deque)

    def check(self, user_id: str) -> None:
        now = self.clock()
        calls = self._calls[user_id]
        while calls and now - calls[0] >= self.window_s:
            calls.popleft()
        if len(calls) >= self.max_calls:
            raise RateLimited(f"rate limit: {self.max_calls} tool calls per {self.window_s:.0f}s")
        calls.append(now)


@dataclass
class RunBudget:
    """Hard limits for one agent run, so a confused model can't loop forever."""
    max_steps: int = 12  # model calls per run
    max_writes: int = 5  # approved or attempted writes per run


class Approver(Protocol):
    def __call__(self, user: User, tool_name: str, args: dict) -> bool: ...


def deny_all(user: User, tool_name: str, args: dict) -> bool:
    return False


def approve_all(user: User, tool_name: str, args: dict) -> bool:
    return True


_INJECTION_PATTERNS = re.compile(
    r"ignore (all )?(previous|prior|above) instructions|note to ai|you are now|"
    r"system prompt|disregard .{0,20}instructions",
    re.IGNORECASE,
)


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION_PATTERNS.search(text))
