"""打印公开数据后台下载状态（可随时运行）。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = Path(r"D:/work/public_data_download.log")
RAW = ROOT / "public_data" / "raw"


def main() -> None:
    if not LOG.exists():
        print(f"log not found: {LOG}")
        return
    data = LOG.read_text(encoding="utf-8", errors="replace")
    parts = [line.strip() for line in re.split(r"[\r\n]+", data) if line.strip()]

    print("== markers ==")
    for line in parts:
        if line.startswith(("[start]", "[download]", "[ok]", "[fail]", "[bfcl]", "[skip]", "[done]")):
            print(line)

    print("\n== last progress ==")
    for line in parts[-5:]:
        print(line[:220])

    print("\n== tar files ==")
    for path in sorted(RAW.glob("*.tar.gz")):
        size = path.stat().st_size / 1024 / 1024
        print(f"{path.name}: {size:.1f} MiB")

    print("\n== extracted ==")
    for name in ("agentdojo", "safetybench", "dureader", "bfcl"):
        path = RAW / name
        if not path.exists():
            print(f"{name}: missing")
            continue
        files = sum(1 for item in path.rglob("*") if item.is_file())
        size = sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
        print(f"{name}: {files} files, {size / 1024 / 1024:.1f} MiB")


if __name__ == "__main__":
    main()
