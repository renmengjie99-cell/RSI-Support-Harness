# Dual-KB Design

RSI Closed-Loop Support Harness separates two knowledge sources:

| Knowledge base | Content | Primary use | Citation prefix |
|---|---|---|---|
| Policy KB (`data/mock/kb/*.md`) | Return, shipping, warranty, invoice, price protection, privacy, escalation rules | Policy answers and RAG retrieval | `KB#...` |
| Product KB (`kb/product/*.json`) | Product specifications, attributes, and reference prices | Product discovery and cross-checking | `P#...` |

## Synchronization

- Product metadata is generated from `data/mock/products.json` into `kb/product/` with `scripts/sync_product_knowledge.py`.
- Product KB evidence is advisory; live price and stock must still come from `query_product`.
- A product hit can be attached to the context as a structured block, while policy hits remain RAG chunks.

## Why two KBs

- Policy text is long-form and retrieved by chunk similarity.
- Product attributes are structured and better matched by SKU/title keyword or vector retrieval.
- Splitting them avoids mixing policy clauses with product specifications and keeps citation prefixes unambiguous.

The optional `SearchProductKBTool` (`search_product_kb`) is not part of the core four-tool set and does not change main benchmark results.
