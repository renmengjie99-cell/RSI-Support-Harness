"""Build test-v5 query bank for the margin-gate experiment."""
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
]
V5 = ROOT / "evals" / "regulations_queries_v5.jsonl"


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
        "source": "curated_hard_v5_2026-12-11",
        "notes": "test-v5 held-out：不得用于调参",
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
        "source": "curated_hard_v5_2026-12-11",
        "notes": "test-v5 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test5-01", "商家可以搜查消费者的身体和随身物品吗？", "consumer-protection-law", 27, "restriction"),
    record("test5-02", "网购和金融服务的经营者应当向消费者提供哪些信息？", "consumer-protection-law", 28, "disclosure"),
    record("test5-03", "经营者收集消费者个人信息要遵循什么原则、需要同意吗？", "consumer-protection-law", 29, "condition"),
    record("test5-04", "经认定为不合格的商品，消费者要求退货，经营者必须退吗？", "consumer-protection-law", 54, "refund"),
    record("test5-05", "电商经营者要在首页公示哪些营业执照和许可信息？", "e-commerce-law", 15, "disclosure"),
    record("test5-06", "电商经营者可以用虚构交易、编造评价来宣传吗？", "e-commerce-law", 17, "restriction"),
    record("test5-07", "平台要向市场监管和税务部门报送商家哪些信息？", "e-commerce-law", 28, "obligation"),
    record("test5-08", "平台知道商家侵犯知识产权不采取措施，要承担连带责任吗？", "e-commerce-law", 45, "liability"),
    record("test5-09", "哪些情形下处理个人信息可以不告知个人？", "personal-information-protection-law", 18, "exception"),
    record("test5-10", "两个处理者共同处理个人信息，造成损害怎么承担责任？", "personal-information-protection-law", 20, "liability"),
    record("test5-11", "处理不满十四周岁未成年人的个人信息，需要谁同意？", "personal-information-protection-law", 31, "condition"),
    record("test5-12", "自然人死亡后，近亲属可以查阅、删除其个人信息吗？", "personal-information-protection-law", 49, "right"),
    record("test5-13", "市场监管部门对七日无理由退货有哪些监督检查职责？", "seven-day-return-regulation", 26, "procedure"),
    record("test5-14", "七日无理由退货的投诉举报由谁受理？", "seven-day-return-regulation", 27, "procedure"),
    record("test5-15", "市场监管部门可以用哪些方式做七日无理由退货行政指导？", "seven-day-return-regulation", 28, "procedure"),
    record("test5-16", "经营者拒不履行七日无理由退货义务会被怎么处理？", "seven-day-return-regulation", 29, "penalty"),
    record("test5-17", "领用发票要提交什么材料，税务机关几个工作日确认？", "invoice-management-measures", 15, "time_limit"),
    record("test5-18", "临时到外省经营，怎么领用经营地的发票？", "invoice-management-measures", 17, "procedure"),
    record("test5-19", "开具发票的单位要建立发票使用登记制度吗？", "invoice-management-measures", 26, "obligation"),
    record("test5-20", "违反发票管理导致他人少缴税款，会怎么处罚？", "invoice-management-measures", 39, "penalty"),
]

NEW_ABSTAIN = [
    abstain("abs5-test-01", "如何办理暂住登记？", "abstain-temporary-residence"),
    abstain("abs5-test-02", "如何申请信用卡？", "abstain-credit-card-apply"),
    abstain("abs5-test-03", "如何开通手机银行？", "abstain-mobile-bank"),
    abstain("abs5-test-04", "如何提取养老保险？", "abstain-pension"),
    abstain("abs5-test-05", "如何办理食品经营许可证？", "abstain-food-license"),
    abstain("abs5-test-06", "如何购买火车票？", "abstain-train-ticket"),
    abstain("abs5-test-07", "如何办理不动产登记？", "abstain-real-estate"),
    abstain("abs5-test-08", "如何申请创业补贴？", "abstain-startup-subsidy"),
    abstain("abs5-test-09", "如何办理宠物免疫证？", "abstain-pet-immunization"),
    abstain("abs5-test-10", "如何申请法律援助？", "abstain-legal-aid"),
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
        raise SystemExit(f"test-v5 与 v1-v4 test group 重叠: {sorted(previous_groups & new_groups)}")
    if dev_groups & new_groups:
        raise SystemExit(f"test-v5 与 dev group 重叠: {sorted(dev_groups & new_groups)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V5.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V5.read_bytes()).hexdigest()
    print(f"wrote {V5} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
