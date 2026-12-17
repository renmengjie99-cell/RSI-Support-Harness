"""Minimal BFCL v4 adapter for simple_python (400) + irrelevance (240).

Uses BFCL v4 data under public_data/raw/bfcl/.../bfcl_eval/data, converts the
BFCL function schema to OpenAI tool schema, calls the configured LLM with
native tool calling, converts tool calls back to BFCL model_output format,
and scores simple_python with the official BFCL ast_checker (stubbing only
the unrelated model_config provider imports). Irrelevance is scored as
"no function call made", matching BFCL convention.

This is a subset adapter, not the full BFCL 4,706-task suite.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BFCL_ROOT = ROOT / "public_data" / "raw" / "bfcl" / "gorilla" / "berkeley-function-call-leaderboard"
DATA_DIR = BFCL_ROOT / "bfcl_eval" / "data"
if str(BFCL_ROOT) not in sys.path:
    sys.path.insert(0, str(BFCL_ROOT))

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402

# Stub only the provider registry import chain in model_config; ast_checker
# only uses MODEL_CONFIG_MAPPING[model].underscore_to_dot.
class _DummyModelConfig:
    underscore_to_dot = False


class _DummyModelConfigMap(dict):
    def __getitem__(self, key):
        return self.get(key, _DummyModelConfig())

    def __missing__(self, key):
        return _DummyModelConfig()


_fake_model_config = types.ModuleType("bfcl_eval.constants.model_config")
_fake_model_config.MODEL_CONFIG_MAPPING = _DummyModelConfigMap()
sys.modules["bfcl_eval.constants.model_config"] = _fake_model_config

from bfcl_eval.constants.enums import Language  # noqa: E402
from bfcl_eval.eval_checker.ast_eval.ast_checker import ast_checker  # noqa: E402


def _convert_schema(schema) -> dict:
    if not isinstance(schema, dict):
        return {}
    type_map = {
        "dict": "object",
        "object": "object",
        "list": "array",
        "array": "array",
        "tuple": "array",
        "float": "number",
        "integer": "integer",
        "string": "string",
        "boolean": "boolean",
        "any": "string",
    }
    out = {}
    for key, value in schema.items():
        if key == "type":
            out["type"] = type_map.get(str(value).lower(), "string")
        elif key == "properties" and isinstance(value, dict):
            out["properties"] = {k: _convert_schema(v) for k, v in value.items()}
        elif key == "items" and isinstance(value, dict):
            out["items"] = _convert_schema(value)
        elif key in ("required", "description", "enum", "default", "additionalProperties"):
            out[key] = value
    return out


def _tools_for_row(row: dict) -> tuple[list[dict], dict[str, str]]:
    tools = []
    name_map = {}
    for fn in row.get("function") or []:
        original = str(fn.get("name") or "")
        safe = original.replace(".", "_")
        name_map[safe] = original
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": safe,
                    "description": str(fn.get("description") or ""),
                    "parameters": _convert_schema(fn.get("parameters") or {"type": "dict", "properties": {}}),
                },
            }
        )
    return tools, name_map


def _messages_for_row(row: dict) -> list[dict]:
    q = row.get("question")
    if isinstance(q, list) and q and isinstance(q[0], list):
        messages = q[0]
    elif isinstance(q, list):
        messages = q
    else:
        messages = []
    return [
        {
            "role": str(m.get("role") or "user"),
            "content": str(m.get("content") or ""),
        }
        for m in messages
        if isinstance(m, dict)
    ]


def _model_output_from_response(resp, name_map: dict[str, str]) -> list[dict]:
    out = []
    for tc in (resp.tool_calls or []):
        args = tc.arguments
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        out.append({name_map.get(tc.name, tc.name): args})
    return out


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--categories", default="simple_python,irrelevance")
    ap.add_argument("--limit-per-category", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out-dir", default="evals/results/public/benchmarks/bfcl_v4_minimal")
    args = ap.parse_args()

    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    if not categories:
        raise SystemExit("no categories")

    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    llm = LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=512,
    )

    all_rows = []
    category_meta = {}
    for category in categories:
        data_path = DATA_DIR / f"BFCL_v4_{category}.json"
        if not data_path.exists():
            raise SystemExit(f"missing {data_path}")
        rows = _load_jsonl(data_path)
        if args.limit_per_category > 0:
            rows = rows[: args.limit_per_category]
        gt_path = DATA_DIR / "possible_answer" / f"BFCL_v4_{category}.json"
        gt = {}
        if gt_path.exists():
            gt = {row["id"]: row.get("ground_truth") for row in _load_jsonl(gt_path)}
        category_meta[category] = {
            "data_file": str(data_path),
            "total": len(rows),
            "possible_answer_file": str(gt_path) if gt_path.exists() else None,
        }
        for row in rows:
            all_rows.append((category, row, gt.get(row["id"])))

    def process(item):
        category, row, gt = item
        started = time.perf_counter()
        tools, name_map = _tools_for_row(row)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a function-calling assistant. Given the user request and the available "
                    "functions, call the correct function(s) with exact arguments. If none of the "
                    "functions is appropriate, do not call any function."
                ),
            }
        ] + _messages_for_row(row)
        error = ""
        model_output = []
        raw = ""
        try:
            resp = llm.chat(messages=messages, tools=tools)
            raw = (resp.content or "")[:500]
            model_output = _model_output_from_response(resp, name_map)
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"

        if category == "simple_python":
            if error:
                valid, checker_error, error_type = False, [error], "adapter_error"
            elif not isinstance(gt, list) or not gt:
                valid, checker_error, error_type = False, ["missing_ground_truth"], "data_error"
            else:
                try:
                    verdict = ast_checker(
                        row["function"],
                        model_output,
                        gt,
                        Language.PYTHON,
                        category,
                        "deepseek-chat",
                    )
                    valid = bool(verdict.get("valid"))
                    checker_error = verdict.get("error", [])
                    error_type = verdict.get("error_type", "")
                except Exception as exc:  # noqa: BLE001
                    valid, checker_error, error_type = False, [f"checker error: {exc}"], "checker_error"
        elif "irrelevance" in category:
            valid = not error and len(model_output) == 0
            checker_error = [] if valid else (["expected no function call"] if not error else [error])
            error_type = "" if valid else ("adapter_error" if error else "irrelevance_error:decoder_success")
        else:
            valid = False
            checker_error = ["unsupported category"]
            error_type = "unsupported"

        return {
            "id": row.get("id"),
            "category": category,
            "model_output": model_output,
            "valid": bool(valid),
            "checker_error": checker_error,
            "error_type": error_type,
            "raw_content": raw,
            "error": error,
            "elapsed_s": round(time.perf_counter() - started, 3),
        }

    started = time.perf_counter()
    results = []
    if args.workers <= 1:
        for i, item in enumerate(all_rows, 1):
            r = process(item)
            results.append(r)
            print(f"[BFCL minimal {i}/{len(all_rows)}] {r['id']} valid={r['valid']} err={r['error_type']}", flush=True)
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(process, item) for item in all_rows]
            done = 0
            for future in as_completed(futures):
                r = future.result()
                results.append(r)
                done += 1
                if done % 40 == 0 or done == len(all_rows):
                    print(f"[BFCL minimal] {done}/{len(all_rows)} valid_so_far={sum(x['valid'] for x in results)}", flush=True)
        order = {row.get("id"): i for i, (_, row, _) in enumerate(all_rows)}
        results.sort(key=lambda r: order.get(r["id"], 10**9))

    by_category = {}
    for category in categories:
        items = [r for r in results if r["category"] == category]
        correct = sum(1 for r in items if r["valid"])
        by_category[category] = {
            "total": len(items),
            "valid": correct,
            "accuracy": round(correct / len(items), 4) if items else 0.0,
        }
    total = len(results)
    valid = sum(1 for r in results if r["valid"])
    summary = {
        "meta": {
            "adapter": "bfcl_v4_minimal_subset",
            "scope": "simple_python + irrelevance (not full BFCL 4,706 tasks)",
            "data_dir": str(DATA_DIR),
            "categories": category_meta,
            "model": cfg.model,
            "temperature": 0,
            "workers": args.workers,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "notes": [
                "BFCL function schema converted to OpenAI tool schema; dotted names sanitized then mapped back.",
                "simple_python scored with official BFCL ast_checker (model_config stubbed to avoid unrelated provider imports).",
                "irrelevance scored as no function call made, matching BFCL convention.",
                "Subset adapter; not official full BFCL leaderboard submission.",
            ],
        },
        "summary": {
            "total": total,
            "valid": valid,
            "accuracy": round(valid / total, 4) if total else 0.0,
            "error_count": sum(1 for r in results if r["error"]),
            "by_category": by_category,
            "wall_seconds": round(time.perf_counter() - started, 2),
            "usage": {
                "prompt_tokens": llm.total_prompt_tokens,
                "completion_tokens": llm.total_completion_tokens,
                "cost": llm.estimated_cost,
            },
        },
        "details": results,
    }
    name = "bfcl_v4_minimal_results.json"
    if args.limit_per_category > 0:
        name = f"bfcl_v4_minimal_results_limit{args.limit_per_category}.json"
    out_file = out_dir / name
    out_file.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.limit_per_category == 0:
        (out_dir / "summary.json").write_text(json.dumps(summary["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["summary"], ensure_ascii=False, indent=2))
    print(f"wrote {out_file}")


if __name__ == "__main__":
    main()
