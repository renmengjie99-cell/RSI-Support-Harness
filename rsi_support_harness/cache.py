"""语义缓存 + 工具结果缓存。

原则：
- 语义缓存 key 必须带 customer_id + 知识/护栏版本，避免跨客户泄漏和旧政策；
- 只缓存无状态政策问答；转人工/确认/写操作不缓存；
- 工具缓存只缓存 read_only 且 side_effect=False 的工具，TTL 很短。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .rag.embed import cosine, get_embedder


def knowledge_version() -> str:
    """KB + active guard + prompt/KB backend 的版本指纹。"""
    digest = hashlib.sha256()
    data_dir = Path(os.getenv("CS_DATA_DIR", "data/mock"))
    sources = [
        (data_dir / "kb", "*.md"),
        (Path(os.getenv("CS_GUARDS_DIR", "rsi_support_harness/guards/active")), "*.yaml"),
    ]
    for directory, pattern in sources:
        if not directory.exists():
            continue
        for path in sorted(directory.glob(pattern)):
            digest.update(path.name.encode("utf-8"))
            try:
                digest.update(path.read_bytes())
            except OSError:
                pass
    digest.update(os.getenv("CS_PROMPT_VERSION", "cs-v1").encode("utf-8"))
    digest.update(os.getenv("CS_KB_BACKEND", "vector").encode("utf-8"))
    return digest.hexdigest()[:16]


def _normalize_text(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _args_key(arguments) -> str:
    return json.dumps(arguments or {}, ensure_ascii=False, sort_keys=True, default=str)


@dataclass
class SemanticEntry:
    customer_id: str
    version: str
    embedding: list[float]
    meta: dict
    created_at: float = field(default_factory=time.time)


class SemanticCache:
    def __init__(
        self,
        embedder=None,
        threshold: float = 0.95,
        ttl_s: float = 1800.0,
        max_entries: int = 256,
    ):
        self.embedder = embedder or get_embedder()
        self.threshold = threshold
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.entries: list[SemanticEntry] = []
        self.hits = 0
        self.misses = 0
        self._lock = threading.Lock()

    def _cleanup(self, now: float) -> None:
        self.entries = [
            entry for entry in self.entries if now - entry.created_at <= self.ttl_s
        ]

    def get(self, customer_id: str, version: str, text: str) -> dict | None:
        normalized = _normalize_text(text)
        if not normalized:
            self.misses += 1
            return None

        query_vec = self.embedder.embed([normalized])[0]
        now = time.time()
        with self._lock:
            self._cleanup(now)
            best: SemanticEntry | None = None
            best_score = -1.0
            for entry in self.entries:
                if entry.customer_id != customer_id or entry.version != version:
                    continue
                score = cosine(query_vec, entry.embedding)
                if score > best_score:
                    best_score = score
                    best = entry
            if best is not None and best_score >= self.threshold:
                self.hits += 1
                meta = copy.deepcopy(best.meta)
                meta["cache_hit"] = True
                return meta
            self.misses += 1
            return None

    def put(
        self,
        customer_id: str,
        version: str,
        text: str,
        meta: dict,
    ) -> None:
        normalized = _normalize_text(text)
        if not normalized:
            return
        embedding = self.embedder.embed([normalized])[0]
        entry = SemanticEntry(
            customer_id=customer_id,
            version=version,
            embedding=embedding,
            meta=copy.deepcopy(meta),
        )
        with self._lock:
            self._cleanup(time.time())
            self.entries.append(entry)
            if len(self.entries) > self.max_entries:
                self.entries = self.entries[-self.max_entries :]

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 4) if total else 0.0,
            "size": len(self.entries),
        }

    def clear(self) -> None:
        with self._lock:
            self.entries.clear()
            self.hits = 0
            self.misses = 0


@dataclass
class ToolEntry:
    value: str
    created_at: float = field(default_factory=time.time)


class ToolResultCache:
    def __init__(self, ttl_s: float = 60.0, max_entries: int = 256):
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.entries: dict[tuple[str, str, str], ToolEntry] = {}
        self.hits = 0
        self.misses = 0
        self._lock = threading.Lock()

    def _key(self, customer_id: str, tool_name: str, arguments) -> tuple[str, str, str]:
        return (str(customer_id), str(tool_name), _args_key(arguments))

    def get(self, customer_id: str, tool_name: str, arguments) -> str | None:
        key = self._key(customer_id, tool_name, arguments)
        now = time.time()
        with self._lock:
            entry = self.entries.get(key)
            if entry is None or now - entry.created_at > self.ttl_s:
                if entry is not None:
                    self.entries.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return entry.value

    def put(self, customer_id: str, tool_name: str, arguments, value: str) -> None:
        key = self._key(customer_id, tool_name, arguments)
        with self._lock:
            self.entries[key] = ToolEntry(value=str(value))
            if len(self.entries) > self.max_entries:
                oldest = sorted(
                    self.entries.items(), key=lambda item: item[1].created_at
                )[: len(self.entries) - self.max_entries]
                for old_key, _ in oldest:
                    self.entries.pop(old_key, None)

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 4) if total else 0.0,
            "size": len(self.entries),
        }

    def clear(self) -> None:
        with self._lock:
            self.entries.clear()
            self.hits = 0
            self.misses = 0
