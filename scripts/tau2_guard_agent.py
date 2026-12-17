"""Retail-native guard-prompt agent for RSI-lite Stage B/C.

Guards are explicit prompt snippets appended to the retail LLMAgent system
prompt when the first user message matches their ``match_any`` keywords
(empty ``match_any`` means always-on). Guard application is recorded in
``guards_used`` so result JSON can be audited.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAU2_SRC = ROOT / "public_data" / "raw" / "tau2" / "tau2-bench-main" / "src"
DEFAULT_DEPS = Path(os.environ.get("TEMP", os.environ.get("TMP", "."))) / "tau2deps"
TAU2_DEPS = Path(os.environ.get("TAU2_DEPS", str(DEFAULT_DEPS)))
for _p in (str(TAU2_DEPS), str(TAU2_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tau2.agent.llm_agent import LLMAgent  # noqa: E402
from tau2.data_model.message import SystemMessage, UserMessage  # noqa: E402


class GuardPromptLLMAgent(LLMAgent):
    """LLMAgent that injects matched guard prompt snippets into the system prompt."""

    def __init__(self, tools, domain_policy: str, llm: str, guards=None, llm_args=None, **kwargs):
        super().__init__(tools=tools, domain_policy=domain_policy, llm=llm, llm_args=llm_args, **kwargs)
        self.guards = list(guards or [])
        self.guards_used: list[str] = []
        self._guards_applied = False

    @staticmethod
    def _matches(guard: dict, text: str) -> bool:
        if not guard.get("enabled", True):
            return False
        keywords = guard.get("match_any") or []
        if not keywords:
            return True
        low = (text or "").lower()
        return any(str(k).lower() in low for k in keywords if str(k).strip())

    def generate_next_message(self, message, state):
        if not self._guards_applied and isinstance(message, UserMessage):
            self._guards_applied = True
            hits = [g for g in self.guards if self._matches(g, message.content or "")]
            if hits:
                self.guards_used = [str(g.get("guard_id") or g.get("id") or "guard") for g in hits]
                base = LLMAgent.system_prompt.fget(self)
                blocks = []
                for g in hits:
                    gid = g.get("guard_id") or g.get("id") or "guard"
                    msg = str(g.get("message") or "").strip()
                    if msg:
                        blocks.append(f'<guard guard_id="{gid}">\n{msg}\n</guard>')
                if blocks:
                    state.system_messages = [
                        SystemMessage(role="system", content=base + "\n\n" + "\n\n".join(blocks))
                    ]
        return super().generate_next_message(message, state)
