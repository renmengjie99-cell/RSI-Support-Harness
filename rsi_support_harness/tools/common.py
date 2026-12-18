"""Shared helpers for customer-service tools."""

import json
import os
from pathlib import Path


DATA_DIR = Path(
    os.getenv("CS_DATA_DIR", Path(__file__).resolve().parents[2] / "data" / "mock")
)


def _read_json(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _front_matter(text: str) -> tuple[dict, str]:
    """拆出 KB 的 front matter 和正文。"""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) != 3:
        return {}, text
    meta = {}
    for line in parts[1].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, parts[2].lstrip("\n")


def _keyword_hits(query: str, top_k: int) -> list[dict]:
    kb_dir = DATA_DIR / "kb"
    if not kb_dir.exists():
        return []

    qchars = {ch for ch in query if not ch.isspace()}
    scored = []
    for md in sorted(kb_dir.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        meta, body = _front_matter(text)
        title = meta.get("title", md.stem)
        score = len(qchars & set(body))
        if title:
            score += 2 * len(qchars & set(title))
        if score:
            scored.append((score, md.stem, title, body, meta))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            "chunk_id": f"KB#{doc_id}-0",
            "text": body[:600],
            "score": score,
            "source": meta.get("source", ""),
            "effective_date": meta.get("effective_date", ""),
        }
        for score, doc_id, title, body, meta in scored[:top_k]
    ]


