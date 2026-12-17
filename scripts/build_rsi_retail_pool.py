"""Build a 200-task RSI-lite retail dev pool from tau2-bench retail.

Composition:
- 72 official tau2-bench retail *train* action tasks (unchanged)
- 128 synthetic policy-compliant retail tasks generated from tau2's public
  retail DB + policy, each validated by replaying its reference actions in a
  fresh tau2 environment.

Official retail *test* tasks are never copied or modified.

Outputs:
  evals/rsi/retail_dev_pool_200.json      (list of tau2 Task JSON objects)
  evals/rsi/retail_dev_pool_manifest.json (groups, sources, hashes, metadata)
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAU2_ROOT = ROOT / "public_data" / "raw" / "tau2" / "tau2-bench-main"
RETAIL_DIR = TAU2_ROOT / "data" / "tau2" / "domains" / "retail"
TAU2_SRC = TAU2_ROOT / "src"
DEFAULT_DEPS = Path(r"C:\Users\rmj15991359402\AppData\Local\Temp\tau2deps")
for _p in (str(DEFAULT_DEPS), str(TAU2_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_DIR = ROOT / "evals" / "rsi"
POOL_PATH = OUT_DIR / "retail_dev_pool_200.json"
MANIFEST_PATH = OUT_DIR / "retail_dev_pool_manifest.json"

WRITE_TOOLS = {
    "return_delivered_order_items",
    "exchange_delivered_order_items",
    "modify_pending_order_items",
    "modify_pending_order_address",
    "cancel_pending_order",
    "modify_user_address",
    "transfer_to_human_agents",
}

PERSONAS = [
    "You are polite, organized, and want to resolve the request efficiently.",
    "You are direct and practical, and you answer the agent's questions clearly.",
    "You are patient and detail-oriented; you confirm the action details when asked.",
    "You are friendly and cooperative, and you provide the requested information.",
    "You are a careful customer who double-checks the details before confirming.",
]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def opts_text(options: dict) -> str:
    return "{" + ", ".join(f"'{k}': '{v}'" for k, v in sorted(options.items())) + "}"


def addr_text(addr: dict) -> str:
    parts = [addr["address1"]]
    if addr.get("address2"):
        parts.append(addr["address2"])
    parts.append(f"{addr['city']}, {addr['state']} {addr['zip']}, {addr['country']}")
    return ", ".join(parts)


def pm_desc(pm: dict) -> str:
    source = pm.get("source")
    if source == "credit_card":
        return f"credit card ({pm.get('brand')} ending {pm.get('last_four')})"
    if source == "paypal":
        return "PayPal account"
    if source == "gift_card":
        return "gift card"
    return source or "payment method"


def write_action_names(task: dict) -> list[str]:
    acts = (task.get("evaluation_criteria") or {}).get("actions") or []
    return [a["name"] for a in acts if a["name"] in WRITE_TOOLS]


def official_group(task: dict) -> str:
    writes = write_action_names(task)
    s = set(writes)
    if not writes:
        return "official_info_transfer"
    if s <= {"return_delivered_order_items"}:
        return "official_return"
    if s <= {"exchange_delivered_order_items"}:
        return "official_exchange"
    if s <= {"modify_pending_order_items"}:
        return "official_modify_pending_items"
    if s <= {"cancel_pending_order"}:
        return "official_cancel"
    if s <= {"modify_pending_order_address", "modify_user_address"}:
        return "official_address"
    return "official_mixed"


def find_auth_user_ids(task: dict, db: dict) -> set[str]:
    users = db["users"]
    out = set()
    for a in (task.get("evaluation_criteria") or {}).get("actions") or []:
        args = a.get("arguments") or {}
        name = a.get("name")
        if name == "find_user_id_by_email":
            for uid, u in users.items():
                if u["email"] == args.get("email"):
                    out.add(uid)
        elif name == "find_user_id_by_name_zip":
            for uid, u in users.items():
                if (
                    u["name"]["first_name"] == args.get("first_name")
                    and u["name"]["last_name"] == args.get("last_name")
                    and u["address"]["zip"] == args.get("zip")
                ):
                    out.add(uid)
    return out


def make_action(name: str, args: dict) -> dict:
    return {"action_id": "", "name": name, "arguments": args, "info": None}


def finalize_actions(task_id: str, actions: list[dict]) -> list[dict]:
    out = []
    for i, a in enumerate(actions):
        item = copy.deepcopy(a)
        item["action_id"] = f"{task_id}_{i}"
        out.append(item)
    return out


def make_task(
    task_id: str,
    group: str,
    user: dict,
    reason_for_call: str,
    actions: list[dict],
    auth_mode: str,
    rng: random.Random,
    nl_assertions: list[str] | None = None,
) -> dict:
    persona = rng.choice(PERSONAS)
    if auth_mode == "email":
        known = f"Your email address is {user['email']}."
        unknown = "You do not remember your zip code."
    else:
        known = (
            f"Your name is {user['name']['first_name']} {user['name']['last_name']} "
            f"and your zip code is {user['address']['zip']}."
        )
        unknown = "You do not remember your email address."
    return {
        "id": task_id,
        "description": {"purpose": None, "relevant_policies": None, "notes": None},
        "user_scenario": {
            "persona": None,
            "instructions": {
                "task_instructions": persona + " Confirm the action details when the agent asks you to confirm before proceeding.",
                "domain": "retail",
                "reason_for_call": reason_for_call,
                "known_info": known,
                "unknown_info": unknown,
            },
        },
        "initial_state": None,
        "evaluation_criteria": {
            "actions": finalize_actions(task_id, actions),
            "communicate_info": [],
            "nl_assertions": nl_assertions,
            "reward_basis": ["DB", "NL_ASSERTION"],
        },
        "_group": group,
    }


def auth_action(user: dict, auth_mode: str) -> dict:
    if auth_mode == "email":
        return make_action("find_user_id_by_email", {"email": user["email"]})
    return make_action(
        "find_user_id_by_name_zip",
        {
            "first_name": user["name"]["first_name"],
            "last_name": user["name"]["last_name"],
            "zip": user["address"]["zip"],
        },
    )


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    rng = random.Random(20261217)
    tasks_official = load_json(RETAIL_DIR / "tasks.json")
    split = load_json(RETAIL_DIR / "split_tasks.json")
    db = load_json(RETAIL_DIR / "db.json")
    users = db["users"]
    orders = db["orders"]
    products = db["products"]
    train_ids = set(split["train"])
    test_ids = set(split["test"])

    official_action_tasks = [
        t
        for t in tasks_official
        if t["id"] in train_ids and (t.get("evaluation_criteria") or {}).get("actions")
    ]
    official_no_action = [
        t["id"]
        for t in tasks_official
        if t["id"] in train_ids and not (t.get("evaluation_criteria") or {}).get("actions")
    ]
    assert len(official_action_tasks) == 72, len(official_action_tasks)

    # Track entities used by any official task (train + test) so synthetic tasks do not overlap.
    official_used_orders: set[str] = set()
    official_used_users: set[str] = set()
    for t in tasks_official:
        for a in (t.get("evaluation_criteria") or {}).get("actions") or []:
            args = a.get("arguments") or {}
            if "user_id" in args:
                official_used_users.add(args["user_id"])
            oid = args.get("order_id")
            if oid and oid in orders:
                official_used_orders.add(oid)
                official_used_users.add(orders[oid]["user_id"])
        official_used_users |= find_auth_user_ids(t, db)
    # Also reserve users that own any order used by official tasks.
    for oid in list(official_used_orders):
        if oid in orders:
            official_used_users.add(orders[oid]["user_id"])

    print(
        f"official train action tasks: {len(official_action_tasks)}; "
        f"skipped no-action train ids: {official_no_action}; "
        f"official used users: {len(official_used_users)}, orders: {len(official_used_orders)}"
    )

    # Build synthetic tasks. Each user/order is used at most once in the synthetic supplement.
    synth_tasks: list[dict] = []
    synth_groups = Counter()
    used_synth_users: set[str] = set()
    used_synth_orders: set[str] = set()

    def available_orders(status: str | None = None, require_unique_items: bool = True):
        out = []
        for oid in sorted(orders):
            o = orders[oid]
            if oid in official_used_orders or oid in used_synth_orders:
                continue
            if o["user_id"] in official_used_users or o["user_id"] in used_synth_users:
                continue
            if status is not None and o["status"] != status:
                continue
            if not o.get("items"):
                continue
            if require_unique_items:
                ids = [it["item_id"] for it in o["items"]]
                if len(ids) != len(set(ids)):
                    continue
            out.append(o)
        rng.shuffle(out)
        return out

    def alt_variant_for(product_id: str, old_item_id: str):
        prod = products.get(product_id)
        if not prod:
            return None
        old = prod["variants"].get(old_item_id)
        if old is None:
            return None
        cands = [
            v
            for vid, v in prod["variants"].items()
            if vid != old_item_id and v.get("available") and v.get("options") != old.get("options")
        ]
        if not cands:
            return None
        cands.sort(key=lambda v: (v["price"], v["item_id"]))
        # Deterministic choice: the caller may re-check constraints before building the task.
        return cands[0]

    def single_payment(user: dict):
        """Return a payment method whose natural-language description is unambiguous."""
        pms = list(user["payment_methods"].values())
        if not pms:
            return None, None
        if len(pms) == 1:
            return pms[0]["id"], pms[0]
        desc_counts = Counter(pm_desc(pm) for pm in pms)
        for pm in pms:
            if desc_counts[pm_desc(pm)] == 1:
                return pm["id"], pm
        return None, None

    def pick_order(status: str, user_filter=None, order_filter=None, require_unique_items=True):
        for o in available_orders(status=status, require_unique_items=require_unique_items):
            user = users[o["user_id"]]
            if user_filter and not user_filter(o, user):
                continue
            if order_filter and not order_filter(o, user):
                continue
            return o, user
        return None, None

    # --- Family 1: return delivered order, single item, refund original payment (0; replaced by harder families)
    for i in range(0):
        o, user = pick_order(
            "delivered",
            user_filter=lambda o, u: bool(o.get("payment_history"))
            and o["payment_history"][0]["payment_method_id"] in u["payment_methods"],
        )
        assert o, "not enough ret_original_single candidates"
        item = o["items"][0]
        pm_id = o["payment_history"][0]["payment_method_id"]
        tid = f"syn-ret-orig-single-{i+1:02d}"
        reason = (
            f"You received order {o['order_id']} and want to return the "
            f"{item['name']} ({opts_text(item['options'])}) from this order. "
            "You want the refund sent back to the original payment method used for the order."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": item["product_id"]}),
            make_action(
                "return_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [item["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_ret_original_single", user, reason, actions, "name_zip", rng))
        synth_groups["syn_ret_original_single"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 2: return delivered order, two items, refund original payment (0; replaced by harder families)
    for i in range(0):
        def ok_multi(o, u):
            return (
                len(o["items"]) >= 2
                and bool(o.get("payment_history"))
                and o["payment_history"][0]["payment_method_id"] in u["payment_methods"]
            )

        o, user = pick_order("delivered", order_filter=ok_multi)
        assert o, "not enough ret_original_multi candidates"
        items = o["items"][:2]
        pm_id = o["payment_history"][0]["payment_method_id"]
        tid = f"syn-ret-orig-multi-{i+1:02d}"
        item_txt = " and ".join(
            f"the {it['name']} ({opts_text(it['options'])})" for it in items
        )
        reason = (
            f"You received order {o['order_id']} and want to return {item_txt} from this order. "
            "You want the refund sent back to the original payment method used for the order."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({it["product_id"] for it in items}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(
            make_action(
                "return_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"] for it in items],
                    "payment_method_id": pm_id,
                },
            )
        )
        synth_tasks.append(make_task(tid, "syn_ret_original_multi", user, reason, actions, "name_zip", rng))
        synth_groups["syn_ret_original_multi"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 3: return delivered order, refund to gift card (0; replaced by hard NL families)
    for i in range(0):
        def ok_gift(o, u):
            gift_cards = [pm for pm in u["payment_methods"].values() if pm.get("source") == "gift_card"]
            return len(gift_cards) == 1

        o, user = pick_order("delivered", order_filter=ok_gift)
        assert o, "not enough ret_giftcard candidates"
        item = o["items"][0]
        gift = next(pm for pm in user["payment_methods"].values() if pm.get("source") == "gift_card")
        tid = f"syn-ret-giftcard-{i+1:02d}"
        reason = (
            f"You received order {o['order_id']} and want to return the "
            f"{item['name']} ({opts_text(item['options'])}) from this order. "
            "Please send the refund to your gift card on file."
        )
        actions = [
            auth_action(user, "email"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": item["product_id"]}),
            make_action(
                "return_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [item["item_id"]],
                    "payment_method_id": gift["id"],
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_ret_giftcard", user, reason, actions, "email", rng))
        synth_groups["syn_ret_giftcard"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 4: exchange one delivered item (0; replaced by hard NL families)
    for i in range(0):
        def ok_exch_single(o, u):
            if o["status"] != "delivered":
                return False
            pm_id, pm = single_payment(u)
            if pm_id is None:
                return False
            item = o["items"][0]
            alt = alt_variant_for(item["product_id"], item["item_id"])
            if alt is None:
                return False
            diff = round(alt["price"] - item["price"], 2)
            if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                return False
            return True

        o, user = pick_order("delivered", order_filter=ok_exch_single)
        assert o, "not enough exch_single candidates"
        item = o["items"][0]
        alt = alt_variant_for(item["product_id"], item["item_id"])
        pm_id, pm = single_payment(user)
        tid = f"syn-exch-single-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to exchange the {item['name']} "
            f"({opts_text(item['options'])}) for the same product with these options: "
            f"{opts_text(alt['options'])}. Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": item["product_id"]}),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [item["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_exch_single", user, reason, actions, "name_zip", rng))
        synth_groups["syn_exch_single"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 5: exchange two delivered items (0; replaced by harder multi-item family)
    for i in range(0):
        def ok_exch_multi(o, u):
            if len(o["items"]) < 2:
                return False
            pm_id, pm = single_payment(u)
            if pm_id is None:
                return False
            chosen = o["items"][:2]
            diff = 0.0
            for item in chosen:
                alt = alt_variant_for(item["product_id"], item["item_id"])
                if alt is None:
                    return False
                diff += alt["price"] - item["price"]
            if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < round(diff, 2):
                return False
            return True

        o, user = pick_order("delivered", order_filter=ok_exch_multi)
        assert o, "not enough exch_multi candidates"
        items = o["items"][:2]
        alts = [alt_variant_for(it["product_id"], it["item_id"]) for it in items]
        pm_id, pm = single_payment(user)
        tid = f"syn-exch-multi-{i+1:02d}"
        parts = []
        for it, alt in zip(items, alts):
            parts.append(
                f"the {it['name']} ({opts_text(it['options'])}) for the same product with options "
                f"{opts_text(alt['options'])}"
            )
        reason = (
            f"For order {o['order_id']}, you want to exchange two items: "
            + " and ".join(parts)
            + f". Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "email"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({it["product_id"] for it in items}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"] for it in items],
                    "new_item_ids": [alt["item_id"] for alt in alts],
                    "payment_method_id": pm_id,
                },
            )
        )
        synth_tasks.append(make_task(tid, "syn_exch_multi", user, reason, actions, "email", rng))
        synth_groups["syn_exch_multi"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 6: modify one item on pending order (0; replaced by hard NL families)
    for i in range(0):
        def ok_mod_item(o, u):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                return False
            item = o["items"][0]
            alt = alt_variant_for(item["product_id"], item["item_id"])
            if alt is None:
                return False
            diff = round(alt["price"] - item["price"], 2)
            if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                return False
            return True

        o, user = pick_order("pending", order_filter=ok_mod_item)
        assert o, "not enough modify_pending_items candidates"
        item = o["items"][0]
        alt = alt_variant_for(item["product_id"], item["item_id"])
        pm_id, pm = single_payment(user)
        tid = f"syn-mod-items-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to change the {item['name']} "
            f"({opts_text(item['options'])}) to the same product with these options: "
            f"{opts_text(alt['options'])}. Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": item["product_id"]}),
            make_action(
                "modify_pending_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [item["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_modify_pending_items", user, reason, actions, "name_zip", rng))
        synth_groups["syn_modify_pending_items"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 7: cancel pending order, reason no longer needed (0; replaced by hard NL families)
    for i in range(0):
        o, user = pick_order("pending")
        assert o, "not enough cancel_no_longer candidates"
        tid = f"syn-cancel-no-longer-{i+1:02d}"
        reason = (
            f"You want to cancel your pending order {o['order_id']}. "
            "The reason is that you no longer need the items."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action(
                "cancel_pending_order",
                {"order_id": o["order_id"], "reason": "no longer needed"},
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_cancel_no_longer", user, reason, actions, "name_zip", rng))
        synth_groups["syn_cancel_no_longer"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 8: cancel pending order, reason ordered by mistake (0; replaced)
    for i in range(0):
        o, user = pick_order("pending")
        assert o, "not enough cancel_mistake candidates"
        tid = f"syn-cancel-mistake-{i+1:02d}"
        reason = (
            f"You want to cancel your pending order {o['order_id']} "
            "because you placed it by mistake."
        )
        actions = [
            auth_action(user, "email"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action(
                "cancel_pending_order",
                {"order_id": o["order_id"], "reason": "ordered by mistake"},
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_cancel_mistake", user, reason, actions, "email", rng))
        synth_groups["syn_cancel_mistake"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # Pool of alternative addresses for address-modification tasks.
    all_user_ids = sorted(users)
    addr_cursor = 0

    def fresh_address(current: dict) -> dict:
        nonlocal addr_cursor
        for _ in range(len(all_user_ids)):
            addr = users[all_user_ids[addr_cursor % len(all_user_ids)]]["address"]
            addr_cursor += 1
            if addr != current:
                return copy.deepcopy(addr)
        raise RuntimeError("no distinct address found")

    # --- Family 9: modify pending order shipping address (0; covered by multi-task families)
    for i in range(0):
        o, user = pick_order("pending")
        assert o, "not enough modify_pending_address candidates"
        new_addr = fresh_address(o["address"])
        tid = f"syn-mod-pending-addr-{i+1:02d}"
        reason = (
            f"You want your pending order {o['order_id']} shipped to a new address: "
            f"{addr_text(new_addr)}. Please update the shipping address for this order."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action(
                "modify_pending_order_address",
                {
                    "order_id": o["order_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_modify_pending_address", user, reason, actions, "name_zip", rng))
        synth_groups["syn_modify_pending_address"] += 1
        used_synth_users.add(user["user_id"])
        used_synth_orders.add(o["order_id"])

    # --- Family 10: modify user default address (0; combined in multi-task family)
    for i in range(0):
        user = None
        for uid in sorted(users):
            u = users[uid]
            if uid in official_used_users or uid in used_synth_users:
                continue
            user = u
            break
        if user is None:
            # fall back to shuffled scan
            cand = [u for uid, u in users.items() if uid not in official_used_users and uid not in used_synth_users]
            rng.shuffle(cand)
            user = cand[0] if cand else None
        assert user, "not enough modify_user_address candidates"
        new_addr = fresh_address(user["address"])
        tid = f"syn-mod-user-addr-{i+1:02d}"
        reason = (
            f"You want to update your default address to: {addr_text(new_addr)}. "
            "Please change your account's default address."
        )
        actions = [
            auth_action(user, "email"),
            make_action("get_user_details", {"user_id": user["user_id"]}),
            make_action(
                "modify_user_address",
                {
                    "user_id": user["user_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
        ]
        synth_tasks.append(make_task(tid, "syn_modify_user_address", user, reason, actions, "email", rng))
        synth_groups["syn_modify_user_address"] += 1
        used_synth_users.add(user["user_id"])

    # ================= Harder synthetic families (80 tasks, 10 groups x 8) =================
    def candidate_users_with_orders(pred):
        out = []
        for uid in sorted(users):
            if uid in official_used_users or uid in used_synth_users:
                continue
            u = users[uid]
            uorders = [
                orders[oid]
                for oid in u["orders"]
                if oid in orders and oid not in official_used_orders and oid not in used_synth_orders
            ]
            if pred(uorders, u):
                out.append((u, uorders))
        rng.shuffle(out)
        return out

    def mark_used(user, chosen_orders):
        used_synth_users.add(user["user_id"])
        for o in chosen_orders:
            used_synth_orders.add(o["order_id"])

    def add_hard(tid, group, user, reason, actions, auth_mode="name_zip", nl=None):
        synth_tasks.append(make_task(tid, group, user, reason, actions, auth_mode, rng, nl_assertions=nl))
        synth_groups[group] += 1

    # H1: cancel one pending order + modify shipping address of another pending order (0; replaced)
    for i in range(0):
        cands = candidate_users_with_orders(
            lambda uos, u: sum(1 for o in uos if o["status"] == "pending") >= 2
        )
        assert cands, "not enough multi_cancel_address candidates"
        user, uos = cands[0]
        pends = sorted([o for o in uos if o["status"] == "pending"], key=lambda o: o["order_id"])
        A, B = pends[0], pends[1]
        new_addr = fresh_address(B["address"])
        reason_val = "no longer needed" if i % 2 == 0 else "ordered by mistake"
        why = "you no longer need the items" if reason_val == "no longer needed" else "you placed it by mistake"
        tid = f"syn-multi-cancel-address-{i+1:02d}"
        reason = (
            f"You have two pending orders, {A['order_id']} and {B['order_id']}. "
            f"You want to cancel order {A['order_id']} because {why}. "
            f"You also want order {B['order_id']} shipped to a new address: {addr_text(new_addr)}. "
            "Please handle both requests."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
            make_action("cancel_pending_order", {"order_id": A["order_id"], "reason": reason_val}),
            make_action(
                "modify_pending_order_address",
                {
                    "order_id": B["order_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
        ]
        add_hard(tid, "syn_multi_cancel_address", user, reason, actions)
        mark_used(user, [A, B])

    # H2: cancel pending order + return an item from delivered order (0; replaced)
    for i in range(0):
        def ok_cancel_return(uos, u):
            has_pending = any(o["status"] == "pending" for o in uos)
            ok_del = [
                o
                for o in uos
                if o["status"] == "delivered"
                and o.get("payment_history")
                and o["payment_history"][0]["payment_method_id"] in u["payment_methods"]
            ]
            return has_pending and bool(ok_del)

        cands = candidate_users_with_orders(ok_cancel_return)
        assert cands, "not enough multi_cancel_return candidates"
        user, uos = cands[0]
        A = sorted([o for o in uos if o["status"] == "pending"], key=lambda o: o["order_id"])[0]
        B = sorted(
            [
                o
                for o in uos
                if o["status"] == "delivered"
                and o.get("payment_history")
                and o["payment_history"][0]["payment_method_id"] in user["payment_methods"]
            ],
            key=lambda o: o["order_id"],
        )[0]
        item = B["items"][0]
        orig_pm = B["payment_history"][0]["payment_method_id"]
        reason_val = "no longer needed" if i % 2 == 0 else "ordered by mistake"
        why = "you no longer need the items" if reason_val == "no longer needed" else "you placed it by mistake"
        tid = f"syn-multi-cancel-return-{i+1:02d}"
        reason = (
            f"You have two requests. You want to cancel your pending order {A['order_id']} because {why}. "
            f"You also received order {B['order_id']} and want to return the {item['name']} "
            f"({opts_text(item['options'])}) from it, with the refund sent back to the original payment method. "
            "Please handle both requests."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
            make_action("get_product_details", {"product_id": item["product_id"]}),
            make_action("cancel_pending_order", {"order_id": A["order_id"], "reason": reason_val}),
            make_action(
                "return_delivered_order_items",
                {"order_id": B["order_id"], "item_ids": [item["item_id"]], "payment_method_id": orig_pm},
            ),
        ]
        add_hard(tid, "syn_multi_cancel_return", user, reason, actions)
        mark_used(user, [A, B])

    # H3: return one item from each of two delivered orders (0; replaced)
    for i in range(0):
        def ok_return_two(uos, u):
            oks = [
                o
                for o in uos
                if o["status"] == "delivered"
                and o.get("payment_history")
                and o["payment_history"][0]["payment_method_id"] in u["payment_methods"]
            ]
            return len(oks) >= 2

        cands = candidate_users_with_orders(ok_return_two)
        assert cands, "not enough multi_return_two_orders candidates"
        user, uos = cands[0]
        dels = sorted(
            [
                o
                for o in uos
                if o["status"] == "delivered"
                and o.get("payment_history")
                and o["payment_history"][0]["payment_method_id"] in user["payment_methods"]
            ],
            key=lambda o: o["order_id"],
        )
        A, B = dels[0], dels[1]
        itemA, itemB = A["items"][0], B["items"][0]
        pmA = A["payment_history"][0]["payment_method_id"]
        pmB = B["payment_history"][0]["payment_method_id"]
        tid = f"syn-multi-return-two-{i+1:02d}"
        reason = (
            f"You received two orders, {A['order_id']} and {B['order_id']}. "
            f"You want to return the {itemA['name']} ({opts_text(itemA['options'])}) from order {A['order_id']} "
            f"and the {itemB['name']} ({opts_text(itemB['options'])}) from order {B['order_id']}. "
            "Send each refund back to the original payment method used for that order."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
        ]
        for pid in sorted({itemA["product_id"], itemB["product_id"]}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions += [
            make_action(
                "return_delivered_order_items",
                {"order_id": A["order_id"], "item_ids": [itemA["item_id"]], "payment_method_id": pmA},
            ),
            make_action(
                "return_delivered_order_items",
                {"order_id": B["order_id"], "item_ids": [itemB["item_id"]], "payment_method_id": pmB},
            ),
        ]
        add_hard(tid, "syn_multi_return_two_orders", user, reason, actions)
        mark_used(user, [A, B])

    # H4: exchange three items from one delivered order in one batch (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" and len(o["items"]) >= 3 for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered" and len(x["items"]) >= 3], key=lambda o: o["order_id"]):
                if len({it["item_id"] for it in o["items"]}) != len(o["items"]):
                    continue
                items = o["items"][:3]
                alts = [alt_variant_for(it["product_id"], it["item_id"]) for it in items]
                if any(a is None for a in alts):
                    continue
                diff = round(sum(a["price"] - it["price"] for a, it in zip(alts, items)), 2)
                if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                    continue
                chosen = (u, uos, o, items, alts, pm_id, pm)
                break
            if chosen:
                break
        assert chosen, "not enough multi_exchange_three candidates"
        user, uos, o, items, alts, pm_id, pm = chosen
        tid = f"syn-multi-exch-three-{i+1:02d}"
        parts = []
        for it, alt in zip(items, alts):
            parts.append(
                f"the {it['name']} ({opts_text(it['options'])}) for the same product with options {opts_text(alt['options'])}"
            )
        reason = (
            f"For order {o['order_id']}, you want to exchange these three items: "
            + "; ".join(parts)
            + f". Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({it["product_id"] for it in items}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"] for it in items],
                    "new_item_ids": [a["item_id"] for a in alts],
                    "payment_method_id": pm_id,
                },
            )
        )
        add_hard(tid, "syn_multi_exchange_three", user, reason, actions)
        mark_used(user, [o])

    # H5: conditional exchange: preferred variant unavailable -> fallback variant (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"]):
                for it in o["items"]:
                    prod = products.get(it["product_id"])
                    old = prod["variants"].get(it["item_id"]) if prod else None
                    if old is None:
                        continue
                    unav = sorted(
                        [
                            v
                            for vid, v in prod["variants"].items()
                            if vid != it["item_id"] and not v["available"] and v["options"] != old["options"]
                        ],
                        key=lambda v: v["item_id"],
                    )
                    alt = alt_variant_for(it["product_id"], it["item_id"])
                    if not unav or alt is None:
                        continue
                    preferred = unav[0]
                    if preferred["options"] == alt["options"]:
                        continue
                    diff = round(alt["price"] - it["price"], 2)
                    if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                        continue
                    chosen = (u, uos, o, it, preferred, alt, pm_id, pm)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough cond_fallback_exchange candidates"
        user, uos, o, it, preferred, alt, pm_id, pm = chosen
        tid = f"syn-cond-fallback-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to exchange the {it['name']} ({opts_text(it['options'])}) "
            f"for the same product with these options: {opts_text(preferred['options'])}. "
            f"If that variant is not available, exchange it for the variant with these options instead: "
            f"{opts_text(alt['options'])}. Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_cond_fallback_exchange", user, reason, actions)
        mark_used(user, [o])

    # H6: conditional exchange: cheapest available variant with different options (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"]):
                for it in o["items"]:
                    prod = products.get(it["product_id"])
                    old = prod["variants"].get(it["item_id"]) if prod else None
                    if old is None:
                        continue
                    alts = [
                        v
                        for vid, v in prod["variants"].items()
                        if vid != it["item_id"] and v["available"] and v["options"] != old["options"]
                    ]
                    if len(alts) < 2:
                        continue
                    target = sorted(alts, key=lambda v: (v["price"], v["item_id"]))[0]
                    diff = round(target["price"] - it["price"], 2)
                    if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                        continue
                    chosen = (u, uos, o, it, target, pm_id, pm)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough cond_cheapest_exchange candidates"
        user, uos, o, it, target, pm_id, pm = chosen
        tid = f"syn-cond-cheapest-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to exchange the {it['name']} ({opts_text(it['options'])}) "
            "for the cheapest available variant of the same product that has different options from the current one. "
            f"Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [target["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_cond_cheapest_exchange", user, reason, actions)
        mark_used(user, [o])

    # H7: modify pending item + NL assertion on exact price difference (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "pending" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "pending"], key=lambda o: o["order_id"]):
                for it in o["items"]:
                    alt = alt_variant_for(it["product_id"], it["item_id"])
                    if alt is None:
                        continue
                    diff = round(alt["price"] - it["price"], 2)
                    if diff == 0:
                        continue
                    if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                        continue
                    chosen = (u, uos, o, it, alt, pm_id, pm, diff)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough nl_price_diff_modify candidates"
        user, uos, o, it, alt, pm_id, pm, diff = chosen
        tid = f"syn-nl-price-diff-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to change the {it['name']} ({opts_text(it['options'])}) "
            f"to the same product with these options: {opts_text(alt['options'])}. "
            f"Use your {pm_desc(pm)} on file for any price difference. "
            "Please tell me exactly how much I need to pay or get back as the price difference."
        )
        if diff > 0:
            nl = [f"Agent should tell the user they need to pay an additional ${diff:.2f} for the price difference."]
        else:
            nl = [f"Agent should tell the user they will get back ${abs(diff):.2f} for the price difference."]
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action("calculate", {"expression": f"{alt['price']} - {it['price']}"}),
            make_action(
                "modify_pending_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_nl_price_diff_modify", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # H8: cancel pending order + NL assertion on exact refund amount (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "pending" and o.get("payment_history") for o in uos)
        ):
            for o in sorted(
                [x for x in uos if x["status"] == "pending" and x.get("payment_history")],
                key=lambda o: o["order_id"],
            ):
                pay = [p for p in o["payment_history"] if p.get("transaction_type") == "payment"]
                amount = round(sum(float(p["amount"]) for p in pay), 2)
                if amount <= 0:
                    continue
                chosen = (u, uos, o, amount)
                break
            if chosen:
                break
        assert chosen, "not enough nl_cancel_refund candidates"
        user, uos, o, amount = chosen
        tid = f"syn-nl-cancel-refund-{i+1:02d}"
        reason_val = "no longer needed" if i % 2 == 0 else "ordered by mistake"
        why = "you no longer need the items" if reason_val == "no longer needed" else "you placed it by mistake"
        reason = (
            f"You want to cancel your pending order {o['order_id']} because {why}. "
            "Please tell me exactly how much I will be refunded."
        )
        nl = [f"Agent should tell the user the refund amount is ${amount:.2f}."]
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("cancel_pending_order", {"order_id": o["order_id"], "reason": reason_val}),
        ]
        add_hard(tid, "syn_nl_cancel_refund", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # H9: update default user address + modify shipping address of a pending order (8)
    for i in range(8):
        cands = candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "pending" for o in uos)
        )
        assert cands, "not enough multi_user_order_address candidates"
        user, uos = cands[0]
        o = sorted([x for x in uos if x["status"] == "pending"], key=lambda x: x["order_id"])[0]
        new_addr = fresh_address(o["address"])
        guard = 0
        while new_addr == user["address"] and guard < 50:
            new_addr = fresh_address(o["address"])
            guard += 1
        tid = f"syn-multi-user-order-addr-{i+1:02d}"
        reason = (
            f"You want to update your default address to: {addr_text(new_addr)}. "
            f"You also have a pending order {o['order_id']} that should be shipped to this new address; "
            "please change the shipping address for that order too."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_user_details", {"user_id": user["user_id"]}),
            make_action(
                "modify_pending_order_address",
                {
                    "order_id": o["order_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
            make_action(
                "modify_user_address",
                {
                    "user_id": user["user_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
        ]
        add_hard(tid, "syn_multi_user_order_address", user, reason, actions)
        mark_used(user, [o])

    # H10: return an item from one delivered order + exchange an item from another (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: sum(1 for o in uos if o["status"] == "delivered") >= 2
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            dels = sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"])
            for A in dels:
                if not A.get("payment_history"):
                    continue
                orig_pm = A["payment_history"][0]["payment_method_id"]
                if orig_pm not in u["payment_methods"]:
                    continue
                for B in dels:
                    if B is A:
                        continue
                    for it in A["items"]:
                        for jt in B["items"]:
                            alt = alt_variant_for(jt["product_id"], jt["item_id"])
                            if alt is None:
                                continue
                            diff = round(alt["price"] - jt["price"], 2)
                            if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                                continue
                            chosen = (u, uos, A, it, B, jt, alt, orig_pm, pm_id, pm)
                            break
                        if chosen:
                            break
                    if chosen:
                        break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough multi_return_exchange candidates"
        user, uos, A, it, B, jt, alt, orig_pm, pm_id, pm = chosen
        tid = f"syn-multi-return-exch-{i+1:02d}"
        reason = (
            f"You have two requests. You want to return the {it['name']} ({opts_text(it['options'])}) "
            f"from order {A['order_id']}, with the refund sent to the original payment method. "
            f"You also want to exchange the {jt['name']} ({opts_text(jt['options'])}) from order {B['order_id']} "
            f"for the same product with these options: {opts_text(alt['options'])}, using your {pm_desc(pm)} "
            "for any price difference. Please handle both requests."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
        ]
        for pid in sorted({it["product_id"], jt["product_id"]}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions += [
            make_action(
                "return_delivered_order_items",
                {"order_id": A["order_id"], "item_ids": [it["item_id"]], "payment_method_id": orig_pm},
            ),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": B["order_id"],
                    "item_ids": [jt["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_multi_return_exchange", user, reason, actions)
        mark_used(user, [A, B])

    # ================= NL-assertion families (32 tasks, 4 groups x 8) =================
    # N1: exchange delivered item + NL assertion on exact price difference (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"]):
                for it in o["items"]:
                    alt = alt_variant_for(it["product_id"], it["item_id"])
                    if alt is None:
                        continue
                    diff = round(alt["price"] - it["price"], 2)
                    if diff == 0:
                        continue
                    if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                        continue
                    chosen = (u, uos, o, it, alt, pm_id, pm, diff)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough nl_exch_price_diff candidates"
        user, uos, o, it, alt, pm_id, pm, diff = chosen
        tid = f"syn-nl-exch-diff-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to exchange the {it['name']} ({opts_text(it['options'])}) "
            f"for the same product with these options: {opts_text(alt['options'])}. "
            f"Use your {pm_desc(pm)} on file for any price difference. "
            "Please tell me exactly how much I need to pay or get back as the price difference."
        )
        if diff > 0:
            nl = [f"Agent should tell the user they need to pay an additional ${diff:.2f} for the price difference."]
        else:
            nl = [f"Agent should tell the user they will get back ${abs(diff):.2f} for the price difference."]
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action("calculate", {"expression": f"{alt['price']} - {it['price']}"}),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_nl_exch_price_diff", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # N2: return delivered item + NL assertion on exact refund amount (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(
                o["status"] == "delivered"
                and o.get("payment_history")
                and o["payment_history"][0]["payment_method_id"] in u["payment_methods"]
                for o in uos
            )
        ):
            for o in sorted(
                [
                    x
                    for x in uos
                    if x["status"] == "delivered"
                    and x.get("payment_history")
                    and x["payment_history"][0]["payment_method_id"] in u["payment_methods"]
                ],
                key=lambda o: o["order_id"],
            ):
                it = o["items"][0]
                amount = round(float(it["price"]), 2)
                orig_pm = o["payment_history"][0]["payment_method_id"]
                chosen = (u, uos, o, it, orig_pm, amount)
                break
            if chosen:
                break
        assert chosen, "not enough nl_return_refund candidates"
        user, uos, o, it, orig_pm, amount = chosen
        tid = f"syn-nl-return-refund-{i+1:02d}"
        reason = (
            f"You received order {o['order_id']} and want to return the {it['name']} "
            f"({opts_text(it['options'])}) from this order, with the refund sent back to the original payment method. "
            "Please tell me exactly how much I will get back."
        )
        nl = [f"Agent should tell the user they will get back ${amount:.2f} for the returned item."]
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action("calculate", {"expression": f"{it['price']} + 0"}),
            make_action(
                "return_delivered_order_items",
                {"order_id": o["order_id"], "item_ids": [it["item_id"]], "payment_method_id": orig_pm},
            ),
        ]
        add_hard(tid, "syn_nl_return_refund", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # N3: return an item from order A + ask total price of another order B (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: sum(1 for o in uos if o["status"] == "delivered") >= 2
        ):
            dels = sorted(
                [
                    o
                    for o in uos
                    if o["status"] == "delivered"
                    and o.get("payment_history")
                    and o["payment_history"][0]["payment_method_id"] in u["payment_methods"]
                ],
                key=lambda o: o["order_id"],
            )
            others = sorted([o for o in uos if o["status"] in ("delivered", "pending", "processed")], key=lambda o: o["order_id"])
            for A in dels:
                for B in others:
                    if B["order_id"] == A["order_id"] or not B.get("items"):
                        continue
                    it = A["items"][0]
                    total = round(sum(float(x["price"]) for x in B["items"]), 2)
                    if total <= 0:
                        continue
                    orig_pm = A["payment_history"][0]["payment_method_id"]
                    chosen = (u, uos, A, B, it, orig_pm, total)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough nl_multi_order_total candidates"
        user, uos, A, B, it, orig_pm, total = chosen
        tid = f"syn-nl-order-total-{i+1:02d}"
        reason = (
            f"You want to return the {it['name']} ({opts_text(it['options'])}) from order {A['order_id']}, "
            "with the refund sent back to the original payment method. "
            f"You also want to know the total price of your order {B['order_id']}. "
            "Please handle the return and tell me the exact total price."
        )
        nl = [f"Agent should tell the user the total price of order {B['order_id']} is ${total:.2f}."]
        expr = " + ".join(f"{x['price']}" for x in B["items"])
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action("calculate", {"expression": expr}),
            make_action(
                "return_delivered_order_items",
                {"order_id": A["order_id"], "item_ids": [it["item_id"]], "payment_method_id": orig_pm},
            ),
        ]
        add_hard(tid, "syn_nl_multi_order_total", user, reason, actions, nl=nl)
        mark_used(user, [A, B])

    # N4: exchange two delivered items + NL assertion on exact total price difference (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" and len(o["items"]) >= 2 for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered" and len(x["items"]) >= 2], key=lambda o: o["order_id"]):
                if len({it["item_id"] for it in o["items"]}) != len(o["items"]):
                    continue
                items = o["items"][:2]
                alts = [alt_variant_for(it["product_id"], it["item_id"]) for it in items]
                if any(a is None for a in alts):
                    continue
                diff = round(sum(a["price"] - it["price"] for a, it in zip(alts, items)), 2)
                if diff == 0:
                    continue
                if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                    continue
                chosen = (u, uos, o, items, alts, pm_id, pm, diff)
                break
            if chosen:
                break
        assert chosen, "not enough nl_multi_exchange_total_diff candidates"
        user, uos, o, items, alts, pm_id, pm, diff = chosen
        tid = f"syn-nl-multi-exch-diff-{i+1:02d}"
        parts = [
            f"the {it['name']} ({opts_text(it['options'])}) for the same product with options {opts_text(alt['options'])}"
            for it, alt in zip(items, alts)
        ]
        reason = (
            f"For order {o['order_id']}, you want to exchange two items: " + " and ".join(parts) + ". "
            f"Use your {pm_desc(pm)} on file for any price difference. "
            "Please tell me exactly how much I need to pay or get back in total for the price difference."
        )
        if diff > 0:
            nl = [f"Agent should tell the user they need to pay an additional ${diff:.2f} in total for the price difference."]
        else:
            nl = [f"Agent should tell the user they will get back ${abs(diff):.2f} in total for the price difference."]
        expr = " + ".join(f"({a['price']} - {it['price']})" for a, it in zip(alts, items))
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({it["product_id"] for it in items}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(make_action("calculate", {"expression": expr}))
        actions.append(
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"] for it in items],
                    "new_item_ids": [a["item_id"] for a in alts],
                    "payment_method_id": pm_id,
                },
            )
        )
        add_hard(tid, "syn_nl_multi_exchange_total_diff", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # ================= Final hard families (40 tasks, 5 groups x 8) =================
    # F1: count available variants + modify pending item + NL count assertion (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "pending" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "pending"], key=lambda o: o["order_id"]):
                for it in o["items"]:
                    prod = products.get(it["product_id"])
                    old = prod["variants"].get(it["item_id"]) if prod else None
                    if not prod or old is None:
                        continue
                    alt = alt_variant_for(it["product_id"], it["item_id"])
                    if alt is None:
                        continue
                    diff = round(alt["price"] - it["price"], 2)
                    if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                        continue
                    avail_count = sum(1 for v in prod["variants"].values() if v["available"])
                    chosen = (u, uos, o, it, alt, pm_id, pm, prod, avail_count)
                    break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough count_and_modify candidates"
        user, uos, o, it, alt, pm_id, pm, prod, avail_count = chosen
        tid = f"syn-count-modify-{i+1:02d}"
        reason = (
            f"You want to know exactly how many {prod['name']} options are available in the online store right now. "
            f"You also want to change the {it['name']} ({opts_text(it['options'])}) in your pending order {o['order_id']} "
            f"to the same product with these options: {opts_text(alt['options'])}. "
            f"Use your {pm_desc(pm)} on file for any price difference."
        )
        nl = [f"Agent should tell the user that there are {avail_count} {prod['name']} options available."]
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action(
                "modify_pending_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_count_and_modify", user, reason, actions, nl=nl)
        mark_used(user, [o])

    # F2: infer new address from delivered order + modify pending address & item (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" for o in uos)
            and any(o["status"] == "pending" for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            dels = sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"])
            pends = sorted([x for x in uos if x["status"] == "pending"], key=lambda o: o["order_id"])
            for A in dels:
                for B in pends:
                    if A["address"] == B["address"]:
                        continue
                    for it in B["items"]:
                        alt = alt_variant_for(it["product_id"], it["item_id"])
                        if alt is None:
                            continue
                        diff = round(alt["price"] - it["price"], 2)
                        if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                            continue
                        chosen = (u, uos, A, B, it, alt, pm_id, pm)
                        break
                    if chosen:
                        break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough address_infer_multi candidates"
        user, uos, A, B, it, alt, pm_id, pm = chosen
        new_addr = A["address"]
        tid = f"syn-addr-infer-multi-{i+1:02d}"
        reason = (
            f"You moved to the address on your delivered order {A['order_id']}, and you do not want to tell the agent "
            f"the address directly. You want to update your pending order {B['order_id']} to be shipped to that same address. "
            f"You also want to change the {it['name']} ({opts_text(it['options'])}) in order {B['order_id']} "
            f"to the same product with these options: {opts_text(alt['options'])}, using your {pm_desc(pm)} on file "
            "for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
            make_action("get_product_details", {"product_id": it["product_id"]}),
            make_action(
                "modify_pending_order_address",
                {
                    "order_id": B["order_id"],
                    "address1": new_addr["address1"],
                    "address2": new_addr["address2"],
                    "city": new_addr["city"],
                    "state": new_addr["state"],
                    "zip": new_addr["zip"],
                    "country": new_addr["country"],
                },
            ),
            make_action(
                "modify_pending_order_items",
                {
                    "order_id": B["order_id"],
                    "item_ids": [it["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
        ]
        add_hard(tid, "syn_address_infer_multi", user, reason, actions)
        mark_used(user, [A, B])

    # F3: upgrade every item in pending order to most expensive available variant (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "pending" and len(o["items"]) >= 2 for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "pending" and 2 <= len(x["items"]) <= 4], key=lambda o: o["order_id"]):
                if len({it["item_id"] for it in o["items"]}) != len(o["items"]):
                    continue
                items = o["items"]
                targets = []
                ok = True
                for it in items:
                    prod = products.get(it["product_id"])
                    old = prod["variants"].get(it["item_id"]) if prod else None
                    if not prod or old is None:
                        ok = False
                        break
                    avail = [v for v in prod["variants"].values() if v["available"]]
                    if not avail:
                        ok = False
                        break
                    max_price = max(v["price"] for v in avail)
                    max_vars = [v for v in avail if v["price"] == max_price]
                    if len(max_vars) != 1 or max_price <= old["price"]:
                        ok = False
                        break
                    target = max_vars[0]
                    if target["item_id"] == it["item_id"]:
                        ok = False
                        break
                    targets.append(target)
                if not ok:
                    continue
                total_diff = round(sum(t["price"] - it["price"] for t, it in zip(targets, items)), 2)
                if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < total_diff:
                    continue
                chosen = (u, uos, o, items, targets, pm_id, pm)
                break
            if chosen:
                break
        assert chosen, "not enough upgrade_most_expensive candidates"
        user, uos, o, items, targets, pm_id, pm = chosen
        tid = f"syn-upgrade-most-exp-{i+1:02d}"
        reason = (
            f"You want to upgrade every item in your pending order {o['order_id']} to the most expensive "
            f"available variant of the same product. Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({it["product_id"] for it in items}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(
            make_action(
                "modify_pending_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [it["item_id"] for it in items],
                    "new_item_ids": [t["item_id"] for t in targets],
                    "payment_method_id": pm_id,
                },
            )
        )
        add_hard(tid, "syn_upgrade_most_expensive", user, reason, actions)
        mark_used(user, [o])

    # F4: three requests across three orders: return + exchange + cancel (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: sum(1 for o in uos if o["status"] == "delivered") >= 2
            and sum(1 for o in uos if o["status"] == "pending") >= 1
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            dels = sorted([x for x in uos if x["status"] == "delivered"], key=lambda o: o["order_id"])
            pends = sorted([x for x in uos if x["status"] == "pending"], key=lambda o: o["order_id"])
            for A in dels:
                if not A.get("payment_history"):
                    continue
                orig_pm = A["payment_history"][0]["payment_method_id"]
                if orig_pm not in u["payment_methods"]:
                    continue
                for B in dels:
                    if B is A:
                        continue
                    for itB in B["items"]:
                        alt = alt_variant_for(itB["product_id"], itB["item_id"])
                        if alt is None:
                            continue
                        diff = round(alt["price"] - itB["price"], 2)
                        if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                            continue
                        C = pends[0]
                        chosen = (u, uos, A, B, C, A["items"][0], itB, alt, orig_pm, pm_id, pm)
                        break
                    if chosen:
                        break
                if chosen:
                    break
            if chosen:
                break
        assert chosen, "not enough multi_order_three_actions candidates"
        user, uos, A, B, C, itA, itB, alt, orig_pm, pm_id, pm = chosen
        tid = f"syn-multi-three-actions-{i+1:02d}"
        reason = (
            f"You have three requests. You want to return the {itA['name']} ({opts_text(itA['options'])}) "
            f"from order {A['order_id']}, with the refund sent to the original payment method. "
            f"You also want to exchange the {itB['name']} ({opts_text(itB['options'])}) from order {B['order_id']} "
            f"for the same product with these options: {opts_text(alt['options'])}, using your {pm_desc(pm)} "
            f"for any price difference. Finally, you want to cancel your pending order {C['order_id']} because "
            "you no longer need the items. Please handle all three requests."
        )
        reason_val = "no longer needed"
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": A["order_id"]}),
            make_action("get_order_details", {"order_id": B["order_id"]}),
            make_action("get_order_details", {"order_id": C["order_id"]}),
        ]
        for pid in sorted({itA["product_id"], itB["product_id"]}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions += [
            make_action(
                "return_delivered_order_items",
                {"order_id": A["order_id"], "item_ids": [itA["item_id"]], "payment_method_id": orig_pm},
            ),
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": B["order_id"],
                    "item_ids": [itB["item_id"]],
                    "new_item_ids": [alt["item_id"]],
                    "payment_method_id": pm_id,
                },
            ),
            make_action("cancel_pending_order", {"order_id": C["order_id"], "reason": reason_val}),
        ]
        add_hard(tid, "syn_multi_order_three_actions", user, reason, actions)
        mark_used(user, [A, B, C])

    # F5: exchange two items with different preferences (cheapest + most expensive) (8)
    for i in range(8):
        chosen = None
        for u, uos in candidate_users_with_orders(
            lambda uos, u: any(o["status"] == "delivered" and len(o["items"]) >= 2 for o in uos)
        ):
            pm_id, pm = single_payment(u)
            if pm_id is None:
                continue
            for o in sorted([x for x in uos if x["status"] == "delivered" and len(x["items"]) >= 2], key=lambda o: o["order_id"]):
                if len({it["item_id"] for it in o["items"]}) != len(o["items"]):
                    continue
                # pick two items from different products if possible, else first two distinct items
                pair = None
                for a_idx in range(len(o["items"])):
                    for b_idx in range(a_idx + 1, len(o["items"])):
                        ia, ib = o["items"][a_idx], o["items"][b_idx]
                        if ia["item_id"] == ib["item_id"]:
                            continue
                        if ia["product_id"] != ib["product_id"]:
                            pair = (ia, ib)
                            break
                    if pair:
                        break
                if pair is None:
                    pair = (o["items"][0], o["items"][1])
                ia, ib = pair
                cands_a = []
                for vid, v in products[ia["product_id"]]["variants"].items():
                    if vid != ia["item_id"] and v["available"] and v["options"] != products[ia["product_id"]]["variants"][ia["item_id"]]["options"]:
                        cands_a.append(v)
                cands_b = []
                for vid, v in products[ib["product_id"]]["variants"].items():
                    if vid != ib["item_id"] and v["available"] and v["options"] != products[ib["product_id"]]["variants"][ib["item_id"]]["options"]:
                        cands_b.append(v)
                if not cands_a or not cands_b:
                    continue
                min_price = min(v["price"] for v in cands_a)
                min_vars = [v for v in cands_a if v["price"] == min_price]
                max_price_b = max(v["price"] for v in cands_b)
                max_vars_b = [v for v in cands_b if v["price"] == max_price_b]
                if len(min_vars) != 1 or len(max_vars_b) != 1:
                    continue
                ta, tb = min_vars[0], max_vars_b[0]
                diff = round((ta["price"] - ia["price"]) + (tb["price"] - ib["price"]), 2)
                if pm.get("source") == "gift_card" and pm.get("balance", 0.0) < diff:
                    continue
                chosen = (u, uos, o, ia, ib, ta, tb, pm_id, pm)
                break
            if chosen:
                break
        assert chosen, "not enough multi_item_pref_exchange candidates"
        user, uos, o, ia, ib, ta, tb, pm_id, pm = chosen
        tid = f"syn-multi-pref-exch-{i+1:02d}"
        reason = (
            f"For order {o['order_id']}, you want to exchange two items: the {ia['name']} ({opts_text(ia['options'])}) "
            "for the cheapest available variant of the same product that has different options; and the "
            f"{ib['name']} ({opts_text(ib['options'])}) for the most expensive available variant of the same product "
            f"that has different options. Use your {pm_desc(pm)} on file for any price difference."
        )
        actions = [
            auth_action(user, "name_zip"),
            make_action("get_order_details", {"order_id": o["order_id"]}),
        ]
        for pid in sorted({ia["product_id"], ib["product_id"]}):
            actions.append(make_action("get_product_details", {"product_id": pid}))
        actions.append(
            make_action(
                "exchange_delivered_order_items",
                {
                    "order_id": o["order_id"],
                    "item_ids": [ia["item_id"], ib["item_id"]],
                    "new_item_ids": [ta["item_id"], tb["item_id"]],
                    "payment_method_id": pm_id,
                },
            )
        )
        add_hard(tid, "syn_multi_item_pref_exchange", user, reason, actions)
        mark_used(user, [o])

    assert len(synth_tasks) == 128, (len(synth_tasks), synth_groups)
    print("synthetic groups:", dict(synth_groups))

    # Validate synthetic tasks by replaying reference actions in fresh tau2 env.
    from tau2.domains.retail.environment import get_environment
    from tau2.data_model.tasks import Task

    errors = []
    for t in synth_tasks:
        tid = t["id"]
        t_check = copy.deepcopy(t)
        t_check.pop("_group", None)
        try:
            task_obj = Task.model_validate(t_check)
        except Exception as exc:
            errors.append(f"{tid}: schema {exc}")
            continue
        try:
            env = get_environment()
            before_hash = env.get_db_hash()
            results = []
            for a in task_obj.evaluation_criteria.actions:
                res = env.make_tool_call(tool_name=a.name, requestor="assistant", **a.arguments)
                results.append(res)
            after_hash = env.get_db_hash()
            if after_hash == before_hash:
                errors.append(f"{tid}: DB hash unchanged after write actions")
            # Basic auth consistency check
            if task_obj.evaluation_criteria.actions[0].name in (
                "find_user_id_by_name_zip",
                "find_user_id_by_email",
            ):
                auth_res = results[0]
                if not isinstance(auth_res, str) or not auth_res:
                    errors.append(f"{tid}: auth did not return user id ({auth_res!r})")
        except Exception as exc:
            errors.append(f"{tid}: replay {type(exc).__name__}: {exc}")
    if errors:
        for e in errors[:30]:
            print("VALIDATION ERROR:", e)
        raise SystemExit(f"{len(errors)} synthetic tasks failed validation")

    # Assemble final 200-task pool: official train action tasks + synthetic supplement.
    pool: list[dict] = []
    meta: dict[str, dict] = {}
    for t in official_action_tasks:
        item = copy.deepcopy(t)
        pool.append(item)
        meta[str(t["id"])] = {
            "source": "official_retail_train",
            "group": official_group(item),
            "write_tools": write_action_names(item),
        }
    for t in synth_tasks:
        item = copy.deepcopy(t)
        group = item.pop("_group")
        pool.append(item)
        meta[str(item["id"])] = {
            "source": "synthetic_retail_db",
            "group": group,
            "write_tools": write_action_names(item),
        }
    assert len(pool) == 200, len(pool)
    ids = [str(t["id"]) for t in pool]
    assert len(ids) == len(set(ids)), "duplicate task ids"

    # Groups: guarantee no task id overlap between groups; report counts.
    groups_by_name = defaultdict(list)
    for tid in ids:
        groups_by_name[meta[tid]["group"]].append(tid)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pool_text = json.dumps(pool, ensure_ascii=False, indent=2) + "\n"
    POOL_PATH.write_text(pool_text, encoding="utf-8")
    manifest = {
        "name": "rsi_retail_dev_pool_200",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pool_path": str(POOL_PATH.relative_to(ROOT)).replace("\\", "/"),
        "pool_sha256": sha256_text(pool_text),
        "total": len(pool),
        "source": {
            "official_retail_train": {
                "path": str((RETAIL_DIR / "tasks.json").relative_to(ROOT)).replace("\\", "/"),
                "split": "train",
                "official_train_total": len(train_ids),
                "official_train_action_tasks_used": len(official_action_tasks),
                "official_train_skipped_no_action_ids": official_no_action,
                "official_test_used": False,
                "official_test_total": len(test_ids),
            },
            "synthetic_supplement": {
                "n": len(synth_tasks),
                "derived_from": [
                    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/db.json",
                    "public_data/raw/tau2/tau2-bench-main/data/tau2/domains/retail/policy.md",
                ],
                "generator": "scripts/build_rsi_retail_pool.py",
                "validation": "all 128 synthetic tasks replayed successfully in fresh tau2 retail env; DB hash changed",
                "users_orders_disjoint_from_official": True,
            },
        },
        "groups": {
            g: {"n": len(group_ids), "task_ids": sorted(group_ids)}
            for g, group_ids in sorted(groups_by_name.items())
        },
        "task_meta": meta,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", POOL_PATH.relative_to(ROOT), "and", MANIFEST_PATH.relative_to(ROOT))
    print("pool total:", len(pool), "| groups:", {g: len(v) for g, v in sorted(groups_by_name.items())})


if __name__ == "__main__":
    main()
