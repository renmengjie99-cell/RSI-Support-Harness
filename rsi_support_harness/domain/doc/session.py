"""文档 domain pack 的 Agent/Session。

复用 CoreCoder 主循环、Tool 协议、Permission、TracingLLM 和评测范式；
只替换 system prompt、工具集和输出引用格式。
"""

from __future__ import annotations

import re

from corecoder.agent import Agent
from corecoder.permissions import Permission
from .prompts import doc_system_prompt
from .store import DocStore
from .tools import (
    ExportDocTool,
    ParseDocTool,
    SearchDocTool,
    SummarizeDocTool,
    UploadDocTool,
)

_DOC_CITATION_RE = re.compile(r"\[(DOC#[A-Za-z0-9._-]+)\]")


class DocAgent(Agent):
    def __init__(self, llm, tools, **kwargs):
        super().__init__(llm=llm, tools=tools, **kwargs)
        self._system = doc_system_prompt(self.tools)


def build_doc_tools(store: DocStore):
    return [
        UploadDocTool(store),
        ParseDocTool(),
        SearchDocTool(store),
        SummarizeDocTool(store),
        ExportDocTool(store),
    ]


class DocSession:
    def __init__(
        self,
        llm,
        store: DocStore | None = None,
        tools=None,
        permission=None,
        max_rounds: int = 8,
    ):
        self.store = store or DocStore()
        self.tools = tools if tools is not None else build_doc_tools(self.store)
        self.agent = DocAgent(
            llm=llm,
            tools=self.tools,
            permission=permission or Permission(allow_all=True),
            max_rounds=max_rounds,
        )
        self.citations: list[str] = []

    def ask(self, text: str, on_token=None, on_tool=None) -> str:
        reply = self.agent.chat(text, on_token=on_token, on_tool=on_tool)
        self.citations = list(dict.fromkeys(_DOC_CITATION_RE.findall(reply or "")))
        return reply

    def ask_with_meta(self, text: str, on_token=None, on_tool=None) -> dict:
        reply = self.ask(text, on_token=on_token, on_tool=on_tool)
        return {
            "reply": reply,
            "citations": self.citations,
            "handoff": None,
            "pending_confirmation": None,
        }
