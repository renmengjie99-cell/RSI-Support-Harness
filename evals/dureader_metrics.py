"""Small Chinese answer/evidence metrics for the DuReader smoke.

These are deliberately simple and deterministic:
- token F1 for reader answers against one or more references;
- answer-token coverage for deciding whether a retrieved passage contains
  the reference answer, instead of relying only on a noisy gold paragraph id.
"""

from __future__ import annotations

import re
from collections import Counter

import jieba

_PUNCT = set("，。！？；：、“”‘’（）【】《》,.!?;:\"'()[]{}<>\\/|-— \t\n\r")


def tokens(text: str) -> list[str]:
    return [
        token.strip()
        for token in jieba.lcut(text or "")
        if token.strip() and token.strip() not in _PUNCT
    ]


def token_f1(prediction: str, references: list[str]) -> float:
    pred_tokens = tokens(prediction)
    if not pred_tokens:
        return 0.0
    best = 0.0
    for reference in references:
        ref_tokens = tokens(reference)
        if not ref_tokens:
            continue
        common = Counter(pred_tokens) & Counter(ref_tokens)
        overlap = sum(common.values())
        if overlap == 0:
            continue
        precision = overlap / len(pred_tokens)
        recall = overlap / len(ref_tokens)
        best = max(best, 2 * precision * recall / (precision + recall))
    return round(best, 4)


def answer_coverage(passage: str, references: list[str]) -> float:
    """Fraction of reference answer tokens present in a passage."""
    passage_tokens = set(tokens(passage))
    if not passage_tokens:
        return 0.0
    best = 0.0
    for reference in references:
        ref_tokens = tokens(reference)
        if not ref_tokens:
            continue
        covered = sum(1 for token in ref_tokens if token in passage_tokens)
        best = max(best, covered / len(ref_tokens))
    return round(best, 4)


def normalize_answer(text: str) -> str:
    return re.sub(r"\s+", "", text or "").strip().lower()


def exact_match(prediction: str, references: list[str]) -> bool:
    pred = normalize_answer(prediction)
    return bool(pred) and any(pred == normalize_answer(ref) for ref in references)
