"""Read-only boundary SHA256 checker for RSI-lite (Stage B/C/D).

Usage:
  python scripts/rsi_hash_check.py --write   # create baseline manifest
  python scripts/rsi_hash_check.py --check   # verify no boundary file changed
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN_Q = ROOT / "evals" / "rsi" / "q_frozen_v1.json"
HASH_MANIFEST = ROOT / "evals" / "rsi" / "rsi_readonly_hashes.json"

EXTRA_BOUNDARY = [
    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/tasks.json",
    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/policy.md",
    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/db.json",
    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/split_tasks.json",
    "evals/results/post_final/rsi_lite/retail_runs/pool_v2_best/tau2_native_results.json",
    "evals/results/post_final/rsi_lite/retail_runs/pool_v2_seed_generic/tau2_native_results.json",
    "evals/results/post_final/rsi_lite/retail_runs/pool_v2_seed_empty/tau2_native_results.json",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def boundary_paths() -> list[str]:
    frozen = json.loads(FROZEN_Q.read_text(encoding="utf-8"))
    paths = list(frozen.get("readonly_boundary") or [])
    for p in EXTRA_BOUNDARY:
        if p not in paths:
            paths.append(p)
    return sorted(dict.fromkeys(paths))


def compute_hashes() -> dict:
    out = {}
    missing = []
    for rel in boundary_paths():
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            continue
        out[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    return {"files": out, "missing": missing}


def git_commit() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if not args.write and not args.check:
        ap.error("use --write or --check")
    current = compute_hashes()
    if current["missing"]:
        print(json.dumps({"error": "missing boundary files", "missing": current["missing"]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    if args.write:
        manifest = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "git_commit": git_commit(),
            "frozen_q": str(FROZEN_Q.relative_to(ROOT)),
            "files": current["files"],
        }
        HASH_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"written": str(HASH_MANIFEST.relative_to(ROOT)), "files": len(current["files"]), "git_commit": manifest["git_commit"]}, ensure_ascii=False, indent=2))
        return
    stored = json.loads(HASH_MANIFEST.read_text(encoding="utf-8"))
    mismatches = []
    for rel, info in stored.get("files", {}).items():
        now = current["files"].get(rel)
        if now is None:
            mismatches.append({"path": rel, "reason": "missing_now"})
        elif now["sha256"] != info.get("sha256"):
            mismatches.append({"path": rel, "reason": "changed", "expected": info.get("sha256"), "actual": now["sha256"]})
    extra = sorted(set(current["files"]) - set(stored.get("files", {})))
    result = {
        "ok": not mismatches,
        "checked_files": len(stored.get("files", {})),
        "mismatches": mismatches,
        "extra_now_unlisted": extra,
        "manifest_generated_at": stored.get("generated_at"),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
