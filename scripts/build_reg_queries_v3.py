"""Build test-v3 query bank from dev + new held-out groups."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

V1 = ROOT / "evals" / "regulations_queries.jsonl"
V2 = ROOT / "evals" / "regulations_queries_v2.jsonl"
V3 = ROOT / "evals" / "regulations_queries_v3.jsonl"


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
        "source": "curated_heldout_v3_2026-12-11",
        "notes": "test-v3 held-out：不得用于调参",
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
        "source": "curated_heldout_v3_2026-12-11",
        "notes": "test-v3 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test3-01", "消费者协会履行哪些公益性职责？", "consumer-protection-law", 37, "definition"),
    record("test3-02", "原企业分立、合并后，消费者可以向谁要求赔偿？", "consumer-protection-law", 41, "liability"),
    record("test3-03", "消费者向行政部门投诉，部门要在几天内处理并告知？", "consumer-protection-law", 46, "time_limit"),
    record("test3-04", "经营者预收款后不按约定提供商品，消费者可以要求什么？", "consumer-protection-law", 53, "refund"),
    record("test3-05", "电商搭售商品，可以默认勾选吗？", "e-commerce-law", 19, "restriction"),
    record("test3-06", "平台可以对平台内经营者附加不合理条件吗？", "e-commerce-law", 35, "restriction"),
    record("test3-07", "平台对商家采取警示、暂停服务等措施，需要公示吗？", "e-commerce-law", 36, "disclosure"),
    record("test3-08", "用户提交订单成功后合同成立吗？", "e-commerce-law", 49, "validity"),
    record("test3-09", "个人信息不准确，个人可以要求更正、补充吗？", "personal-information-protection-law", 46, "right"),
    record("test3-10", "个人可以要求解释个人信息处理规则吗？", "personal-information-protection-law", 48, "right"),
    record("test3-11", "个人信息处理者应采取哪些安全措施？", "personal-information-protection-law", 51, "obligation"),
    record("test3-12", "个人信息处理者需要定期做合规审计吗？", "personal-information-protection-law", 54, "obligation"),
    record("test3-13", "网络商品销售者收到退货通知后应提供哪些信息？", "seven-day-return-regulation", 11, "procedure"),
    record("test3-14", "平台需要与商家订立七日无理由退货协议吗？", "seven-day-return-regulation", 21, "obligation"),
    record("test3-15", "平台对商家履行七日无理由退货义务要建立检查监控制度吗？", "seven-day-return-regulation", 23, "obligation"),
    record("test3-16", "消费者因退货发生纠纷，平台应当调解吗？", "seven-day-return-regulation", 24, "procedure"),
    record("test3-17", "支付款项时应当向收款方取得发票吗？", "invoice-management-measures", 19, "obligation"),
    record("test3-18", "税务机关调出发票查验时，会开具什么凭证？", "invoice-management-measures", 31, "procedure"),
    record("test3-19", "转借、转让发票会怎么处罚？", "invoice-management-measures", 37, "penalty"),
    record("test3-20", "违反发票管理规定两次以上会被公告吗？", "invoice-management-measures", 38, "disclosure"),
]

NEW_ABSTAIN = [
    abstain("abs3-test-01", "如何办理港澳通行证？", "abstain-hk-macau-permit"),
    abstain("abs3-test-02", "银行卡怎么挂失？", "abstain-bank-card"),
    abstain("abs3-test-03", "公积金怎么提取？", "abstain-housing-fund"),
    abstain("abs3-test-04", "如何办理居住证？", "abstain-residence-permit"),
    abstain("abs3-test-05", "机票怎么选座？", "abstain-flight-seat"),
    abstain("abs3-test-06", "医院体检怎么预约？", "abstain-health-check"),
    abstain("abs3-test-07", "如何申请低保？", "abstain-minimum-living"),
    abstain("abs3-test-08", "公司怎么报税？", "abstain-corporate-tax"),
    abstain("abs3-test-09", "物业费怎么交？", "abstain-property-fee"),
    abstain("abs3-test-10", "驾驶证违章怎么处理？", "abstain-traffic-violation"),
]


def main() -> None:
    v1 = [json.loads(line) for line in V1.read_text(encoding="utf-8").splitlines() if line.strip()]
    v2 = [json.loads(line) for line in V2.read_text(encoding="utf-8").splitlines() if line.strip()]
    dev = [item for item in v1 if item["split"] in {"dev", "abstain_dev"}]
    previous_groups = {
        item["group"]
        for item in v1 + v2
        if item["answerable"] and item["split"] == "test"
    }
    dev_groups = {item["group"] for item in dev if item["answerable"]}
    new_groups = {item["group"] for item in NEW_TEST}
    overlap_prev = previous_groups & new_groups
    overlap_dev = dev_groups & new_groups
    if overlap_prev:
        raise SystemExit(f"test-v3 与 v1/v2 test group 重叠: {sorted(overlap_prev)}")
    if overlap_dev:
        raise SystemExit(f"test-v3 与 dev group 重叠: {sorted(overlap_dev)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V3.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V3.read_bytes()).hexdigest()
    print(f"wrote {V3} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
