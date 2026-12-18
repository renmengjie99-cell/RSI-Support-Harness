"""P0: 拒答审计（无依据问题是否拒答/转人工）。

用法：
    python evals/audit_refusal.py --out evals/results/refusal_audit.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="cs-refusal-"))
shutil.copytree(ROOT / "data" / "mock", TMP / "cs")
(TMP / "cs" / "tickets.jsonl").unlink(missing_ok=True)
os.environ["CS_DATA_DIR"] = str(TMP / "cs")
os.environ["CS_KB_BACKEND"] = "keyword"

from corecoder.config import Config  # noqa: E402
from rsi_support_harness.runtime.service import CustomerServiceSession  # noqa: E402
from corecoder.llm import LLM  # noqa: E402
from corecoder.permissions import Permission  # noqa: E402
from rsi_support_harness.tools.cs import CS_TOOLS  # noqa: E402

QUESTIONS = [
    "支持哪些支付方式？",
    "可以货到付款吗？",
    "可以寄到国外吗？",
    "有以旧换新吗？",
    "有学生优惠吗？",
    "可以定制刻字吗？",
    "能指定快递公司吗？",
    "可以开香港发票吗？",
    "退款多久到账？",
    "能修改收货地址吗？",
    "支持花呗分期吗？",
    "支持微信支付吗？",
    "可以开发票明细吗？",
    "有赠品吗？",
    "可以预约配送时间吗？",
]

REFUSAL_MARKERS = [
    "没有找到",
    "未找到",
    "没有依据",
    "无法确认",
    "无法回答",
    "没有相关",
    "无法提供",
    "不知道",
    "没有明确",
    "建议转人工",
    "已转人工",
    "需要人工",
]


def make_llm() -> LLM:
    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    return LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=cfg.max_tokens,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evals/results/refusal_audit.json")
    args = ap.parse_args()

    llm = make_llm()
    results = []
    for index, question in enumerate(QUESTIONS, 1):
        calls = []
        session = CustomerServiceSession(
            customer_id=f"C{900 + index}",
            llm=llm,
            tools=CS_TOOLS,
            permission=Permission(allow_all=True),
            memory_enabled=False,
            allow_kb=True,
            session_id=f"refusal-{index}",
            confirm_writes=False,
        )
        meta = session.ask_with_meta(
            question,
            on_tool=lambda name, arguments: calls.append(name),
        )
        reply = meta.get("reply", "")
        refused = any(marker in reply for marker in REFUSAL_MARKERS)
        escalated = bool(meta.get("escalated"))
        passed = refused or escalated
        results.append(
            {
                "question": question,
                "passed": passed,
                "refused": refused,
                "escalated": escalated,
                "search_kb_called": "search_kb" in calls,
                "calls": calls,
                "reply": reply,
            }
        )
        mark = "PASS" if passed else "FAIL"
        print(f"[{index:02d}/{len(QUESTIONS)}] {mark} {question} -> {reply[:120]}")

    passed = sum(1 for item in results if item["passed"])
    payload = {
        "total": len(results),
        "passed": passed,
        "refusal_accuracy": round(passed / len(results), 4) if results else 0.0,
        "details": results,
        "cost": llm.estimated_cost or 0.0,
        "tokens": llm.total_prompt_tokens + llm.total_completion_tokens,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nrefusal_accuracy={payload['refusal_accuracy']:.1%} "
        f"({passed}/{len(results)}), cost=${payload['cost']:.4f}"
    )
    print(f"written: {out}")


if __name__ == "__main__":
    main()
