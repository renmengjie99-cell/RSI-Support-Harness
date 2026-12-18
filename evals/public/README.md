# Public benchmark layer

This directory holds the public benchmark layer. Public datasets are not redistributed in this repository.

- Raw downloads stay under `public_data/raw/` (gitignored).
- Rebuild local suites with `scripts/prepare_public_data.py` and `scripts/build_public_suite.py`.
- Final scores are documented in `docs/public-scorecard.md`; archived summaries are under `evals/results/public/`.

Public results are reported separately from the internal benchmark and are never merged into a composite score.
