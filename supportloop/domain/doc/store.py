"""文档 pack 的存储：复用 LocalVectorStore，使用独立 DB 和 DOC# 前缀。"""

from __future__ import annotations

import json
from pathlib import Path

from ...rag.store import LocalVectorStore

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = ROOT / "data" / "doc" / "doc.db"
DEFAULT_UPLOAD_DIR = ROOT / "data" / "doc" / "uploads"
DEFAULT_EXPORT_DIR = ROOT / "data" / "doc" / "exports"


def parse_file(path: str | Path) -> str:
    """解析 PDF/DOCX/MD/TXT 为纯文本。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)
    return path.read_text(encoding="utf-8", errors="replace")


class DocStore:
    def __init__(
        self,
        db_path: str | Path | None = None,
        upload_dir: str | Path | None = None,
        export_dir: str | Path | None = None,
    ):
        self.path = Path(db_path or DEFAULT_DB)
        self.upload_dir = Path(upload_dir or DEFAULT_UPLOAD_DIR)
        self.export_dir = Path(export_dir or DEFAULT_EXPORT_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        self.store = LocalVectorStore(self.path)

    def add_text(
        self,
        doc_id: str,
        title: str,
        text: str,
        source: str = "",
        effective_date: str = "",
    ) -> int:
        return self.store.add_document(
            doc_id=doc_id,
            title=title,
            text=text,
            source=source,
            effective_date=effective_date,
        )

    def add_file(
        self,
        path: str | Path,
        doc_id: str | None = None,
        title: str | None = None,
    ) -> dict:
        path = Path(path)
        text = parse_file(path)
        if not text.strip():
            raise ValueError(f"文档没有可解析文本：{path}")
        doc_id = doc_id or path.stem
        title = title or path.stem
        chunks = self.add_text(doc_id, title, text, source=str(path))
        return {
            "doc_id": doc_id,
            "title": title,
            "chunks": chunks,
            "chars": len(text),
            "source": str(path),
        }

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        hits = self.store.search_text(query, top_k=max(1, top_k))
        for hit in hits:
            hit["chunk_id"] = hit["chunk_id"].replace("KB#", "DOC#", 1)
        return hits

    def document_text(self, doc_id: str) -> str:
        rows = self.store.document_chunks(doc_id)
        return "\n".join(row["text"] for row in rows)

    def list_documents(self) -> list[dict]:
        return [dict(row) for row in self.store.list_documents()]

    def summary(self, doc_id: str, max_chars: int = 500) -> str:
        return self.document_text(doc_id).strip()[:max_chars]

    def export(self, doc_id: str, fmt: str = "md") -> str:
        text = self.document_text(doc_id)
        if not text:
            raise ValueError(f"文档不存在：{doc_id}")
        target = self.export_dir / f"{doc_id}.{fmt or 'md'}"
        target.write_text(text + "\n", encoding="utf-8")
        return str(target)

    def to_json(self, payload) -> str:
        return json.dumps(payload, ensure_ascii=False)
