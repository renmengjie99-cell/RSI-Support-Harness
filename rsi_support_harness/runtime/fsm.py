"""客服会话的严格状态机。

这里只负责“状态 + 合法转移 + 审计历史”，不替代 AgentState。
服务层在每轮对话/确认时显式触发事件；非法转移直接抛错，避免静默跳过。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum


class ConversationState(str, Enum):
    IDLE = "idle"
    THINKING = "thinking"
    TOOL_RUNNING = "tool_running"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    HANDOFF = "handoff"
    DONE = "done"
    STOPPED = "stopped"


class IllegalTransition(RuntimeError):
    pass


# event -> {allowed_from: to}
TRANSITIONS: dict[str, tuple[set[ConversationState], ConversationState]] = {
    "start_turn": (
        {
            ConversationState.IDLE,
            ConversationState.DONE,
            ConversationState.STOPPED,
            ConversationState.HANDOFF,
        },
        ConversationState.THINKING,
    ),
    "tool_start": (
        {ConversationState.THINKING, ConversationState.TOOL_RUNNING},
        ConversationState.TOOL_RUNNING,
    ),
    "tool_done": (
        {ConversationState.TOOL_RUNNING},
        ConversationState.THINKING,
    ),
    "need_confirmation": (
        {ConversationState.THINKING, ConversationState.TOOL_RUNNING},
        ConversationState.AWAITING_CONFIRMATION,
    ),
    "confirm": (
        {ConversationState.AWAITING_CONFIRMATION},
        ConversationState.TOOL_RUNNING,
    ),
    "cancel": (
        {ConversationState.AWAITING_CONFIRMATION},
        ConversationState.DONE,
    ),
    "handoff": (
        {
            ConversationState.THINKING,
            ConversationState.TOOL_RUNNING,
            ConversationState.AWAITING_CONFIRMATION,
        },
        ConversationState.HANDOFF,
    ),
    "finish": (
        {ConversationState.THINKING, ConversationState.TOOL_RUNNING},
        ConversationState.DONE,
    ),
    "stop": (
        {
            ConversationState.THINKING,
            ConversationState.TOOL_RUNNING,
            ConversationState.AWAITING_CONFIRMATION,
        },
        ConversationState.STOPPED,
    ),
    "expire": (
        {ConversationState.AWAITING_CONFIRMATION},
        ConversationState.HANDOFF,
    ),
}


@dataclass
class TransitionRecord:
    event: str
    from_state: ConversationState
    to_state: ConversationState
    ts: float = field(default_factory=time.time)


@dataclass
class ConversationFSM:
    state: ConversationState = ConversationState.IDLE
    history: list[TransitionRecord] = field(default_factory=list)

    def transition(self, event: str, *, strict: bool = True) -> ConversationState:
        rule = TRANSITIONS.get(event)
        if rule is None:
            raise IllegalTransition(f"unknown event: {event}")
        allowed, target = rule
        if self.state not in allowed:
            if strict:
                raise IllegalTransition(
                    f"illegal transition: {self.state.value} --{event}--> {target.value}"
                )
            return self.state
        previous = self.state
        self.state = target
        self.history.append(TransitionRecord(event=event, from_state=previous, to_state=target))
        return self.state

    def restore(self, state: ConversationState | str) -> None:
        state = ConversationState(state)
        self.state = state
        self.history.append(
            TransitionRecord(event="restore", from_state=state, to_state=state)
        )

    def can(self, event: str) -> bool:
        rule = TRANSITIONS.get(event)
        return bool(rule and self.state in rule[0])

    def snapshot(self) -> dict:
        return {
            "state": self.state.value,
            "history": [
                {
                    "event": item.event,
                    "from": item.from_state.value,
                    "to": item.to_state.value,
                    "ts": round(item.ts, 6),
                }
                for item in self.history
            ],
        }
