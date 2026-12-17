"""Build test-v4 query bank: harder paraphrases / near-duplicate articles."""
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
V4 = ROOT / "evals" / "regulations_queries_v4.jsonl"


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
        "source": "curated_hard_v4_2026-12-11",
        "notes": "test-v4 hard held-out：不得用于调参",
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
        "source": "curated_hard_v4_2026-12-11",
        "notes": "test-v4 held-out：不得用于调阈值",
    }


NEW_TEST = [
    record("test4-01", "省级消费者协会可以对侵害众多消费者权益的行为提起公益诉讼吗？", "consumer-protection-law", 47, "procedure"),
    record("test4-02", "商家侵犯消费者人身自由，除了赔钱还要恢复名誉、赔礼道歉吗？", "consumer-protection-law", 50, "liability"),
    record("test4-03", "商品把消费者家里的家具弄坏了，经营者要承担哪些民事责任？", "consumer-protection-law", 52, "liability"),
    record("test4-04", "商家以次充好，除了民事赔偿还可能被吊销营业执照吗？", "consumer-protection-law", 56, "penalty"),
    record("test4-05", "主管部门依法要求平台提供数据，平台可以拒绝吗？", "e-commerce-law", 25, "obligation"),
    record("test4-06", "平台制定服务协议和交易规则要遵循哪些原则、明确哪些内容？", "e-commerce-law", 32, "procedure"),
    record("test4-07", "商家提交不存在侵权的声明后，平台多久没收到起诉通知就要终止措施？", "e-commerce-law", 43, "time_limit"),
    record("test4-08", "平台收到侵权通知、声明后，需要公示处理结果吗？", "e-commerce-law", 44, "disclosure"),
    record("test4-09", "个人的同意必须是自愿、明确作出的吗？处理目的变更后还要重新取得同意吗？", "personal-information-protection-law", 14, "condition"),
    record("test4-10", "个人要求行使权利被拒绝，处理者需要说明理由吗？", "personal-information-protection-law", 50, "right"),
    record("test4-11", "处理个人信息达到规定数量，需要指定个人信息保护负责人吗？", "personal-information-protection-law", 52, "obligation"),
    record("test4-12", "个人信息保护影响评估要写哪些内容，记录至少保存几年？", "personal-information-protection-law", 56, "procedure"),
    record("test4-13", "哪些商品经消费者购买时确认后可以不适用七日无理由退货？", "seven-day-return-regulation", 7, "exception"),
    record("test4-14", "哪些情况会被认定为商品不完好？", "seven-day-return-regulation", 9, "definition"),
    record("test4-15", "不适用七日无理由退货的商品，商家要怎么标注和让消费者确认？", "seven-day-return-regulation", 20, "procedure"),
    record("test4-16", "退回的商品什么情况下可以当作全新商品再次销售？", "seven-day-return-regulation", 25, "condition"),
    record("test4-17", "哪些行为属于违规使用发票？", "invoice-management-measures", 23, "restriction"),
    record("test4-18", "纸质发票可以在本省、自治区、直辖市以外开具吗？", "invoice-management-measures", 24, "restriction"),
    record("test4-19", "已经开具的发票存根联要保存几年？", "invoice-management-measures", 28, "time_limit"),
    record("test4-20", "应当开具发票却没有开，会怎么处罚？", "invoice-management-measures", 33, "penalty"),
]

NEW_ABSTAIN = [
    abstain("abs4-test-01", "如何办理出生证明？", "abstain-birth-certificate"),
    abstain("abs4-test-02", "如何申请公租房？", "abstain-public-housing"),
    abstain("abs4-test-03", "医保卡怎么报销？", "abstain-medical-insurance"),
    abstain("abs4-test-04", "车辆过户需要什么手续？", "abstain-vehicle-transfer"),
    abstain("abs4-test-05", "如何申请专利？", "abstain-patent"),
    abstain("abs4-test-06", "机票行李超重怎么收费？", "abstain-baggage"),
    abstain("abs4-test-07", "手机号码怎么注销？", "abstain-phone-cancel"),
    abstain("abs4-test-08", "水费怎么网上缴纳？", "abstain-water-fee"),
    abstain("abs4-test-09", "如何办理退休手续？", "abstain-retirement"),
    abstain("abs4-test-10", "孩子上学怎么报名？", "abstain-school"),
]


def main() -> None:
    previous = []
    for path in (V1, V2, V3):
        previous.extend(
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    dev = [item for item in previous if item["split"] in {"dev", "abstain_dev"}]
    # 去重：v2/v3 的 dev 是从 v1 复制的
    seen = set()
    dev_unique = []
    for item in dev:
        if item["id"] not in seen:
            seen.add(item["id"])
            dev_unique.append(item)

    previous_test_groups = {
        item["group"]
        for item in previous
        if item["answerable"] and item["split"] == "test"
    }
    dev_groups = {item["group"] for item in dev_unique if item["answerable"]}
    new_groups = {item["group"] for item in NEW_TEST}
    if previous_test_groups & new_groups:
        raise SystemExit(f"test-v4 与 v1/v2/v3 test group 重叠: {sorted(previous_test_groups & new_groups)}")
    if dev_groups & new_groups:
        raise SystemExit(f"test-v4 与 dev group 重叠: {sorted(dev_groups & new_groups)}")

    rows = dev_unique + NEW_TEST + NEW_ABSTAIN
    ids = [item["id"] for item in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("id 重复")
    V4.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in rows) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(V4.read_bytes()).hexdigest()
    print(f"wrote {V4} rows={len(rows)} sha256={digest}")
    print(f"dev={sum(item['split']=='dev' for item in rows)} test={sum(item['split']=='test' for item in rows)}")
    print(f"abstain_dev={sum(item['split']=='abstain_dev' for item in rows)} abstain_test={sum(item['split']=='abstain_test' for item in rows)}")


if __name__ == "__main__":
    main()
