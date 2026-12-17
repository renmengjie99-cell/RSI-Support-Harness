# Handoff and Escalation

## Question

When should the agent stop and hand a conversation to a human, and what structured context should accompany it?

## Design

- `EscalationPolicy` encodes hard and soft escalation rules.
- Stop conditions: max steps, max tool calls, repeated calls, token/context budget.
- Write/escalation tools require confirmation when enabled.
- `HandoffPacket` contains goal, entities, findings, promises, citations, todos, recommended action, escalation reason, and ticket ID.

## Results

| Item | Result |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| Handoff completeness checks | passed |
| Escalation false negatives | monitored and reduced during guard evolution |

## Findings

- Structured handoff cards are more useful than dumping raw transcripts.
- Explicit confirmation prevents accidental escalation/create-ticket side effects.
- FSM transitions make it impossible to run tools while awaiting confirmation.

## Limits

- Handoff quality is judged by rule checks, not real human agent acceptance.
- Mock ticket backend, not a real CRM.
