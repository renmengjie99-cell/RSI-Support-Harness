"""Offline RSI Closed-Loop Support Harness demo using the deterministic DemoLLM.

Run from the repository root:
    python scripts/demo.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("CS_WEB_DEMO", "1")
os.environ.setdefault("CS_KB_BACKEND", "keyword")
_TMP = Path(tempfile.mkdtemp(prefix="rsi-clsh-demo-"))
_WORK_DATA = _TMP / "data"
shutil.copytree(ROOT / "data" / "mock", _WORK_DATA)
os.environ["CS_DATA_DIR"] = str(_WORK_DATA)
os.environ.setdefault("CS_CONFIRM_DB", str(_TMP / "pending_confirmation.db"))
os.environ.setdefault("CS_IDEMPOTENCY_DB", str(_TMP / "message_idempotency.db"))
os.environ.setdefault("CS_AUDIT", "off")

from rsi_support_harness.interfaces.api import make_service  # noqa: E402


def main() -> None:
    service = make_service("C001", "demo-session")
    messages = [
        "我要退款",
        "耳机签收后七天可以退货吗？",
        "我要投诉物流太慢",
    ]
    for text in messages:
        print(f"用户：{text}")
        result = service.ask_with_meta(text)
        print(f"客服：{result.get('reply', '')}")
        citations = result.get("citations") or []
        if citations:
            print("引用：", ", ".join(c.get("chunk_id", "") for c in citations))
        keys = [k for k in ("pending_confirmation", "handoff") if k in result]
        if keys:
            print("状态：", {k: result[k] for k in keys})
        if result.get("pending_confirmation"):
            confirmed = service.confirm_pending()
            print("确认结果：", confirmed)
        print("-" * 60)


if __name__ == "__main__":
    main()
