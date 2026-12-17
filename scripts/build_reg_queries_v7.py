"""Build test-v7 query bank for calibrated abstention."""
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
    ROOT / "evals" / "regulations_queries_v6.jsonl",
]
V7 = ROOT / "evals" / "regulations_queries_v7.jsonl"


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
        "source": "curated_hard_v7_2026-12-11",
        "notes": "test-v7 held-out：不得用于调参",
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
        "source": "curated_hard_v7_2026-12-11",
        "notes": "test-v7 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test7-01", "行政部门要听取消费者和消协对商品质量的意见吗？", "consumer-protection-law", 32, "procedure"),
    record("test7-02", "侵害消费者权益的违法犯罪行为由谁惩处？", "consumer-protection-law", 34, "procedure"),
    record("test7-03", "消费者协会是什么性质的组织？", "consumer-protection-law", 36, "definition"),
    record("test7-04", "消费者组织可以从事商品经营和营利性服务吗？", "consumer-protection-law", 38, "restriction"),
    record("test7-05", "电商经营者具有市场支配地位，可以滥用吗？", "e-commerce-law", 22, "restriction"),
    record("test7-06", "电商收集使用用户个人信息要遵守什么规定？", "e-commerce-law", 23, "obligation"),
    record("test7-07", "平台发现商品信息违法，要采取什么措施？", "e-commerce-law", 29, "procedure"),
    record("test7-08", "平台发生网络安全事件要启动预案并报告吗？", "e-commerce-law", 30, "procedure"),
    record("test7-09", "处理敏感个人信息还要额外告知什么？", "personal-information-protection-law", 30, "disclosure"),
    record("test7-10", "国家机关处理的个人信息可以存在境外吗？", "personal-information-protection-law", 36, "restriction"),
    record("test7-11", "外国司法机构要求提供境内个人信息，可以直接给吗？", "personal-information-protection-law", 41, "restriction"),
    record("test7-12", "境外个人信息处理者要在境内设机构或代表吗？", "personal-information-protection-law", 53, "obligation"),
    record("test7-13", "平台违反七日无理由退货规则公示义务，会怎么处罚？", "seven-day-return-regulation", 32, "penalty"),
    record("test7-14", "商品不符合质量要求，退货适用哪部法？", "seven-day-return-regulation", 35, "procedure"),
    record("test7-15", "电视、电话、邮购销售适用七日无理由退货办法吗？", "seven-day-return-regulation", 36, "condition"),
    record("test7-16", "七日无理由退货办法什么时候施行？", "seven-day-return-regulation", 38, "time_limit"),
    record("test7-17", "举报发票违法行为有奖励吗？", "invoice-management-measures", 6, "procedure"),
    record("test7-18", "印制发票企业要建立什么管理制度？", "invoice-management-measures", 11, "obligation"),
    record("test7-19", "发票必须用中文印制吗？", "invoice-management-measures", 13, "obligation"),
    record("test7-20", "可以跨区域携带空白发票吗？", "invoice-management-measures", 25, "restriction"),
]

NEW_ABSTAIN = [
    abstain("abs7-test-01", "如何申请加拿大签证？", "abstain-canada-visa"),
    abstain("abs7-test-02", "如何办理国际驾照？", "abstain-intl-license"),
    abstain("abs7-test-03", "如何购买旅游保险？", "abstain-travel-insurance"),
    abstain("abs7-test-04", "如何办理银行卡激活？", "abstain-bank-activation"),
    abstain("abs7-test-05", "如何申请消费贷款？", "abstain-consumer-loan"),
    abstain("abs7-test-06", "如何办理房产过户？", "abstain-property-transfer"),
    abstain("abs7-test-07", "如何申请房屋维修基金？", "abstain-maintenance-fund"),
    abstain("abs7-test-08", "如何办理手机套餐变更？", "abstain-phone-plan"),
    abstain("abs7-test-09", "如何办理营业执照年报？", "abstain-annual-report"),
    abstain("abs7-test-10", "如何申请个人所得税退税？", "abstain-tax-refund"),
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
        raise SystemExit(f"test-v7 与 v1-v6 test group 重叠: {sorted(previous_groups & new_groups)}")
    if dev_groups & new_groups:
        raise SystemExit(f"test-v7 与 dev group 重叠: {sorted(dev_groups & new_groups)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V7.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V7.read_bytes()).hexdigest()
    print(f"wrote {V7} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
