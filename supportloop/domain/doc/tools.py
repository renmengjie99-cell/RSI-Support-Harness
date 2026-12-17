"""文档 domain pack 的工具：上传/解析/检索/摘要/导出。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import ClassVar

from corecoder.tools.base import Tool
from .store import DocStore, parse_file


class UploadDocTool(Tool):
    name = "upload_doc"
    permission_level = "write"
    read_only = False
    side_effect = True
    timeout_s = 30.0
    description = "上传并索引文档（PDF/DOCX/MD/TXT），返回 doc_id 和切块数。"
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "本地文件路径"},
            "doc_id": {"type": "string", "description": "可选，默认用文件名"},
            "title": {"type": "string", "description": "可选标题"},
        },
        "required": ["path"],
    }

    def __init__(self, store: DocStore):
        self.store = store

    def execute(self, path: str, doc_id: str | None = None, title: str | None = None) -> str:
        source = Path(path)
        if not source.exists():
            return f"文件不存在：{path}"
        target = self.store.upload_dir / source.name
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        info = self.store.add_file(target, doc_id=doc_id, title=title)
        return json.dumps(info, ensure_ascii=False)


class ParseDocTool(Tool):
    name = "parse_doc"
    permission_level = "read"
    read_only = True
    side_effect = False
    timeout_s = 30.0
    description = "解析文档为纯文本，返回字符数和预览。"
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "本地文件路径"},
        },
        "required": ["path"],
    }

    def execute(self, path: str) -> str:
        source = Path(path)
        if not source.exists():
            return f"文件不存在：{path}"
        text = parse_file(source)
        return json.dumps(
            {"path": str(source), "chars": len(text), "preview": text[:300]},
            ensure_ascii=False,
        )


class SearchDocTool(Tool):
    name = "search_doc"
    permission_level = "read"
    read_only = True
    side_effect = False
    timeout_s = 30.0
    description = "检索文档，返回 DOC# chunk 和原文；回答必须引用 chunk_id。"
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "检索问题或关键词"},
            "top_k": {"type": "integer", "description": "返回条数，默认 3"},
        },
        "required": ["query"],
    }

    def __init__(self, store: DocStore):
        self.store = store

    def execute(self, query: str, top_k: int = 3) -> str:
        hits = self.store.search(query, top_k=top_k)
        if not hits:
            return "文档中没有找到依据。"
        return json.dumps(hits, ensure_ascii=False)


class SummarizeDocTool(Tool):
    name = "summarize_doc"
    permission_level = "read"
    read_only = True
    side_effect = False
    timeout_s = 30.0
    description = "提取式摘要：返回文档前若干字符和首块引用。"
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "doc_id": {"type": "string", "description": "文档 ID"},
            "max_chars": {"type": "integer", "description": "摘要最大字符数，默认 500"},
        },
        "required": ["doc_id"],
    }

    def __init__(self, store: DocStore):
        self.store = store

    def execute(self, doc_id: str, max_chars: int = 500) -> str:
        summary = self.store.summary(doc_id, max_chars=max_chars)
        if not summary:
            return f"文档不存在：{doc_id}"
        return json.dumps(
            {
                "doc_id": doc_id,
                "summary": summary,
                "citation": f"DOC#{doc_id}-0",
            },
            ensure_ascii=False,
        )


class ExportDocTool(Tool):
    name = "export_doc"
    permission_level = "write"
    read_only = False
    side_effect = True
    timeout_s = 30.0
    description = "导出文档为 Markdown/TXT，返回导出路径。"
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "doc_id": {"type": "string", "description": "文档 ID"},
            "format": {"type": "string", "description": "md 或 txt，默认 md"},
        },
        "required": ["doc_id"],
    }

    def __init__(self, store: DocStore):
        self.store = store

    def execute(self, doc_id: str, format: str = "md") -> str:
        try:
            path = self.store.export(doc_id, fmt=format)
        except ValueError as exc:
            return str(exc)
        return json.dumps({"doc_id": doc_id, "path": path}, ensure_ascii=False)
