"""Build test-v8 query bank for the two-keyword abstention rule."""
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
    ROOT / "evals" / "regulations_queries_v7.jsonl",
]
V8 = ROOT / "evals" / "regulations_queries_v8.jsonl"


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
        "source": "curated_hard_v8_2026-12-11",
        "notes": "test-v8 held-out：不得用于调参",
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
        "source": "curated_hard_v8_2026-12-11",
        "notes": "test-v8 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test8-01", "各级人民政府要组织协调保护消费者权益吗？", "consumer-protection-law", 31, "procedure"),
    record("test8-02", "使用他人营业执照的经营者损害消费者，消费者可以找执照持有人赔偿吗？", "consumer-protection-law", 42, "liability"),
    record("test8-03", "经营者侵害消费者权益构成犯罪，要追究刑事责任吗？", "consumer-protection-law", 57, "liability"),
    record("test8-04", "经营者对行政处罚不服，可以申请复议或起诉吗？", "consumer-protection-law", 59, "procedure"),
    record("test8-05", "跨境电商要遵守进出口管理规定吗？", "e-commerce-law", 26, "obligation"),
    record("test8-06", "平台可以为经营者之间的交易提供仓储物流服务吗？有什么限制？", "e-commerce-law", 46, "restriction"),
    record("test8-07", "电商合同适用合同法和电子签名法吗？", "e-commerce-law", 47, "procedure"),
    record("test8-08", "自动信息系统订立合同有法律效力吗？", "e-commerce-law", 48, "validity"),
    record("test8-09", "个人可以撤回同意吗？撤回前已处理的还有效吗？", "personal-information-protection-law", 15, "right"),
    record("test8-10", "个人信息处理者可以公开个人信息吗？", "personal-information-protection-law", 25, "restriction"),
    record("test8-11", "国家机关处理个人信息可以超出必要范围吗？", "personal-information-protection-law", 34, "restriction"),
    record("test8-12", "关键信息基础设施运营者可以把个人信息存到境外吗？", "personal-information-protection-law", 40, "restriction"),
    record("test8-13", "七日无理由退货办法由谁负责解释？", "seven-day-return-regulation", 37, "procedure"),
    record("test8-14", "全国发票管理工作由谁统一负责？", "invoice-management-measures", 4, "procedure"),
    record("test8-15", "发票的种类、联次、内容由谁规定？", "invoice-management-measures", 5, "procedure"),
    record("test8-16", "印制发票的企业需要具备哪些条件？", "invoice-management-measures", 8, "condition"),
    record("test8-17", "印制发票必须使用什么防伪专用品？", "invoice-management-measures", 9, "obligation"),
    record("test8-18", "印制发票企业可以自行决定式样和数量吗？", "invoice-management-measures", 12, "restriction"),
    record("test8-19", "发票可以在境外印制吗？", "invoice-management-measures", 14, "restriction"),
    record("test8-20", "当事人对税务处罚不服，可以申请复议或起诉吗？", "invoice-management-measures", 40, "procedure"),
]

NEW_ABSTAIN = [
    abstain("abs8-test-01", "如何申请英国签证？", "abstain-uk-visa"),
    abstain("abs8-test-02", "如何办理国际学生证？", "abstain-intl-student-card"),
    abstain("abs8-test-03", "如何购买航班延误险？", "abstain-flight-delay-insurance"),
    abstain("abs8-test-04", "如何办理银行卡销户？", "abstain-bank-account-close"),
    abstain("abs8-test-05", "如何申请装修贷款？", "abstain-renovation-loan"),
    abstain("abs8-test-06", "如何申请住房补贴？", "abstain-housing-subsidy"),
    abstain("abs8-test-07", "如何办理手机号码过户？", "abstain-phone-transfer"),
    abstain("abs8-test-08", "如何申请企业所得税优惠？", "abstain-corporate-tax-benefit"),
    abstain("abs8-test-09", "如何办理药品经营许可证？", "abstain-drug-license"),
    abstain("abs8-test-10", "如何申请医疗器械注册？", "abstain-medical-device"),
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
        raise SystemExit(f"test-v8 与 v1-v7 test group 重叠: {sorted(previous_groups & new_groups)}")
    if dev_groups & new_groups:
        raise SystemExit(f"test-v8 与 dev group 重叠: {sorted(dev_groups & new_groups)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V8.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V8.read_bytes()).hexdigest()
    print(f"wrote {V8} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
