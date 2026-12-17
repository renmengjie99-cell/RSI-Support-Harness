"""Minimal API load smoke for public first run.

Locust is not installed in this environment, so this is a local-test-client
concurrency smoke (CS_WEB_DEMO=1, offline demo LLM). It checks API stability
and latency distribution at 20 concurrent workers; it is NOT a real-LLM load
test and does not report token throughput.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("CS_WEB_DEMO", "1")

from fastapi.testclient import TestClient  # noqa: E402

from supportloop.interfaces.api import app  # noqa: E402


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def one_request(index: int) -> tuple[bool, float, str]:
    start = time.perf_counter()
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/chat",
                json={
                    "customer_id": f"load-{index}",
                    "session_id": f"load-session-{index}",
                    "message": "耳机收到后想退货，需要怎么处理？",
                },
            )
        ok = resp.status_code == 200 and bool(resp.json().get("reply"))
        error = "" if ok else f"status={resp.status_code}"
    except Exception as exc:  # noqa: BLE001
        ok = False
        error = f"{type(exc).__name__}: {exc}"
    return ok, (time.perf_counter() - start) * 1000.0, error


def main() -> None:
    concurrency = int(os.getenv("LOAD_CONCURRENCY", "20"))
    total = int(os.getenv("LOAD_REQUESTS", "200"))
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(one_request, range(total)))
    wall = time.perf_counter() - started
    latencies = [item[1] for item in results]
    ok = sum(1 for item in results if item[0])
    errors = [item[2] for item in results if not item[0]][:10]
    payload = {
        "meta": {
            "adapter": "api_concurrency_smoke",
            "mode": "offline_demo_llm",
            "not_real_llm_load": True,
            "concurrency": concurrency,
            "requests": total,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "notes": [
                "Locust not installed; used FastAPI TestClient in threads.",
                "demo LLM does not call external API; latency is local service overhead only.",
            ],
        },
        "summary": {
            "success": ok,
            "total": total,
            "success_rate": round(ok / total, 4) if total else 0.0,
            "wall_seconds": round(wall, 3),
            "qps": round(total / wall, 2) if wall else 0.0,
            "latency_ms_p50": percentile(latencies, 50),
            "latency_ms_p95": percentile(latencies, 95),
            "latency_ms_max": round(max(latencies), 2) if latencies else 0.0,
            "errors": errors,
        },
    }
    out = Path("evals/results/public/benchmarks/first_run/load_test.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
