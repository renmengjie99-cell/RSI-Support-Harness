"""Candidate DAG archive for RSI-lite (append-only JSONL).

CLI:
  python rsi_support_harness/evolve/meta_skill/scripts/archive.py --archive rsi_support_harness/evolve/archive.jsonl --list
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def append_entry(path: str | Path, entry: dict) -> dict:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **entry,
    }
    if "sha256" not in record:
        payload = {k: v for k, v in record.items() if k not in ("ts",)}
        record["sha256"] = sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def load_entries(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def select_parent(path: str | Path, default_parent: str = "seed") -> str:
    """Select best accepted candidate as parent; deterministic fallback."""
    entries = [e for e in load_entries(path) if e.get("kind") == "candidate" and e.get("gate_accepted")]
    if not entries:
        return default_parent
    entries.sort(key=lambda e: (-int(e.get("after_passed", 0)), -int(e.get("gain", 0)), e.get("candidate_id", "")))
    return str(entries[0].get("candidate_id") or default_parent)


def list_archive(path: str | Path) -> dict:
    entries = load_entries(path)
    candidates = [e for e in entries if e.get("kind") == "candidate"]
    return {
        "archive": str(path),
        "entries": len(entries),
        "candidates": len(candidates),
        "accepted": sum(1 for e in candidates if e.get("gate_accepted")),
        "best_candidate": select_parent(path),
        "candidate_ids": [e.get("candidate_id") for e in candidates],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", default="rsi_support_harness/evolve/archive.jsonl")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list:
        print(json.dumps(list_archive(args.archive), ensure_ascii=False, indent=2))
        return
    ap.error("use --list (archive is append-only via meta_evolve.py)")


if __name__ == "__main__":
    main()
