"""Build test-v6 query bank for the locked-reranker experiment."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

V1 = ROOT / "evals" / "regulations_queries.jsonl"
PREVIOUS = [
    ROOT / "evals" / "regulations_queries.jsonl",
    ROOT / "evals" / "regulations_queries_v2.jsonl",
    ROOT / "evals" / "regulations_queries_v3.jsonl",
    ROOT / "evals" / "regulations_queries_v4.jsonl",
    ROOT / "evals" / "regulations_queries_v5.jsonl",
]
V6 = ROOT / "evals" / "regulations_queries_v6.jsonl"


def record(rid: str, query: str, law_id: str, article: int, qtype: str) -> dict:
    expected = f"{law_id}-{article}"
    return {
        "id": rid,
        "query": query,
        "law_id": law_id,
        "article": article,
        "expected_doc": expected,
        "group": expected,
        "split": "test",
        "type": qtype,
        "answerable": True,
        "source": "curated_hard_v6_2026-12-11",
        "notes": "test-v6 held-out：不得用于调参",
    }


def abstain(rid: str, query: str, group: str) -> dict:
    return {
        "id": rid,
        "query": query,
        "law_id": None,
        "article": None,
        "expected_doc": None,
        "group": group,
        "split": "abstain_test",
        "type": "refusal",
        "answerable": False,
        "source": "curated_hard_v6_2026-12-11",
        "notes": "test-v6 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test6-01", "制定消费者权益法律法规要听取消费者和消协意见吗？", "consumer-protection-law", 30, "procedure"),
    record("test6-02", "行政部门抽查商品和服务后要向社会公布结果吗？", "consumer-protection-law", 33, "disclosure"),
    record("test6-03", "法院要采取措施方便消费者提起诉讼吗？", "consumer-protection-law", 35, "procedure"),
    record("test6-04", "民事赔偿和罚款同时存在，财产不够时先承担哪个？", "consumer-protection-law", 58, "liability"),
    record("test6-05", "电商经营者终止业务要提前几天公示？", "e-commerce-law", 16, "time_limit"),
    record("test6-06", "商品运输中的风险由谁承担？", "e-commerce-law", 20, "liability"),
    record("test6-07", "平台需要建立知识产权保护规则吗？", "e-commerce-law", 41, "obligation"),
    record("test6-08", "电商要告知用户下单步骤并允许更正输入错误吗？", "e-commerce-law", 50, "obligation"),
    record("test6-09", "个人信息保存期限应该多久？", "personal-information-protection-law", 19, "time_limit"),
    record("test6-10", "委托处理个人信息要约定什么、监督受托人吗？", "personal-information-protection-law", 21, "obligation"),
    record("test6-11", "公司合并导致个人信息转移，要告知个人吗？", "personal-information-protection-law", 22, "procedure"),
    record("test6-12", "向境外提供个人信息要告知什么、取得什么同意？", "personal-information-protection-law", 39, "condition"),
    record("test6-13", "商家擅自扩大不适用七日无理由退货范围，会怎么处罚？", "seven-day-return-regulation", 30, "penalty"),
    record("test6-14", "商家拒绝七日无理由退货或超过十五日不退款，会怎么处罚？", "seven-day-return-regulation", 31, "penalty"),
    record("test6-15", "销售不能恢复初始状态且未标注的商品，会怎么处罚？", "seven-day-return-regulation", 33, "penalty"),
    record("test6-16", "平台拒绝协助市场监管部门调查，会怎么处罚？", "seven-day-return-regulation", 34, "penalty"),
    record("test6-17", "增值税专用发票由谁印制？可以私自印制吗？", "invoice-management-measures", 7, "obligation"),
    record("test6-18", "发票要套印什么章？禁止伪造吗？", "invoice-management-measures", 10, "obligation"),
    record("test6-19", "变更或注销税务登记时，发票要办什么手续？", "invoice-management-measures", 27, "procedure"),
    record("test6-20", "境外取得的发票有疑义，税务机关可以要求什么证明？", "invoice-management-measures", 32, "procedure"),
]

NEW_ABSTAIN = [
    abstain("abs6-test-01", "如何办理落户？", "abstain-household-registration"),
    abstain("abs6-test-02", "如何申请生育津贴？", "abstain-maternity-allowance"),
    abstain("abs6-test-03", "如何办理驾驶证年审？", "abstain-driver-review"),
    abstain("abs6-test-04", "如何购买商业保险？", "abstain-commercial-insurance"),
    abstain("abs6-test-05", "如何申请科研基金？", "abstain-research-grant"),
    abstain("abs6-test-06", "如何办理演出许可证？", "abstain-performance-license"),
    abstain("abs6-test-07", "如何预约体育场馆？", "abstain-sports-venue"),
    abstain("abs6-test-08", "如何办理海关注册？", "abstain-customs-registration"),
    abstain("abs6-test-09", "如何申请残疾人补贴？", "abstain-disability-subsidy"),
    abstain("abs6-test-10", "如何办理网络文化经营许可证？", "abstain-culture-license"),
]


def main() -> None:
    v1 = [json.loads(line) for line in V1.read_text(encoding="utf-8").splitlines() if line.strip()]
    dev = [item for item in v1 if item["split"] in {"dev", "abstain_dev"}]
    previous = []
    for path in PREVIOUS:
        previous.extend(
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    previous_groups = {
        item["group"]
        for item in previous
        if item["answerable"] and item["split"] == "test"
    }
    dev_groups = {item["group"] for item in dev if item["answerable"]}
    new_groups = {item["group"] for item in NEW_TEST}
    if previous_groups & new_groups:
        raise SystemExit(f"test-v6 与 v1-v5 test group 重叠: {sorted(previous_groups & new_groups)}")
    if dev_groups & new_groups:
        raise SystemExit(f"test-v6 与 dev group 重叠: {sorted(dev_groups & new_groups)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V6.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V6.read_bytes()).hexdigest()
    print(f"wrote {V6} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
