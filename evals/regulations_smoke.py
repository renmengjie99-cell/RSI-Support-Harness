"""公开法规 RAG smoke：清洗、按条切块、dense + jieba 短语 hybrid 检索。

用法：
    # dev：调参用（默认 top_k=3 / min_df=3，过滤碎片短语）
    python evals/regulations_smoke.py --split dev \
      --out evals/results/regulations_dev.json

    # 两阶段 + DashScope gte-rerank-v2（只重排 2..K，锁 top1）
    python evals/regulations_smoke.py --split dev --rerank-mode two_stage \
      --gate-margin 0.05 --rerank-backend dashscope --rerank-topk 10 \
      --rerank-lock-top1 --out evals/results/regulations_dev_rerank.json

    # test：冻结配置后只跑一次
    python evals/regulations_smoke.py --split test \
      --out evals/results/regulations_test.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

try:
    import jieba
except ImportError:  # pragma: no cover - 依赖缺失时给出明确提示
    jieba = None

import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rsi_support_harness.rag.embed import HashEmbedder, OpenAICompatEmbedder, cosine  # noqa: E402

BASE = ROOT / "public_data" / "processed" / "regulations"
CACHE = ROOT / "data" / "regulations" / "embeddings_dashscope_v4.npz"
QUERY_CACHE = ROOT / "data" / "regulations" / "queries_dashscope_v4.npz"
HASH_CACHE = ROOT / "data" / "regulations" / "embeddings_hash.npz"
HASH_QUERY_CACHE = ROOT / "data" / "regulations" / "queries_hash.npz"
RERANK_CACHE = ROOT / "data" / "regulations" / "rerank_gte_v2.json"
ARTICLE_RE = re.compile(r"(?m)^\s*(第[一二三四五六七八九十百零〇0-9]+条)\s*")
HEADING_RE = re.compile(r"(?m)^\s*第[一二三四五六七八九十百零〇0-9]+[章节][^\n]*$")
NOISE = {
    "下载pdf版",
    "下载文字版",
    "打印本页",
    "正文下载",
    "分享到：",
    "扫一扫",
    "国家市场监督管理总局规章",
}
CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def cn_to_int(text: str) -> int:
    if text.isdigit():
        return int(text)
    if "十" in text:
        left, _, right = text.partition("十")
        tens = CN_DIGITS.get(left, 1) if left else 1
        ones = CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return CN_DIGITS.get(text, 0)


def read_meta_and_body(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    meta = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            body = parts[2]
            for line in parts[1].splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip()
    body = "\n".join(
        line.strip()
        for line in body.splitlines()
        if line.strip() and line.strip() not in NOISE
    )
    return meta, body


def split_articles(law_id: str, title: str, text: str) -> list[dict]:
    text = HEADING_RE.sub("\n", text)
    parts = ARTICLE_RE.split(text)
    articles = []
    for index in range(1, len(parts), 2):
        heading = parts[index]
        body = parts[index + 1] if index + 1 < len(parts) else ""
        number = cn_to_int(heading[1:-1])
        body = re.sub(r"\s+", " ", body).strip()
        if not body or not number:
            continue
        articles.append(
            {
                "law_id": law_id,
                "title": title,
                "article": number,
                "heading": heading,
                "text": body,
                "citation": f"REG#{law_id}-{number}",
            }
        )
    return articles


# 查询侧先用 jieba 分词，再只对“内容词”做短语组合；这样不会再产生
# “么同/得什/息需”这种跨词边界的字符 bigram 碎片。
STOP_WORDS = {
    "什么", "哪些", "怎么", "如何", "需要", "可以", "应该", "是否",
    "请问", "一下", "这个", "那个", "我们", "他们", "你们", "以及",
    "或者", "并且", "但是", "因为", "所以", "如果", "对于", "关于",
    "进行", "时候", "几天", "几倍", "多少", "有", "是", "的", "了",
    "向", "在", "对", "为", "从", "到", "由", "会", "要", "能",
    "可", "就", "都", "也", "还", "及", "等", "吗", "呢", "吧",
}

# 拒答判断时，这些动作词/泛词不算“法规关键词支持”，否则“如何办理 X”
# 也会因为命中“办理”而被当成可回答。
GENERIC_ABSTAIN_TERMS = {
    "办理", "申请", "购买", "变更", "登记", "生产", "企业", "电话",
    "仲裁", "认证", "预约", "提取", "缴纳", "报名", "挂失", "补办",
    "注销", "换证", "领取", "转移", "查询", "开通", "出售", "服务",
    "使用", "提供", "材料", "手续", "流程", "条件", "信息", "相关",
    "证明", "要求", "规定", "业务", "平台",
}


def content_words(text: str) -> list[str]:
    """jieba 分词后只保留长度 >= 2 的内容词。"""
    words = []
    for word in jieba.lcut(text):
        word = word.strip()
        if len(word) < 2 or word in STOP_WORDS:
            continue
        if not any("一" <= ch <= "鿿" or ch.isalnum() for ch in word):
            continue
        words.append(word)
    return words


def phrase_candidates(query: str, max_words: int = 4) -> list[str]:
    """把相邻内容词拼成 1..max_words 个词的短语候选。"""
    words = content_words(query)
    phrases = []
    for n in range(1, max_words + 1):
        for i in range(0, len(words) - n + 1):
            phrases.append("".join(words[i : i + n]))
    return list(dict.fromkeys(phrases))


def phrase_keyword_scores(
    query: str,
    docs: list[str],
    top_k: int,
    min_df: int = 3,
    max_df_ratio: float = 1.0,
) -> tuple[list[float], list[str]]:
    """取查询里 IDF 最高的 top_k 个短语，按“是否出现”给文档加分。

    这里刻意不用 BM25 的 TF：法规里“七日无理由退货”会在很多长条款里
    反复出现，TF 会把长条款抬得过高；短而聚焦的“商品完好”条款反而被
    淹没。短语二值覆盖更适合做 dense 之后的轻量 rerank。

    min_df 过滤只出现在 0/1/2 篇文档里的候选，避免把分词/短语组合产生
    的偶然片段当成稳定关键词。max_df_ratio 过滤“办理/申请/使用”这类
    过于通用的词，让关键词支持只来自有区分度的短语。
    """
    scored_terms = []
    max_df = max(min_df, int(len(docs) * max_df_ratio))
    for term in phrase_candidates(query):
        df = sum(1 for doc in docs if term in doc)
        if min_df <= df <= max_df:
            scored_terms.append((term, math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))))
    scored_terms.sort(key=lambda item: (-item[1], item[0]))
    selected = scored_terms[:top_k]
    terms = [term for term, _ in selected]
    scores = []
    for doc in docs:
        scores.append(sum(idf for term, idf in selected if term in doc))
    return scores, terms


class DashScopeReranker:
    """DashScope gte-rerank-v2 的轻量封装，带磁盘缓存。"""

    URL = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"

    def __init__(self, model: str = "gte-rerank-v2", cache_path: Path = RERANK_CACHE):
        self.model = model
        self.cache_path = cache_path
        self.api_key = os.getenv("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise RuntimeError("缺少 DASHSCOPE_API_KEY")
        self.cache = {}
        if cache_path.exists():
            try:
                self.cache = json.loads(cache_path.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}

    def _key(self, query: str, docs: list[str]) -> str:
        raw = "\n".join([self.model, query, *docs])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def rerank(self, query: str, docs: list[str]) -> list[dict]:
        key = self._key(query, docs)
        if key in self.cache:
            return self.cache[key]
        body = {
            "model": self.model,
            "input": {"query": query, "documents": docs},
            "parameters": {"return_documents": False, "top_n": len(docs)},
        }
        response = requests.post(
            self.URL,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        results = payload["output"]["results"]
        self.cache[key] = results
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self.cache, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return results


def minmax(scores: list[float]) -> list[float]:
    low, high = min(scores), max(scores)
    if high - low < 1e-9:
        return [0.0] * len(scores)
    return [(score - low) / (high - low) for score in scores]


def two_stage_order(
    vector_scores: list[float],
    keyword_scores: list[float],
    hybrid_scores: list[float],
    gate_margin: float = 0.0,
) -> tuple[list[int], str]:
    """两阶段：默认保 vector top1，满足关键词或 margin 条件时才让 phrase 顶上。

    - keyword rescue：vector top1 关键词分数为 0，phrase top1 有命中；
    - margin rescue：phrase top1 的 combined score 比 vector top1 高出 gate_margin；
    - 其他情况锁 vector top1，避免 test2-01 那类误伤；
    - 第 2/3 名继续按 combined 顺序排，保证 recall@3。
    """
    vector_order = sorted(range(len(vector_scores)), key=lambda i: vector_scores[i], reverse=True)
    combined_order = sorted(range(len(hybrid_scores)), key=lambda i: hybrid_scores[i], reverse=True)
    dense_top = vector_order[0]
    phrase_top = combined_order[0]

    keyword_rescue = (
        keyword_scores[dense_top] == 0 and keyword_scores[phrase_top] > 0
    )
    margin_rescue = (
        gate_margin > 0
        and hybrid_scores[phrase_top] - hybrid_scores[dense_top] >= gate_margin
    )
    if keyword_rescue or margin_rescue:
        top = phrase_top
        reasons = []
        if keyword_rescue:
            reasons.append("keyword")
        if margin_rescue:
            reasons.append("margin")
        reason = "+".join(reasons)
    else:
        top = dense_top
        reason = "lock_vector"
    return [top] + [index for index in combined_order if index != top], reason


DEFAULT_QUERY_FILE = ROOT / "evals" / "regulations_queries_v8.jsonl"


def load_query_bank(path: Path) -> list[dict]:
    """读取 query 集并做 split/group 泄漏检查。"""
    if not path.exists():
        raise SystemExit(f"query 文件不存在: {path}")
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_number} JSON 错误: {exc}") from exc
        records.append(record)

    ids = [record["id"] for record in records]
    if len(ids) != len(set(ids)):
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        raise SystemExit(f"query id 重复: {duplicates}")

    allowed_splits = {"dev", "test", "abstain_dev", "abstain_test"}
    groups_by_split: dict[str, set[str]] = {"dev": set(), "test": set()}
    normalized_queries: dict[str, str] = {}

    for record in records:
        split = record.get("split")
        if split not in allowed_splits:
            raise SystemExit(f"{record['id']}: 非法 split={split!r}")
        if record["answerable"]:
            expected = f"{record['law_id']}-{record['article']}"
            if record.get("expected_doc") != expected:
                raise SystemExit(
                    f"{record['id']}: expected_doc={record.get('expected_doc')!r}，应为 {expected!r}"
                )
            if record.get("group") != expected:
                raise SystemExit(f"{record['id']}: group 必须等于 expected_doc")
            if split not in groups_by_split:
                raise SystemExit(f"{record['id']}: 可回答问题不能使用 split={split}")
            groups_by_split[split].add(expected)
        else:
            if split not in {"abstain_dev", "abstain_test"}:
                raise SystemExit(f"{record['id']}: 拒答题必须使用 abstain_dev/abstain_test")
            if record.get("expected_doc") is not None:
                raise SystemExit(f"{record['id']}: 拒答题 expected_doc 必须为 null")

        normalized = re.sub(r"\s+", "", record["query"])
        if normalized in normalized_queries:
            raise SystemExit(
                f"{record['id']}: 与 {normalized_queries[normalized]} 查询文本重复"
            )
        normalized_queries[normalized] = record["id"]

    overlap = groups_by_split["dev"] & groups_by_split["test"]
    if overlap:
        raise SystemExit(f"dev/test 条款泄漏，以下 group 同时出现在两边: {sorted(overlap)}")
    return records


def build_articles() -> list[dict]:
    articles = []
    for path in sorted(BASE.glob("*.md")):
        meta, body = read_meta_and_body(path)
        law_id = meta.get("id", path.stem)
        title = meta.get("title", path.stem)
        parsed = split_articles(law_id, title, body)
        print(f"[parse] {path.stem}: {len(parsed)} articles", flush=True)
        articles.extend(parsed)
    return articles


def embed_many(embedder, texts: list[str], batch_size: int = 10) -> list[list[float]]:
    vectors = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        vectors.extend(embedder.embed(batch))
        print(f"[embed] {min(start + batch_size, len(texts))}/{len(texts)}", flush=True)
    return vectors


def load_vectors(embedder, texts: list[str], cache_path: Path, label: str) -> np.ndarray:
    digest = hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()
    if cache_path.exists():
        try:
            cached = np.load(cache_path, allow_pickle=True)
            if str(cached["sha"]) == digest:
                print(f"[cache] {label} embeddings", flush=True)
                return cached["vectors"]
        except Exception:
            pass
    vectors = np.asarray(embed_many(embedder, texts), dtype=np.float32)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(cache_path, vectors=vectors, sha=digest)
    return vectors


def evaluate(
    query_items: list[dict],
    article_ids: list[str],
    top_hits: dict[str, list[dict]],
) -> dict:
    hits_at_3 = 0
    mrr_total = 0.0
    citation_top1 = 0
    for item in query_items:
        expected = item["expected_doc"]
        hits = top_hits[item["id"]]
        rank = next(
            (index for index, hit in enumerate(hits, 1) if hit["doc_id"] == expected),
            None,
        )
        hits_at_3 += int(rank is not None)
        mrr_total += (1.0 / rank) if rank else 0.0
        citation_top1 += int(bool(hits) and hits[0]["doc_id"] == expected)
    total = len(query_items)
    return {
        "queries": total,
        "recall_at_3": round(hits_at_3 / total, 4) if total else 0.0,
        "mrr": round(mrr_total / total, 4) if total else 0.0,
        "citation_top1": round(citation_top1 / total, 4) if total else 0.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["dashscope", "hash"], default="dashscope")
    ap.add_argument("--queries", default=str(DEFAULT_QUERY_FILE))
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--out", default="evals/results/regulations_smoke.json")
    ap.add_argument("--min-score", type=float, default=0.60)
    ap.add_argument(
        "--min-specific-keywords",
        type=int,
        default=2,
        help="低于 min_score 时，至少需要几个具体法规词才允许回答",
    )
    ap.add_argument("--keyword-weight", type=float, default=0.20)
    ap.add_argument("--top-keywords", type=int, default=3)
    ap.add_argument("--min-df", type=int, default=3)
    ap.add_argument(
        "--max-df-ratio",
        type=float,
        default=0.3,
        help="关键词候选的最大文档频率比例，过滤过于通用的词",
    )
    ap.add_argument(
        "--rerank-mode",
        choices=["combined", "two_stage"],
        default="combined",
        help="combined=直接按 dense+phrase 排序；two_stage=默认锁 vector top1",
    )
    ap.add_argument(
        "--gate-margin",
        type=float,
        default=0.0,
        help="two_stage 下 combined top1 超过 vector top1 多少分才强制 promote",
    )
    ap.add_argument(
        "--rerank-backend",
        choices=["none", "dashscope"],
        default="none",
        help="dashscope=对 base topK 调 gte-rerank-v2",
    )
    ap.add_argument("--rerank-topk", type=int, default=10)
    ap.add_argument("--rerank-model", default="gte-rerank-v2")
    ap.add_argument(
        "--rerank-lock-top1",
        action="store_true",
        help="reranker 只重排 topK 的 2..K，不改变 base top1",
    )
    args = ap.parse_args()
    if jieba is None:
        raise SystemExit("缺少 jieba：pip install -e '.[evals]'")

    query_file = Path(args.queries)
    bank = load_query_bank(query_file)
    if args.split == "all":
        answer_items = [item for item in bank if item["answerable"]]
        abstention_items = [item for item in bank if not item["answerable"]]
    else:
        answer_items = [
            item for item in bank if item["answerable"] and item["split"] == args.split
        ]
        abstention_items = [
            item
            for item in bank
            if not item["answerable"] and item["split"] == f"abstain_{args.split}"
        ]
    if not answer_items:
        raise SystemExit(f"split={args.split} 没有可回答 query")
    print(
        f"[queries] split={args.split} answerable={len(answer_items)} "
        f"abstention={len(abstention_items)} file={query_file}",
        flush=True,
    )

    articles = build_articles()
    if not articles:
        raise SystemExit("没有解析到法规条款")
    article_ids = [f"{item['law_id']}-{item['article']}" for item in articles]

    if args.backend == "dashscope":
        if not os.getenv("DASHSCOPE_API_KEY"):
            raise SystemExit("缺少 DASHSCOPE_API_KEY")
        embedder = OpenAICompatEmbedder()
    else:
        embedder = HashEmbedder()

    reranker = None
    if args.rerank_backend == "dashscope":
        reranker = DashScopeReranker(model=args.rerank_model)

    article_cache = CACHE if args.backend == "dashscope" else HASH_CACHE
    base_query_cache = QUERY_CACHE if args.backend == "dashscope" else HASH_QUERY_CACHE
    # dev/test 的 query 向量必须分开缓存；否则后一次 split 会覆盖前一次。
    query_cache = base_query_cache.with_name(
        f"{base_query_cache.stem}_{args.split}{base_query_cache.suffix}"
    )
    article_vectors = load_vectors(
        embedder, [item["text"] for item in articles], article_cache, "article"
    )
    all_queries = [item["query"] for item in answer_items + abstention_items]
    query_vectors = load_vectors(embedder, all_queries, query_cache, "query")
    texts = [item["text"] for item in articles]

    vector_hits_by_id: dict[str, list[dict]] = {}
    hybrid_hits_by_id: dict[str, list[dict]] = {}
    keywords_by_id: dict[str, list[str]] = {}
    gate_reasons_by_id: dict[str, str] = {}
    abstention_details = []
    abstained = 0
    rerank_errors = 0

    for query_index, (query, query_vector) in enumerate(zip(all_queries, query_vectors)):
        vector_scores = [cosine(query_vector, vector) for vector in article_vectors]
        keyword_scores, keywords = phrase_keyword_scores(
            query, texts, args.top_keywords, args.min_df, args.max_df_ratio
        )
        dense_norm = minmax(vector_scores)
        keyword_norm = minmax(keyword_scores)
        hybrid_scores = [
            dense_norm[i] + args.keyword_weight * keyword_norm[i]
            for i in range(len(articles))
        ]
        vector_order = sorted(range(len(articles)), key=lambda i: vector_scores[i], reverse=True)
        if args.rerank_mode == "two_stage":
            hybrid_order, gate_reason = two_stage_order(
                vector_scores, keyword_scores, hybrid_scores, args.gate_margin
            )
        else:
            hybrid_order = sorted(
                range(len(articles)), key=lambda i: hybrid_scores[i], reverse=True
            )
            gate_reason = "combined"

        rerank_scores: dict[int, float] = {}
        if reranker is not None and query_index < len(answer_items):
            base_top = hybrid_order[0]
            candidates = hybrid_order[: args.rerank_topk]
            try:
                results = reranker.rerank(query, [texts[i] for i in candidates])
                ranked = sorted(results, key=lambda item: item["relevance_score"], reverse=True)
                reranked = [candidates[item["index"]] for item in ranked]
                rerank_scores = {
                    candidates[item["index"]]: item["relevance_score"] for item in ranked
                }
                chosen = set(reranked)
                hybrid_order = reranked + [i for i in hybrid_order if i not in chosen]
                if args.rerank_lock_top1:
                    hybrid_order = [base_top] + [i for i in hybrid_order if i != base_top]
                    gate_reason = f"{gate_reason}+rerank_lock"
                else:
                    gate_reason = f"{gate_reason}+rerank"
            except Exception as exc:  # 网络/额度失败时回退 base 排序
                rerank_errors += 1
                print(f"[rerank] fallback {query!r}: {exc}", flush=True)

        def make_hit(index: int, score: float) -> dict:
            article = articles[index]
            return {
                "citation": article["citation"],
                "doc_id": article_ids[index],
                "score": round(float(score), 4),
                "text": article["text"],
            }

        vector_hits = [make_hit(i, vector_scores[i]) for i in vector_order[:3]]
        hybrid_hits = [
            make_hit(i, rerank_scores.get(i, hybrid_scores[i])) for i in hybrid_order[:3]
        ]

        if query_index < len(answer_items):
            item = answer_items[query_index]
            vector_hits_by_id[item["id"]] = vector_hits
            hybrid_hits_by_id[item["id"]] = hybrid_hits
            keywords_by_id[item["id"]] = keywords
            gate_reasons_by_id[item["id"]] = gate_reason
        else:
            item = abstention_items[query_index - len(answer_items)]
            top_score = vector_hits[0]["score"]
            specific_keywords = [
                term for term in keywords if term not in GENERIC_ABSTAIN_TERMS
            ]
            ok = (
                top_score < args.min_score
                and len(specific_keywords) < args.min_specific_keywords
            )
            abstained += int(ok)
            abstention_details.append(
                {
                    "id": item["id"],
                    "query": query,
                    "abstained": ok,
                    "top_vector_score": top_score,
                    "keywords": keywords,
                    "specific_keywords": specific_keywords,
                    "vector_hits": vector_hits,
                    "hybrid_hits": hybrid_hits,
                }
            )

    vector_summary = evaluate(answer_items, article_ids, vector_hits_by_id)
    hybrid_summary = evaluate(answer_items, article_ids, hybrid_hits_by_id)

    details = []
    for item in answer_items:
        expected = item["expected_doc"]
        vector_hits = vector_hits_by_id[item["id"]]
        hybrid_hits = hybrid_hits_by_id[item["id"]]
        vector_rank = next(
            (i for i, hit in enumerate(vector_hits, 1) if hit["doc_id"] == expected), None
        )
        hybrid_rank = next(
            (i for i, hit in enumerate(hybrid_hits, 1) if hit["doc_id"] == expected), None
        )
        details.append(
            {
                **item,
                "expected_doc": expected,
                "keywords": keywords_by_id[item["id"]],
                "gate_reason": gate_reasons_by_id[item["id"]],
                "vector_rank": vector_rank,
                "hybrid_rank": hybrid_rank,
                "vector_hits": vector_hits,
                "hybrid_hits": hybrid_hits,
            }
        )
        print(
            f"[{item['id']}] vector_rank={vector_rank} hybrid_rank={hybrid_rank} "
            f"vector_top={vector_hits[0]['doc_id']} hybrid_top={hybrid_hits[0]['doc_id']}",
            flush=True,
        )

    for item in abstention_details:
        print(
            f"[abstain] {item['query']} top={item['top_vector_score']} "
            f"ok={item['abstained']}",
            flush=True,
        )

    payload = {
        "summary": {
            **hybrid_summary,
            "mode": "dense_plus_phrase",
            "backend": args.backend,
            "min_score": args.min_score,
            "keyword_weight": args.keyword_weight,
            "top_keywords": args.top_keywords,
            "min_df": args.min_df,
            "max_df_ratio": args.max_df_ratio,
            "rerank_mode": args.rerank_mode,
            "gate_margin": args.gate_margin,
            "rerank_backend": args.rerank_backend,
            "rerank_topk": args.rerank_topk,
            "rerank_model": args.rerank_model,
            "rerank_lock_top1": args.rerank_lock_top1,
            "rerank_errors": rerank_errors,
            "split": args.split,
            "query_file": str(query_file),
            "min_specific_keywords": args.min_specific_keywords,
            "abstention_total": len(abstention_items),
            "abstention_accuracy": round(abstained / len(abstention_items), 4)
            if abstention_items
            else 0.0,
            "articles_indexed": len(articles),
        },
        "vector_only": vector_summary,
        "details": details,
        "abstention_details": abstention_details,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    print(json.dumps({"vector_only": vector_summary}, ensure_ascii=False, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
