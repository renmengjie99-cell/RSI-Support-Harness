"""Check that a regulations config still matches query/code files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "configs" / "regulations_hybrid_v8.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument(
        "--require-frozen",
        action="store_true",
        help="test 前使用：要求 status=frozen_before_test",
    )
    args = ap.parse_args()
    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = (ROOT / config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    checks = [
        (ROOT / config["data"]["query_file"], config["data"]["query_file_sha256"]),
        (
            ROOT / config["code"]["regulations_smoke"],
            config["code"]["regulations_smoke_sha256"],
        ),
    ]
    failed = False
    for path, expected in checks:
        actual = sha256(path)
        ok = actual == expected
        print(f"{'OK' if ok else 'MISMATCH'} {path.relative_to(ROOT)}")
        print(f"  expected={expected}")
        print(f"  actual  ={actual}")
        failed |= not ok

    status = config.get("status")
    if args.require_frozen and status != "frozen_before_test":
        print(f"FAIL status={status!r}，test 前必须是 frozen_before_test")
        failed = True
    else:
        print(f"status={status!r}")

    if failed:
        raise SystemExit("冻结校验失败：先确认改动，再重新生成 test 集")
    print(f"config OK: {config_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
