"""下载 5 部公开法规全文并转成 Markdown。

来源优先官方站点：
- 中国人大网（npc.gov.cn）
- 国家市场监督管理总局（samr.gov.cn）
- 国家税务总局（chinatax.gov.cn）

raw 文件不进 git；只保留 Markdown/manifest 供 RAG suite 使用。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "public_data" / "raw" / "regulations"
PROCESSED = ROOT / "public_data" / "processed" / "regulations"
MANIFESTS = ROOT / "public_data" / "manifests"

LAWS = [
    {
        "id": "consumer-protection-law",
        "title": "中华人民共和国消费者权益保护法",
        "url": "http://www.npc.gov.cn/npc/c2/c12435/c12488/201905/t20190521_184603.html",
        "source": "中国人大网",
        "effective_date": "2014-03-15（2013修正）",
        "selector": "div#Zoom",
    },
    {
        "id": "e-commerce-law",
        "title": "中华人民共和国电子商务法",
        "url": "http://www.npc.gov.cn/npc/c2/c30834/201905/t20190521_281583.html",
        "source": "中国人大网",
        "effective_date": "2019-01-01",
        "selector": "div#Zoom",
    },
    {
        "id": "personal-information-protection-law",
        "title": "中华人民共和国个人信息保护法",
        "url": "http://www.npc.gov.cn/npc/c2/c30834/202108/t20210820_313088.html",
        "source": "中国人大网",
        "effective_date": "2021-11-01",
        "selector": "div#Zoom",
    },
    {
        "id": "seven-day-return-regulation",
        "title": "网络购买商品七日无理由退货暂行办法",
        "url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_26ca8fe29e184edd899fa0a7a060d935.html",
        "source": "国家市场监督管理总局",
        "effective_date": "2017-03-15（2020-10-23修订）",
        "selector": "div.Three_xilan_07",
    },
    {
        "id": "invoice-management-measures",
        "title": "中华人民共和国发票管理办法",
        "url": "https://shenzhen.chinatax.gov.cn/sztax/zcwj/zcfgk/qtzcfgk/202307/ed6c6c250798604fbe0849100bcb02ca.shtml",
        "source": "国家税务总局（深圳市税务局转载）",
        "effective_date": "2023-07-20（2023修订）",
        "selector": "div#zoomcon",
    },
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_text(text: str) -> str:
    text = text.replace("　", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract(html: bytes, law: dict) -> tuple[str, str]:
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else law["title"]
    container = soup.select_one(law["selector"])
    if container is None:
        # fallback: largest div by text length
        candidates = []
        for element in soup.find_all("div"):
            text = element.get_text("\n", strip=True)
            if text:
                candidates.append((len(text), element))
        if not candidates:
            raise ValueError(f"找不到正文容器：{law['id']}")
        container = max(candidates, key=lambda item: item[0])[1]
    text = clean_text(container.get_text("\n", strip=True))
    return title, text


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    MANIFESTS.mkdir(parents=True, exist_ok=True)

    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest = {
        "generated_at": fetched_at,
        "scope": "5 core public regulations; raw HTML not committed to git",
        "laws": [],
    }
    records = []

    with httpx.Client(
        follow_redirects=True,
        timeout=60,
        headers={"User-Agent": "Mozilla/5.0 CoreCoder-CS-Agent/0.1"},
    ) as client:
        for law in LAWS:
            print(f"[download] {law['id']} <- {law['url']}", flush=True)
            html_path = RAW / "html" / f"{law['id']}.html"
            html_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                response = client.get(law["url"])
                response.raise_for_status()
                html_path.write_bytes(response.content)
                page_title, text = extract(response.content, law)
                if len(text) < 500:
                    raise ValueError(f"正文过短：{len(text)} chars")
            except Exception as exc:  # noqa: BLE001
                print(f"[fail] {law['id']}: {type(exc).__name__}: {exc}", flush=True)
                manifest["laws"].append({**law, "status": "failed", "error": str(exc)})
                continue

            md = (
                "---\n"
                f"id: {law['id']}\n"
                f"title: {law['title']}\n"
                f"source: {law['source']}\n"
                f"url: {law['url']}\n"
                f"effective_date: {law['effective_date']}\n"
                f"fetched_at: {fetched_at}\n"
                "---\n\n"
                f"# {law['title']}\n\n{text}\n"
            )
            md_path = PROCESSED / f"{law['id']}.md"
            md_path.write_text(md, encoding="utf-8")
            record = {
                "id": law["id"],
                "title": law["title"],
                "source": law["source"],
                "url": law["url"],
                "effective_date": law["effective_date"],
                "page_title": page_title,
                "chars": len(text),
                "html_bytes": html_path.stat().st_size,
                "html_sha256": sha256_bytes(html_path.read_bytes()),
                "markdown_path": str(md_path.relative_to(ROOT)),
                "markdown_sha256": sha256_bytes(md.encode("utf-8")),
                "status": "ok",
            }
            records.append(record)
            manifest["laws"].append(record)
            print(f"[ok] {law['id']}: {len(text)} chars -> {md_path}", flush=True)

    jsonl_path = PROCESSED / "regulations.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    manifest_path = MANIFESTS / "regulations_2026-12-11.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[done] {len(records)}/{len(LAWS)} ok", flush=True)
    print(f"[manifest] {manifest_path}", flush=True)


if __name__ == "__main__":
    main()
