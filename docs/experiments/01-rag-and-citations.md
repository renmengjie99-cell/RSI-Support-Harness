# RAG and Citations

## Question

Can policy answers be grounded in retrievable evidence with traceable citations instead of model memory?

## Design

- Policy KB: `data/mock/kb/*.md` (8 documents).
- Backends: keyword baseline and local vector store; optional DashScope `text-embedding-v4` embedder.
- Chunk metadata: `chunk_id`, title, source, effective date.
- Answer contract: policy claims must cite `[KB#<chunk_id>]`.
- Product knowledge uses a separate `P#...` prefix (see `docs/design/dual-kb.md`).

## Results

| Check | Result |
|---|---:|
| Internal RAG recall@3 dev | 100% (30/30) |
| Internal RAG recall@3 held-out | 100% (30/30) |
| Citation final audit | 37/37 = 100% |
| Refusal final audit | 15/15 = 100% |
| Public regulations recall@3 | 97.5% |
| Public regulations top1 | 95.0% |
| Public regulations abstention | 15/15 = 100% |

Public regulations used a dense + jieba phrase hybrid with a two-stage gate and three identical runs.

## Findings

- Keyword retrieval is adequate for a small synthetic KB, but vector retrieval is required for paraphrase and long legal clauses.
- Hard gating on evidence coverage prevents confident answers without retrieved support.
- Citation audit caught missing or mismatched chunk IDs early; final audit passed.

## Limits

- Synthetic KB is small; regulation corpus is five core laws / 307 clauses.
- Public regulations score is a local suite, not an official legal-QA leaderboard.
