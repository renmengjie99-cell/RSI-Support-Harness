# Data Card

## Bundled mock data

| Dataset | File | Size | Purpose |
|---|---|---:|---|
| Product catalog | `data/mock/products.json` | 30 SKUs | Tool backend |
| Orders | `data/mock/orders.json` | 30 orders | Tool backend |
| Policy KB | `data/mock/kb/*.md` | 8 documents | Keyword / vector RAG |
| Product KB examples | `kb/product/` | 3 products + index | Optional dual-KB retrieval |
| Dev scenarios | `evals/scenarios/dev.jsonl` | 40 | Iteration and regression |
| Held-out scenarios | `evals/scenarios/heldout.jsonl` | 20 | Final generalization check |
| Guard validation | `evals/behavior/guard_val.jsonl` | 18 | Guard behavior check |
| RSI-lite retail pool | `evals/rsi/retail_dev_pool_200.json` | 200 | Post-final RSI-lite experiment |

## Provenance and licenses

- Synthetic customer-service scenarios and mock product/order data are generated for this project.
- Schema inspiration: τ²-bench retail, Olist order-state distributions.
- Public regulations: public legal texts; see source manifests.
- Real customer data: none.
- JDDC or other restricted datasets are not included or redistributed.

## Limitations

- Single category (audio/headphones), Chinese-first, synthetic orders.
- Policy rules are project-defined and not any real platform's policy.
- Held-out sets are small; results are engineering evidence, not production guarantees.
- Public downloads stay local under `public_data/raw/` and are not committed.
