"""Build test-v2 query bank from dev + new held-out groups."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

V1 = ROOT / "evals" / "regulations_queries.jsonl"
V2 = ROOT / "evals" / "regulations_queries_v2.jsonl"


def record(
    rid: str,
    query: str,
    law_id: str,
    article: int,
    qtype: str,
    source: str = "curated_heldout_v2_2026-12-11",
) -> dict:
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
        "source": source,
        "notes": "test-v2 held-out：不得用于调参",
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
        "source": "curated_heldout_v2_2026-12-11",
        "notes": "test-v2 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test2-01", "消费者购买商品合法权益受损，可以向销售者要求赔偿吗？", "consumer-protection-law", 40, "liability"),
    record("test2-02", "展销会结束后发现商品有问题，可以找展销会举办者赔偿吗？", "consumer-protection-law", 43, "liability"),
    record("test2-03", "经营者提供的商品存在缺陷，要承担民事责任吗？", "consumer-protection-law", 48, "liability"),
    record("test2-04", "商品造成消费者人身伤害，经营者要赔偿哪些费用？", "consumer-protection-law", 49, "damages"),
    record("test2-05", "电商根据消费习惯推荐商品，需要提供不针对个人特征的选项吗？", "e-commerce-law", 18, "restriction"),
    record("test2-06", "用户要求查询、更正、删除个人信息或者注销账号，平台可以设置不合理条件吗？", "e-commerce-law", 24, "obligation"),
    record("test2-07", "平台服务协议和交易规则应当在哪里公示？", "e-commerce-law", 33, "disclosure"),
    record("test2-08", "平台开展自营业务需要怎样标记？", "e-commerce-law", 37, "disclosure"),
    record("test2-09", "个人对个人信息的处理享有知情权和决定权吗？", "personal-information-protection-law", 44, "right"),
    record("test2-10", "个人可以查阅、复制自己的个人信息吗？", "personal-information-protection-law", 45, "right"),
    record("test2-11", "哪些情形下个人信息处理者应当主动删除个人信息？", "personal-information-protection-law", 47, "condition"),
    record("test2-12", "哪些情形应当事前进行个人信息保护影响评估？", "personal-information-protection-law", 55, "condition"),
    record("test2-13", "消费者退回商品后，商家应当在几天内退款？", "seven-day-return-regulation", 13, "time_limit"),
    record("test2-14", "七日无理由退货的退款方式怎么确定？", "seven-day-return-regulation", 14, "procedure"),
    record("test2-15", "用积分、代金券支付的商品退款，应该怎么返还？", "seven-day-return-regulation", 15, "refund"),
    record("test2-16", "七日无理由退货的价款按什么标准计算？", "seven-day-return-regulation", 17, "amount"),
    record("test2-17", "临时需要发票，可以向税务机关申请代开吗？", "invoice-management-measures", 16, "procedure"),
    record("test2-18", "销售商品收取款项，收款方需要向付款方开具发票吗？", "invoice-management-measures", 18, "obligation"),
    record("test2-19", "印制、使用发票的单位和个人必须接受税务机关检查吗？", "invoice-management-measures", 30, "obligation"),
    record("test2-20", "跨区域携带、邮寄空白发票会怎么处罚？", "invoice-management-measures", 34, "penalty"),
]

NEW_ABSTAIN = [
    abstain("abs2-test-01", "如何办理签证？", "abstain-visa"),
    abstain("abs2-test-02", "高铁票怎么改签？", "abstain-train"),
    abstain("abs2-test-03", "信用卡逾期会怎样？", "abstain-credit-card"),
    abstain("abs2-test-04", "社保断缴有什么影响？", "abstain-social-security"),
    abstain("abs2-test-05", "营业执照怎么注销？", "abstain-business-license"),
    abstain("abs2-test-06", "宠物托运需要什么手续？", "abstain-pet"),
    abstain("abs2-test-07", "酒店预订怎么取消？", "abstain-hotel"),
    abstain("abs2-test-08", "电费怎么网上缴纳？", "abstain-electricity"),
    abstain("abs2-test-09", "失业金怎么领取？", "abstain-unemployment"),
    abstain("abs2-test-10", "身份证丢失怎么补办？", "abstain-id-card"),
]


def main() -> None:
    v1 = [json.loads(line) for line in V1.read_text(encoding="utf-8").splitlines() if line.strip()]
    dev = [item for item in v1 if item["split"] in {"dev", "abstain_dev"}]
    v1_test_groups = {item["group"] for item in v1 if item["split"] == "test"}
    v2_test_groups = {item["group"] for item in NEW_TEST}
    overlap = v1_test_groups & v2_test_groups
    if overlap:
        raise SystemExit(f"test-v2 与 v1 test group 重叠: {sorted(overlap)}")
    dev_groups = {item["group"] for item in dev if item["answerable"]}
    overlap = dev_groups & v2_test_groups
    if overlap:
        raise SystemExit(f"test-v2 与 dev group 重叠: {sorted(overlap)}")

    rows = dev + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V2.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V2.read_bytes()).hexdigest()
    print(f"wrote {V2} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
