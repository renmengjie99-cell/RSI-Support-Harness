# Document Domain Pack

## Goal

Demonstrate that the same harness can serve a second domain without changing the core loop.

## Pipeline

- Upload / load documents.
- Parse and chunk text into a local vector store.
- Retrieve with `DOC#` citations.
- Summarize, question-answer, and export.

## Results

| Item | Result |
|---|---:|
| Document domain evaluation | 10/10 |
| Citation style | `DOC#...` |
| Reuse of core harness | yes: same Agent loop, tools, permissions, context |

## Findings

- Domain packs should provide prompts, tools, stores, and evaluation; governance stays shared.
- Structured citation prefixes (`KB#`, `P#`, `DOC#`) keep evidence sources distinguishable.

## Limits

- Small example corpus; not a document-AI benchmark.
- Demo uses local files; no OCR or large-scale ingestion.
