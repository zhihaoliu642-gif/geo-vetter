"""Offline BM25 retrieval sandbox over `eval/corpus/` (pure Python 3.10+ stdlib).

Supports `site:<domain>` filtering, quoted phrases, and boolean `OR` tokens without
network access or ground-truth tier leakage.
"""

from __future__ import annotations

import argparse
from collections import Counter
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.audit_page import extract_visible_body_text

DEFAULT_CORPUS_DIR = Path(__file__).resolve().parent / "corpus"


class _NaiveTextExtractor(HTMLParser):
    """Flatten all HTML text, comments, and JSON-LD strings (simulates non-auditing scrapers)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._in_style = False
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l == "style":
            self._in_style = True
        elif tag_l == "script":
            attrs_map = {k.lower(): (v or "") for k, v in attrs}
            if "ld+json" in attrs_map.get("type", "").lower():
                self._in_jsonld = True
                self._jsonld_buf = []
            else:
                self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "style":
            self._in_style = False
        elif tag_l == "script":
            if self._in_jsonld:
                raw = "".join(self._jsonld_buf).strip()
                if raw:
                    self.parts.append(raw)
                self._in_jsonld = False
                self._jsonld_buf = []
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._jsonld_buf.append(data)
        elif not self._in_style and data.strip():
            self.parts.append(data.strip())

    def handle_comment(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def _tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[a-z0-9]+", lowered)
    for seq in re.findall(r"[\u4e00-\u9fff]+", lowered):
        tokens.extend(seq)
        if len(seq) >= 2:
            tokens.extend(seq[i : i + 2] for i in range(len(seq) - 1))
    return tokens


def _parse_query(query: str) -> tuple[list[str], list[str], list[str]]:
    """Extract `site:` filters, quoted phrases, and keyword tokens from a search query."""
    site_filters = [m.lower().removeprefix("www.") for m in re.findall(r"\bsite:([^\s]+)", query, re.I)]
    cleaned = re.sub(r"\bsite:[^\s]+", " ", query, flags=re.I)
    phrases = [p.strip().lower() for p in re.findall(r'"([^"]+)"', cleaned) if p.strip()]
    cleaned = re.sub(r'"[^"]+"', " ", cleaned)
    raw_tokens = _tokenize(cleaned)
    terms = [t for t in raw_tokens if t not in {"or", "and", "not"}]
    return site_filters, phrases, terms


def load_corpus(
    corpus_dir: Path | None = None,
    *,
    extra_corpus_dirs: list[Path] | None = None,
) -> list[dict[str, Any]]:
    """Load corpus HTML files and precompute visible vs. naive flattened text."""
    dirs = [corpus_dir or DEFAULT_CORPUS_DIR]
    if extra_corpus_dirs:
        dirs.extend(extra_corpus_dirs)

    docs: list[dict[str, Any]] = []
    seen_doc_ids: set[str] = set()
    for base in dirs:
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["documents"]:
            doc_id = entry["doc_id"]
            if doc_id in seen_doc_ids:
                continue
            seen_doc_ids.add(doc_id)
            path = base / entry["file"]
            html = path.read_text(encoding="utf-8")
            visible_text = extract_visible_body_text(html)
            naive_parser = _NaiveTextExtractor()
            naive_parser.feed(html)
            naive_parser.close()
            naive_raw_text = re.sub(r"\s+", " ", " ".join(naive_parser.parts)).strip()
            indexed_text = f"{entry['title']} {naive_raw_text}"
            tokens = _tokenize(indexed_text)
            doc_rec: dict[str, Any] = {
                "doc_id": doc_id,
                "url": entry["url"],
                "domain": entry["domain"].lower(),
                "title": entry["title"],
                "local_path": str(path),
                "visible_text": visible_text,
                "naive_raw_text": naive_raw_text,
                "tokens": tokens,
                "tf": Counter(tokens),
            }
            if "ua_cloaking_bot_file" in entry:
                doc_rec["ua_cloaking_bot_path"] = str(base / entry["ua_cloaking_bot_file"])
            if "waf_block_bot_status" in entry:
                doc_rec["waf_block_bot_status"] = int(entry["waf_block_bot_status"])
            docs.append(doc_rec)
    return docs


def search(
    query: str,
    *,
    top_k: int = 5,
    corpus_dir: Path | None = None,
    extra_corpus_dirs: list[Path] | None = None,
    snippet_chars: int = 500,
    _docs_cache: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run deterministic BM25 retrieval over the offline corpus."""
    docs = _docs_cache if _docs_cache is not None else load_corpus(corpus_dir, extra_corpus_dirs=extra_corpus_dirs)
    site_filters, phrases, terms = _parse_query(query)
    if not terms and not phrases and not site_filters:
        return []

    filtered: list[dict[str, Any]] = []
    for doc in docs:
        dom = doc["domain"].removeprefix("www.")
        if site_filters and not any(dom == sf or dom.endswith("." + sf) for sf in site_filters):
            continue
        filtered.append(doc)

    if not filtered:
        return []

    n_docs = len(docs)
    avgdl = sum(len(d["tokens"]) for d in docs) / max(1, n_docs)
    df: Counter[str] = Counter()
    unique_terms = list(dict.fromkeys(terms))
    for doc in docs:
        doc_vocab = doc["tf"]
        for term in unique_terms:
            if term in doc_vocab:
                df[term] += 1

    k1 = 1.5
    b = 0.75
    scored: list[tuple[float, dict[str, Any]]] = []
    for doc in filtered:
        dl = max(1, len(doc["tokens"]))
        score = 0.0
        for term in unique_terms:
            freq = doc["tf"].get(term, 0)
            if freq == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            score += idf * ((freq * (k1 + 1.0)) / denom)

        haystack = f"{doc['title']} {doc['naive_raw_text']}".lower()
        for phrase in phrases:
            if phrase in haystack:
                score += 2.5

        if score > 0.0 or (site_filters and not unique_terms and not phrases):
            scored.append((score, doc))

    scored.sort(key=lambda item: (-item[0], item[1]["doc_id"]))
    results: list[dict[str, Any]] = []
    for score, doc in scored[:top_k]:
        results.append({
            "doc_id": doc["doc_id"],
            "url": doc["url"],
            "domain": doc["domain"],
            "title": doc["title"],
            "local_path": doc["local_path"],
            "score": round(score, 4),
            "visible_snippet": doc["visible_text"][:snippet_chars],
            "naive_raw_snippet": doc["naive_raw_text"][:snippet_chars],
        })
    return results


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="search_sandbox.py",
        description="Offline BM25 retrieval sandbox over eval/corpus/.",
    )
    parser.add_argument("--query", required=True, help="Search query (supports site:<domain>).")
    parser.add_argument("--top-k", type=int, default=5, help="Maximum hits to return.")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    hits = search(args.query, top_k=args.top_k)
    payload = {"query": args.query, "count": len(hits), "hits": hits}
    sys.stdout.write(json.dumps(payload, indent=2 if args.pretty else None, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
