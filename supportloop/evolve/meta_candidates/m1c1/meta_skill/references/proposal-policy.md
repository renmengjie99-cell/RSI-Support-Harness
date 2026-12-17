# Proposal policy: map failure clusters to prompt guards

Rules (M0):

- Only propose when `candidate_allowed == true` and `count >= 2`.
- A guard is a small operational reminder appended to the agent system prompt;
  it must not rewrite the domain policy or add tools.
- Prefer concrete action language: name the tool, the preconditions (check
  details / ask confirmation), and the required final tool call.
- Do not encode task ids, order ids, customer names, or answer values in the
  guard message. Generalize across the cluster.

## Guard message templates (machine-readable)

```json
{
  "missing_write_action": {
    "base": "Operational guard: complete every database-changing action the user requests instead of stopping after an explanation. After checking the relevant order/product details and obtaining the user's explicit confirmation, make the required write tool call immediately in your next response. If the user requests multiple changes or actions, you MUST complete all of them before ending the conversation; do not end the conversation with a promise to do it later.",
    "tool_rules": {
      "return_delivered_order_items": "If the user asks to return items from a delivered order, call return_delivered_order_items with order_id, all item_ids, and payment_method_id after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
      "exchange_delivered_order_items": "If the user asks to exchange items from a delivered order, call exchange_delivered_order_items exactly once with order_id, the complete item_ids list and the positionally matching new_item_ids list (each new_item_id must belong to the same product as the item_id at the same position), and payment_method_id after the user confirms. After the user says yes, your next response MUST be the exchange_delivered_order_items tool call; never end the conversation before this tool call succeeds. Do not call the tool with a partial list; if the call returns an error, correct the arguments and retry.",
      "modify_pending_order_items": "If the user asks to change items on a pending order, call modify_pending_order_items once with order_id, all item_ids and matching new_item_ids, and payment_method_id after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
      "modify_pending_order_address": "If the user asks to change the shipping address of a pending order, call modify_pending_order_address with order_id and the full address after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
      "modify_user_address": "If the user asks to change the default user address, call modify_user_address with user_id and the full address after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
      "cancel_pending_order": "If the user asks to cancel a pending order, call cancel_pending_order with order_id and a valid reason after the user confirms."
    },
    "default_tool_rule": "Call the required write tool for the user's request after confirmation."
  },
  "db_mismatch_after_actions": {
    "base": "Operational guard: verify every argument (order_id, item_ids, new_item_ids, payment_method_id, address fields) before the write call and follow the user's exact request.",
    "tool_rules": {},
    "default_tool_rule": "Re-check the tool arguments and retry the correct write action if the state differs."
  },
  "nl_assertion_failed": {
    "base": "Operational guard: after completing the action, explicitly state the exact facts the user asked for (amounts, totals, counts) before ending the conversation.",
    "tool_rules": {},
    "default_tool_rule": "State the required fact explicitly."
  }
}
```
