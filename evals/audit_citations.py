"""P0: 引用保真审计（LLM judge）。

从已有结果 JSON 里抽带 [KB#...] 的回答，按 chunk_id 找回 KB 原文，
让独立 judge 判断“引用是否支持回答中的关键结论”。

用法：
    python evals/audit_citations.py \
      --result evals/results/B5_guards_c3_active.json \
               evals/results/B4_after_e2_isolated_rep2.json \
      --max-cases 40 \
      --out evals/results/citation_audit_40.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402
from rsi_support_harness.rag.store import chunk_text  # noqa: E402

DATA_DIR = Path(os.getenv("CS_DATA_DIR", ROOT / "data" / "mock"))
CITATION_RE = re.compile(r"\[(KB#[A-Za-z0-9._-]+)\]")


def load_details(path: str) -> list[dict]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    report = payload.get("memory_on") or payload.get("memory_off") or next(
        value for key, value in payload.items() if key != "meta"
    )
    return report["details"]


def citation_evidence(chunk_id: str) -> str:
    body = chunk_id[len("KB#") :]
    doc_id, _, index_text = body.rpartition("-")
    if not doc_id:
        return ""
    path = DATA_DIR / "kb" / f"{doc_id}.md"
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    chunks = chunk_text(text, size=400, overlap=50)
    try:
        index = int(index_text)
    except ValueError:
        return text[:600]
    if 0 <= index < len(chunks):
        return chunks[index]
    return text[:600]


def make_llm() -> LLM:
    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    return LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=300,
    )


def judge(llm: LLM, answer: str, chunk_id: str, evidence: str) -> dict:
    prompt = (
        "你是客服引用审计员。判断“引用证据”是否支持“回答”中至少一个具体结论或事实陈述（不要求一定是最核心的总结论；只做泛泛背景/推荐、不作为任何陈述依据的引用仍算不支持）。\n"
        "只输出 JSON：{\"supported\": true/false, \"reason\": \"一句话\"}\n\n"
        f"回答：{answer[:1200]}\n\n"
        f"引用：{chunk_id}\n\n"
        f"证据：{evidence[:1200]}"
    )
    response = llm.chat([{"role": "user", "content": prompt}])
    content = (response.content or "").strip()
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        return {"supported": False, "reason": f"judge 输出无法解析：{content[:120]}"}
    try:
        payload = json.loads(match.group(0))
    except ValueError:
        return {"supported": False, "reason": f"judge JSON 解析失败：{content[:120]}"}
    return {
        "supported": bool(payload.get("supported")),
        "reason": str(payload.get("reason", ""))[:200],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", nargs="+", required=True)
    ap.add_argument("--max-cases", type=int, default=20)
    ap.add_argument("--out", default="evals/results/citation_audit.json")
    args = ap.parse_args()

    cases = []
    seen = set()
    for result_path in args.result:
        for detail in load_details(result_path):
            answer = detail.get("replies", [""])[-1] if detail.get("replies") else ""
            citations = list(dict.fromkeys(CITATION_RE.findall(answer)))
            for chunk_id in citations:
                key = (detail.get("id"), chunk_id)
                if key in seen:
                    continue
                seen.add(key)
                cases.append(
                    {
                        "scenario_id": detail.get("id"),
                        "answer": answer,
                        "chunk_id": chunk_id,
                        "source_result": result_path,
                    }
                )
                if len(cases) >= args.max_cases:
                    break
            if len(cases) >= args.max_cases:
                break
        if len(cases) >= args.max_cases:
            break

    if not cases:
        raise SystemExit("没有找到带 [KB#...] 的回答")

    llm = make_llm()
    results = []
    for index, case in enumerate(cases, 1):
        evidence = citation_evidence(case["chunk_id"])
        verdict = judge(llm, case["answer"], case["chunk_id"], evidence)
        results.append(
            {
                **case,
                "evidence": evidence[:500],
                "supported": verdict["supported"],
                "reason": verdict["reason"],
            }
        )
        mark = "PASS" if verdict["supported"] else "FAIL"
        print(
            f"[{index:02d}/{len(cases)}] {case['scenario_id']} "
            f"{case['chunk_id']} {mark} {verdict['reason'][:80]}"
        )

    supported = sum(1 for item in results if item["supported"])
    payload = {
        "source": args.result,
        "total": len(results),
        "supported": supported,
        "citation_precision": round(supported / len(results), 4) if results else 0.0,
        "details": results,
        "cost": llm.estimated_cost or 0.0,
        "tokens": llm.total_prompt_tokens + llm.total_completion_tokens,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\ncitation_precision={payload['citation_precision']:.1%} "
        f"({supported}/{len(results)}), cost=${payload['cost']:.4f}"
    )
    print(f"written: {out}")


if __name__ == "__main__":
    main()
