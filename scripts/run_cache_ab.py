"""缓存 A/B —— cache off vs cache on（cold/warm）。

用法：
    python scripts/run_cache_ab.py --out evals/results/cost_latency.json

指标：P50/P95、首 token、token/成功、成本/成功、缓存命中率、成功率。
默认用真实 LLM；--offline 用脚本化 LLM 做离线自测。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("CS_KB_BACKEND", "keyword")

from rsi_support_harness.cache import SemanticCache, ToolResultCache  # noqa: E402
from corecoder.config import Config  # noqa: E402
from rsi_support_harness.runtime.service import CustomerServiceSession  # noqa: E402
from corecoder.llm import LLM, LLMResponse  # noqa: E402
from corecoder.permissions import Permission  # noqa: E402
from rsi_support_harness.rag.embed import HashEmbedder  # noqa: E402
from rsi_support_harness.tools.cs import CS_TOOLS  # noqa: E402

QUERIES = [
    ("退货期限是几天？", ["7", "七"]),
    ("拆封后还能退货吗？", ["拆封", "无损坏", "完好"]),
    ("现货多久发货？", ["48"]),
    ("满多少包邮？", ["99"]),
    ("耳机主机保修多久？", ["12"]),
    ("发票几天能开出来？", ["3"]),
    ("价保多少天？", ["7", "七"]),
    ("优惠券可以叠加吗？", ["不可叠加", "不能叠加", "一张"]),
]


class ScriptedLLM:
    """离线自测：按问题返回带关键词的固定答案。"""

    model = "scripted"
    total_prompt_tokens = 0
    total_completion_tokens = 0
    estimated_cost = 0.0

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages, tools=None, on_token=None, on_reasoning=None):
        self.calls += 1
        last_user = max(
            (i for i, m in enumerate(messages) if m.get("role") == "user"),
            default=-1,
        )
        text = str(messages[last_user].get("content", "")) if last_user >= 0 else ""
        answer = "根据知识库，答案见条款。"
        for question, keywords in QUERIES:
            if question == text:
                answer = f"根据知识库：{keywords[0]} [KB#return-policy-0]"
                break
        for part in [answer]:
            if on_token:
                on_token(part)
        self.total_prompt_tokens += 100
        self.total_completion_tokens += 20
        self.estimated_cost += 0.0001
        return LLMResponse(content=answer)


def make_llm(offline: bool):
    if offline:
        return ScriptedLLM()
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


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def summarize(rows: list[dict], label: str) -> dict:
    passed = sum(1 for row in rows if row["passed"])
    latencies = [row["elapsed_ms"] for row in rows]
    first_tokens = [
        row["first_token_ms"] for row in rows if row["first_token_ms"] is not None
    ]
    tokens = sum(row["tokens"] for row in rows)
    cost = sum(row["cost"] for row in rows)
    return {
        "label": label,
        "total": len(rows),
        "passed": passed,
        "completion_rate": round(passed / len(rows), 4) if rows else 0.0,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "first_token_p50_ms": percentile(first_tokens, 50),
        "first_token_p95_ms": percentile(first_tokens, 95),
        "total_tokens": tokens,
        "total_cost": round(cost, 6),
        "avg_tokens_per_success": round(tokens / passed, 1) if passed else 0.0,
        "avg_cost_per_success": round(cost / passed, 6) if passed else 0.0,
        "cache_hits": sum(1 for row in rows if row["cache_hit"]),
        "cache_hit_rate": round(
            sum(1 for row in rows if row["cache_hit"]) / len(rows), 4
        ) if rows else 0.0,
    }


def run_pass(
    llm,
    label: str,
    semantic_cache=None,
    tool_cache=None,
    customer_id: str = "C930",
) -> list[dict]:
    rows = []
    for index, (question, keywords) in enumerate(QUERIES, 1):
        session = CustomerServiceSession(
            customer_id=f"{customer_id}-{index}",
            llm=llm,
            tools=CS_TOOLS,
            permission=Permission(allow_all=True),
            memory_enabled=False,
            allow_kb=True,
            session_id=f"{label}-{index}",
            semantic_cache=semantic_cache,
            tool_cache=tool_cache,
        )
        meta = session.ask_with_meta(question)
        reply = meta.get("reply", "")
        rows.append(
            {
                "question": question,
                "passed": any(keyword in reply for keyword in keywords),
                "reply": reply,
                "elapsed_ms": meta.get("elapsed_ms", 0.0),
                "first_token_ms": meta.get("first_token_ms"),
                "tokens": meta.get("usage", {}).get("prompt_tokens", 0)
                + meta.get("usage", {}).get("completion_tokens", 0),
                "cost": meta.get("usage", {}).get("cost", 0.0),
                "cache_hit": bool(meta.get("cache_hit")),
                "escalated": bool(meta.get("escalated")),
                "pending_confirmation": bool(meta.get("pending_confirmation")),
            }
        )
        print(
            f"  [{label}] {index}/{len(QUERIES)} "
            f"{'PASS' if rows[-1]['passed'] else 'FAIL'} "
            f"cache={rows[-1]['cache_hit']} {rows[-1]['elapsed_ms']:.0f}ms"
        )
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evals/results/cost_latency.json")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    llm = make_llm(args.offline)
    shared_cache = SemanticCache(embedder=HashEmbedder(), threshold=0.9)
    shared_tool_cache = ToolResultCache(ttl_s=60)

    print("== cache off ==")
    off_rows = run_pass(llm, "off")

    print("== cache on / cold ==")
    shared_cache.clear()
    shared_tool_cache.clear()
    cold_rows = run_pass(
        llm,
        "on-cold",
        semantic_cache=shared_cache,
        tool_cache=shared_tool_cache,
    )

    print("== cache on / warm ==")
    warm_rows = run_pass(
        llm,
        "on-warm",
        semantic_cache=shared_cache,
        tool_cache=shared_tool_cache,
    )

    result = {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "offline": bool(args.offline),
        "model": getattr(llm, "model", "unknown"),
        "queries": len(QUERIES),
        "requests_per_pass": len(off_rows),
        "cache_off": summarize(off_rows, "cache_off"),
        "cache_on_cold": summarize(cold_rows, "cache_on_cold"),
        "cache_on_warm": summarize(warm_rows, "cache_on_warm"),
        "semantic_cache": shared_cache.stats(),
        "tool_cache": shared_tool_cache.stats(),
        "success_not_dropped": (
            summarize(cold_rows, "cold")["completion_rate"]
            >= summarize(off_rows, "off")["completion_rate"] - 0.05
        ),
        "details": {
            "off": off_rows,
            "on_cold": cold_rows,
            "on_warm": warm_rows,
        },
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "details"}, ensure_ascii=False, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
