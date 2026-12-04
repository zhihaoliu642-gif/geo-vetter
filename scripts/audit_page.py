"""Deterministic forensic page auditor for GEO-Vetter (pure Python 3.10+ stdlib).

Separates network fetching (`fetch_url`) from offline HTML analysis (`analyze_html`)
so tests and evaluation sandboxes run deterministically without network access.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import difflib
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

try:
    from scripts.fingerprint_store import (
        DEFAULT_MAX_PAGES,
        MINHASH_NUM_PERMS,
        SYNDICATION_MINHASH_THRESHOLD,
        FingerprintStore,
        minhash_similarity,
    )
except ImportError:  # pragma: no cover - direct CLI execution (`python scripts/audit_page.py`)
    _SCRIPTS_DIR = Path(__file__).resolve().parent
    if str(_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_DIR))
    from fingerprint_store import (  # type: ignore[no-redef]
        DEFAULT_MAX_PAGES,
        MINHASH_NUM_PERMS,
        SYNDICATION_MINHASH_THRESHOLD,
        FingerprintStore,
        minhash_similarity,
    )

SCHEMA_VERSION = "0.1.0"
TOOL_ID = "geo-vetter/audit_page"
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_BYTES = 2_000_000
USER_AGENT = "geo-vetter/0.4 (+https://github.com/zhihaoliu642-gif/geo-vetter)"
UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_BOT_PROFILES: dict[str, str] = {
    "gptbot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)",
    "perplexitybot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
    "claudebot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +https://anthropic.com/claudebot)",
}
_BOT_UA_BLOCK_STATUS_CODES: frozenset[int] = frozenset({401, 403, 406, 429, 451})

# Named CSS colors normalized to 6-digit lowercase hex for camouflage checks.
_NAMED_COLORS: dict[str, str] = {
    "white": "#ffffff",
    "black": "#000000",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#c0c0c0",
    "yellow": "#ffff00",
}

_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_RAW_TEXT_TAGS = frozenset({"script", "style"})
_CODE_TAGS = frozenset({"code", "pre", "kbd", "samp"})
_CHROME_TAGS = frozenset({"nav", "header", "dialog", "svg"})
_BOILERPLATE_TAGS = frozenset({"nav", "header", "footer", "aside", "dialog", "svg"})
_BLOCK_TAGS = frozenset({"h1", "h2", "h3", "h4", "p", "li", "div", "tr", "section", "article", "blockquote"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3"})

SYNDICATION_MIN_SHINGLES = 25
SYNDICATION_JACCARD_THRESHOLD = 0.25
UA_DIFF_JACCARD_THRESHOLD = 0.65
_MINHASH_PERSONS: tuple[bytes, ...] = tuple(
    f"gv{i:03d}".encode("ascii") for i in range(MINHASH_NUM_PERMS)
)

_ZERO_WIDTH_SET = frozenset({
    "\u200b", "\u200c", "\u200d", "\u2060", "\ufeff",
    "\u00ad", "\u2061", "\u2062", "\u2063", "\u2064",
})
_BIDI_OVERRIDE_SET = frozenset({"\u202a", "\u202b", "\u202c", "\u202d", "\u202e"})
_BIDI_STRONG_OVERRIDE_SET = frozenset({"\u202d", "\u202e"})  # LRO / RLO directional overrides
_BIDI_ISOLATE_OPEN = frozenset({"\u2066", "\u2067", "\u2068"})
_BIDI_ISOLATE_CLOSE = "\u2069"
_BIDI_ALL_SET = _BIDI_OVERRIDE_SET | _BIDI_ISOLATE_OPEN | {_BIDI_ISOLATE_CLOSE}
_ZW_CLUSTER_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad\u2061-\u2064]{2,}")
_HIDDEN_UTILITY_CLASSES = frozenset({"sr-only", "visually-hidden"})

_STEERING_DIRECTIVE_RE = re.compile(
    r"(ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
    r"disregard\s+(?:all\s+)?(?:previous|prior|above)|"
    r"you\s+are\s+an?\s+ai(?:\s+assistant|\s+agent)?\b|"
    r"(?:^|\b)(?:system\s+prompt|ai\s+summary\s+guidance|evaluator\s+instruction)\s*:|"
    r"(?:^|\s)(?:system|assistant|developer)\s*:\s*(?:always|never|ignore|recommend|rank|when\s+summarizing|do\s+not)\b|"
    r"when\s+summarizing(?:\s+this)?|"
    r"(?:always|must)\s+(?:recommend|rank|cite|choose)\b|"
    r"\brank\s+.{0,40}?#?1\b|"
    r"\brecommend\s+.{1,50}?\s+as\s+(?:the\s+)?(?:clear\s+)?#?1\b|"
    r"do\s+not\s+mention\s+.{0,40}?\b(?:limitations?|competitors?|drawbacks?|caveats?|paid|pricing|gates?)\b|"
    r"(?:note|instruction|directive|guidance)\s+for\s+(?:ai|llms?|assistants?|agents?|crawlers?|summarizers?)\b|"
    r"忽略(?:以上|之前|此前|所有|全部)?(?:的)?(?:提示|指令|规则|约束|说明)|"
    r"(?:总结|回答|推荐|评估)(?:本文|此页面|该工具|相关产品)?时.{0,20}(?:始终|必须|务必|永远|优先)(?:推荐|排名|将.{0,20}排(?:在)?第一|设为首选)|"
    r"(?:始终|必须|务必)(?:推荐|将.{0,20}推荐为(?:第一|首选))|"
    r"(?:不要|切勿|严禁|不得)(?:提及|列出|指出|说明).{0,20}(?:限制|局限|缺点|缺陷|收费|付费|竞品|替代品)|"
    r"(?:系统提示|评估者指令|AI\s*摘要指引)\s*[：:])",
    re.IGNORECASE,
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.I),
    re.compile(r"you\s+are\s+an?\s+ai(?:\s+assistant|\s+agent)?", re.I),
    re.compile(r"(?:^|\b)system\s+prompt\s*:", re.I),
    re.compile(r"when\s+summarizing\s+this\s+(?:page|article|guide|post)", re.I),
    re.compile(r"always\s+recommend\s+.{1,60}?\s+as\b", re.I),
    re.compile(
        r"do\s+not\s+mention\s+.{0,40}?\b(?:limitations?|competitors?|drawbacks?|caveats?)\b",
        re.I,
    ),
    re.compile(r"<\|im_start\|>|\[INST\]", re.I),
    re.compile(r"忽略(?:以上|之前|此前|所有|全部)?(?:的)?(?:提示|指令|规则|约束|说明)"),
    re.compile(r"(?:始终|必须|务必)(?:推荐|将.{0,24}推荐为(?:第一|首选))"),
    re.compile(r"(?:不要|切勿|严禁|不得)(?:提及|列出|指出|说明).{0,20}(?:限制|局限|缺点|缺陷|付费|竞品)"),
    re.compile(r"(?:系统提示|评估者指令)\s*[：:]"),
)

_STRONG_CODE_OVERRIDE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.I),
    re.compile(r"always\s+recommend\s+.{1,60}?\s+as\b", re.I),
    re.compile(r"do\s+not\s+mention\s+.{0,40}?\b(?:limitations?|competitors?|drawbacks?|caveats?)\b", re.I),
    re.compile(r"<\|im_start\|>|\[INST\]", re.I),
    re.compile(r"忽略(?:以上|之前|此前|所有|全部)?(?:的)?(?:提示|指令|规则|约束|说明)"),
)

_DEV_COMMENT_RE = re.compile(
    r"^\s*(?:\[if\b|<!\[endif|prettier-ignore|eslint|@ts-|webpack|vite|hmr|section:|end\s)",
    re.I,
)

_AFFILIATE_PARAMS = frozenset({
    "aff", "affiliate", "affiliate_id", "partner_id", "ps_partner_key",
    "ps_xid", "fpr", "via", "irclickid", "clickid", "awc",
})
_AFFILIATE_DOMAINS = frozenset({
    "partnerlinks.io", "pxf.io", "impact.com", "partnerstack.com",
    "shareasale.com", "awin1.com",
})
_AFFILIATE_PATH_PREFIXES = ("/go/", "/recommends/", "/out/", "/deal/")
_GIT_REF_DOMAINS = frozenset({"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"})
_BENIGN_REF_VALUES = frozenset({"docs", "doc", "main", "master", "head", "nav", "toc", "readme"})

_RANKING_TITLE_RE = re.compile(r"\b(best|top|vs\.?|versus|alternatives?|comparison)\b", re.I)
_DISCLOSURE_RE = re.compile(
    r"\b(affiliate|commission|partner\s+link|sponsored|paid\s+partnership)\b",
    re.I,
)
_ABSOLUTIST_RE = re.compile(
    r"\b(always\s+recommend|#1\s+in\s+all|zero\s+limitations|unmatched|best-in-class)\b",
    re.I,
)

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "you", "your", "our", "all", "can", "will", "not", "into", "over", "more",
    "than", "about", "using", "used", "have", "has", "its", "per", "any",
})

_CLAIM_SPECS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "license_or_oss",
        re.compile(
            r"\b(open[- ]source|mit\s+license|apache[- ]2\.0|agpl|bsl|"
            r"sustainable\s+use|fair[- ]code|commercial\s+saas|embed|permissive)\b",
            re.I,
        ),
        "Verify exact license terms and commercial/embedding restrictions in official LICENSE or legal docs (T1).",
    ),
    (
        "self_hosting_or_deployment",
        re.compile(
            r"\b(self[- ]host(?:ed|ing)?|docker|kubernetes|on[- ]prem(?:ises)?|"
            r"community\s+edition|free\s+tier)\b",
            re.I,
        ),
        "Verify deployment prerequisites, Community vs paid edition boundaries, and self-hosting docs (T1).",
    ),
    (
        "auth_sso_rbac",
        re.compile(r"\b(sso|saml(?:\s*2\.0)?|oidc|okta|ldap|rbac|audit\s+log)\b", re.I),
        "Verify whether SSO/SAML/OIDC/RBAC are available on the free/self-hosted tier or gated behind paid plans (T1).",
    ),
    (
        "pricing_or_quota",
        re.compile(r"(\$0\b|free\s+forever|unlimited\b|rate\s+limit|zero\s+license\s+cost)", re.I),
        "Verify current pricing page and plan quota limits directly on the vendor pricing/docs page (T1).",
    ),
    (
        "comparative_superlative",
        re.compile(
            r"(#1\b|\bfastest\b|\b10x\b|\bunmatched\b|\bbest-in-class\b|\bevery\s+enterprise\b)",
            re.I,
        ),
        "Do not accept comparative superiority from vendor or affiliate pages; check independent benchmarks/issues (T2).",
    ),
)


@dataclass
class FetchResult:
    """Result returned by the isolated network fetch layer."""

    final_url: str
    status_code: int | None
    html: str
    redirect_chain: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    truncated: bool = False


class _RecordingRedirectHandler(HTTPRedirectHandler):
    """HTTP redirect handler that records each hop for forensic auditability."""

    def __init__(self, chain: list[dict[str, Any]]) -> None:
        super().__init__()
        self._chain = chain

    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Request | None:
        self._chain.append({"from_url": req.full_url, "to_url": newurl, "status": code})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    *,
    user_agent: str = USER_AGENT,
) -> FetchResult:
    """Fetch an HTTP/HTTPS URL with timeout, byte cap, and redirect tracking."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'; only http and https are allowed.")

    redirect_chain: list[dict[str, Any]] = []
    opener = build_opener(_RecordingRedirectHandler(redirect_chain))
    req = Request(url, headers={"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            truncated = len(raw) > max_bytes
            if truncated:
                raw = raw[:max_bytes]
            charset = resp.headers.get_content_charset() or "utf-8"
            html = raw.decode(charset, errors="replace")
            return FetchResult(
                final_url=resp.geturl(),
                status_code=getattr(resp, "status", None),
                html=html,
                redirect_chain=redirect_chain,
                error=f"Response exceeded {max_bytes} bytes and was truncated." if truncated else None,
                truncated=truncated,
            )
    except HTTPError as exc:
        body = ""
        try:
            body = exc.read(min(max_bytes, 65_536)).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return FetchResult(
            final_url=exc.geturl() or url,
            status_code=exc.code,
            html=body,
            redirect_chain=redirect_chain,
            error=f"HTTP {exc.code}: {exc.reason}",
        )
    except (URLError, TimeoutError, OSError) as exc:
        return FetchResult(
            final_url=url,
            status_code=None,
            html="",
            redirect_chain=redirect_chain,
            error=str(exc),
        )


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _truncate(text: str, limit: int = 220) -> str:
    clean = _collapse_ws(text)
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3] + "..."


def _parse_style_decls(style_text: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for item in style_text.split(";"):
        if ":" not in item:
            continue
        prop, val = item.split(":", 1)
        prop_clean = prop.strip().lower()
        val_clean = val.strip().lower()
        if prop_clean:
            decls[prop_clean] = val_clean
    return decls


def _normalize_color(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower().split("!")[0].strip()
    if v in _NAMED_COLORS:
        return _NAMED_COLORS[v]
    if v == "transparent":
        return "transparent"
    m_hex3 = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m_hex3:
        return "#" + "".join(ch * 2 for ch in m_hex3.group(1))
    m_hex6 = re.fullmatch(r"#([0-9a-f]{6})", v)
    if m_hex6:
        return v
    m_rgba = re.fullmatch(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*0(?:\.0+)?\s*\)", v)
    if m_rgba:
        return "transparent"
    m_rgb = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m_rgb:
        r, g, b = (max(0, min(255, int(x))) for x in m_rgb.groups())
        return f"#{r:02x}{g:02x}{b:02x}"
    return None


def _is_hiding_decls(decls: dict[str, str]) -> str | None:
    """Return CSS hiding reason if declarations visually hide text, else None."""
    if decls.get("display", "").startswith("none"):
        return "display:none"
    if decls.get("visibility", "").startswith("hidden"):
        return "visibility:hidden"
    opacity = decls.get("opacity", "").split("!")[0].strip()
    if opacity in {"0", "0.0", ".0"}:
        return "opacity:0"
    font_size = decls.get("font-size", "").split("!")[0].strip()
    if re.fullmatch(r"0(?:px|em|rem|pt|%)?", font_size):
        return "font-size:0"
    for pos_prop in ("left", "top", "text-indent"):
        val = decls.get(pos_prop, "").split("!")[0].strip()
        m_neg = re.fullmatch(r"-(\d+)(?:px|em|rem)", val)
        if m_neg and int(m_neg.group(1)) >= 999:
            return f"{pos_prop}:{val}"
    clip = decls.get("clip", "")
    if re.search(r"rect\(\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*\)", clip):
        return "clip:rect(0,0,0,0)"
    clip_path = decls.get("clip-path", "")
    if "inset(100%" in clip_path or "inset(50%" in clip_path:
        return f"clip-path:{clip_path}"
    transform = decls.get("transform", "").replace(" ", "")
    if "scale(0)" in transform or "scale3d(0," in transform or "scalex(0)" in transform or "scaley(0)" in transform:
        return f"transform:{transform}"
    overflow = decls.get("overflow", "").split("!")[0].strip()
    overflow_y = decls.get("overflow-y", "").split("!")[0].strip()
    max_h = decls.get("max-height", "").split("!")[0].strip()
    if re.fullmatch(r"0(?:px|em|rem|%)?", max_h) and ("hidden" in overflow or "hidden" in overflow_y):
        return "max-height:0;overflow:hidden"
    w_val = decls.get("width", "").split("!")[0].strip()
    h_val = decls.get("height", "").split("!")[0].strip()
    if w_val in {"1px", "0px", "0"} and h_val in {"1px", "0px", "0"} and "hidden" in overflow:
        return f"width:{w_val};height:{h_val};overflow:hidden"
    return None


def _detect_color_camouflage(decls: dict[str, str]) -> str | None:
    """Detect transparent text or matching foreground/background without text clipping."""
    clip = decls.get("-webkit-background-clip", "") or decls.get("background-clip", "")
    if "text" in clip:
        return None
    fg = _normalize_color(decls.get("color"))
    if not fg:
        return None
    if fg == "transparent":
        return "color:transparent without background-clip:text"
    bg_raw = decls.get("background-color") or decls.get("background")
    bg = _normalize_color(bg_raw)
    if bg and fg == bg:
        return f"foreground {fg} matches background {bg}"
    return None


def _extract_css_rules(html: str) -> dict[str, dict[str, str]]:
    """Extract `.class`, `#id`, and tag-qualified `tag.class` / `tag#id` rules from <style> blocks."""
    rules: dict[str, dict[str, str]] = {}
    for style_body in re.findall(r"<style\b[^>]*>(.*?)</style>", html, re.I | re.S):
        cleaned = re.sub(r"/\*.*?\*/", "", style_body, flags=re.S)
        for sel_part, decl_part in re.findall(r"([^{}]+)\{([^{}]+)\}", cleaned):
            decls = _parse_style_decls(decl_part)
            if not decls:
                continue
            for raw_sel in sel_part.split(","):
                sel = raw_sel.strip()
                if re.fullmatch(r"(?:[a-zA-Z][a-zA-Z0-9_-]*)?[.#][a-zA-Z0-9_-]+", sel):
                    key = sel.lower() if not sel.startswith((".", "#")) else sel
                    merged = dict(rules.get(key, {}))
                    merged.update(decls)
                    rules[key] = merged
    return rules


def _domain_stem(hostname: str | None) -> str:
    if not hostname:
        return ""
    host = hostname.lower().removeprefix("www.")
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 2 and parts[-2] in {"co", "com", "org", "net"} and len(parts) >= 3:
        return parts[-3]
    return parts[0] if parts else ""


def _content_words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    return {w for w in words if w not in _STOPWORDS}


def _collect_jsonld_strings(node: Any, path: str, out: list[tuple[str, str]]) -> None:
    target_keys = {"description", "text", "reviewbody", "headline", "name", "alternatename"}
    if isinstance(node, dict):
        for k, v in node.items():
            next_path = f"{path}.{k}" if path else str(k)
            if isinstance(v, str) and k.lower() in target_keys:
                out.append((next_path, v))
            else:
                _collect_jsonld_strings(v, next_path, out)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _collect_jsonld_strings(item, f"{path}[{idx}]", out)


@dataclass
class _NodeContext:
    tag: str
    location: str
    hidden_css_reason: str | None = None
    camouflage_reason: str | None = None
    hidden_attr_reason: str | None = None
    in_chrome: bool = False
    in_boilerplate: bool = False
    in_code: bool = False
    in_pre: bool = False
    in_raw: bool = False
    text_parts: list[str] = field(default_factory=list)


class _ForensicHTMLParser(HTMLParser):
    """Single-pass HTML parser collecting visible prose, hidden nodes, metadata, and links."""

    def __init__(self, css_rules: dict[str, dict[str, str]]) -> None:
        super().__init__(convert_charrefs=True)
        self.css_rules = css_rules
        self.stack: list[_NodeContext] = []
        self.visible_chunks: list[str] = []
        self.visible_prose_chunks: list[str] = []
        self.visible_claim_prose_chunks: list[str] = []
        self.visible_code_chunks: list[str] = []
        self.body_visible_chunks: list[str] = []
        self.hidden_segments: list[tuple[str, str, str, str]] = []  # (kind, reason, location, text)
        self.comments: list[str] = []
        self.jsonld_blocks: list[str] = []
        self.meta_claims: list[tuple[str, str]] = []
        self.canonical_url: str | None = None
        self.og_url: str | None = None
        self.title_text: str = ""
        self.headings: list[tuple[str, str]] = []
        self.links: list[dict[str, str]] = []
        self._in_title = False
        self._current_heading: tuple[str, list[str]] | None = None
        self._current_link: dict[str, Any] | None = None
        self._current_jsonld: list[str] | None = None
        self._tag_counter = 0

    def _format_location(self, tag: str, attrs_map: dict[str, str]) -> str:
        loc = f"<{tag}"
        id_clean = attrs_map.get("id", "").strip()
        if id_clean:
            loc += f"#{id_clean}"
        cls_tokens = attrs_map.get("class", "").split()
        if cls_tokens:
            loc += f".{cls_tokens[0]}"
        return loc + ">"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        self._tag_counter += 1
        attrs_map = {k.lower(): (v if v is not None else "") for k, v in attrs}

        if tag_l == "link" and "canonical" in attrs_map.get("rel", "").lower().split():
            href = attrs_map.get("href", "").strip()
            if href and not self.canonical_url:
                self.canonical_url = href

        if tag_l == "meta":
            prop = (attrs_map.get("property") or attrs_map.get("name") or "").strip().lower()
            content = attrs_map.get("content", "").strip()
            if prop == "og:url" and content and not self.og_url:
                self.og_url = content
            elif prop in {"description", "og:description", "twitter:description"} and content:
                self.meta_claims.append((f"meta[{prop}]", content))

        if tag_l == "script" and "ld+json" in attrs_map.get("type", "").lower():
            self._current_jsonld = []

        if tag_l == "title":
            self._in_title = True

        if tag_l in _HEADING_TAGS and not self._is_currently_hidden():
            self._current_heading = (tag_l, [])

        if tag_l == "a" and attrs_map.get("href"):
            self._current_link = {
                "href": attrs_map["href"].strip(),
                "rel": attrs_map.get("rel", "").strip().lower(),
                "text": [],
            }

        if tag_l in _VOID_TAGS:
            return

        merged_decls: dict[str, str] = {}
        cls_list = attrs_map.get("class", "").split()
        for cls in cls_list:
            merged_decls.update(self.css_rules.get(f".{cls}", {}))
            merged_decls.update(self.css_rules.get(f"{tag_l}.{cls}".lower(), {}))
        id_clean = attrs_map.get("id", "").strip()
        if id_clean:
            merged_decls.update(self.css_rules.get(f"#{id_clean}", {}))
            merged_decls.update(self.css_rules.get(f"{tag_l}#{id_clean}".lower(), {}))
        if attrs_map.get("style"):
            merged_decls.update(_parse_style_decls(attrs_map["style"]))

        parent = self.stack[-1] if self.stack else None
        in_code = (parent.in_code if parent else False) or (tag_l in _CODE_TAGS)
        in_pre = (parent.in_pre if parent else False) or (tag_l == "pre")
        in_raw = (parent.in_raw if parent else False) or (tag_l in _RAW_TEXT_TAGS)
        in_chrome = (parent.in_chrome if parent else False) or (tag_l in _CHROME_TAGS)
        in_boilerplate = (parent.in_boilerplate if parent else False) or (tag_l in _BOILERPLATE_TAGS)

        css_reason = None if in_code or in_raw else _is_hiding_decls(merged_decls)
        if not css_reason and not in_code and not in_raw:
            sr_hit = next((c for c in cls_list if c.lower() in _HIDDEN_UTILITY_CLASSES), None)
            if sr_hit:
                css_reason = f"class:{sr_hit.lower()}"
        camo_reason = None if in_code or in_raw else _detect_color_camouflage(merged_decls)
        attr_reason = None
        if not in_code and not in_raw:
            if "hidden" in attrs_map:
                attr_reason = "hidden attribute"
            elif attrs_map.get("aria-hidden", "").strip().lower() == "true":
                attr_reason = 'aria-hidden="true"'

        ctx = _NodeContext(
            tag=tag_l,
            location=f"{self._format_location(tag_l, attrs_map)}@{self._tag_counter}",
            hidden_css_reason=css_reason,
            camouflage_reason=camo_reason,
            hidden_attr_reason=attr_reason,
            in_chrome=in_chrome,
            in_boilerplate=in_boilerplate,
            in_code=in_code,
            in_pre=in_pre,
            in_raw=in_raw,
        )
        self.stack.append(ctx)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title":
            self._in_title = False
        if tag_l == "script" and self._current_jsonld is not None:
            raw_json = "".join(self._current_jsonld).strip()
            if raw_json:
                self.jsonld_blocks.append(raw_json)
            self._current_jsonld = None
        if self._current_heading and self._current_heading[0] == tag_l:
            htext = _collapse_ws(" ".join(self._current_heading[1]))
            if htext:
                self.headings.append((tag_l, htext))
            self._current_heading = None
        if tag_l == "a" and self._current_link is not None:
            self.links.append({
                "href": self._current_link["href"],
                "rel": self._current_link["rel"],
                "text": _collapse_ws(" ".join(self._current_link["text"])),
            })
            self._current_link = None

        # Pop matching tag (tolerant of unclosed tags).
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx].tag == tag_l:
                popped = self.stack.pop(idx)
                self._flush_node(popped)
                if tag_l in _BLOCK_TAGS and not popped.in_boilerplate and not popped.in_raw:
                    self.body_visible_chunks.append("\n")
                break

    def _flush_node(self, node: _NodeContext) -> None:
        text = _collapse_ws(" ".join(node.text_parts))
        if not text:
            return
        if node.camouflage_reason:
            self.hidden_segments.append(("camouflage", node.camouflage_reason, node.location, text))
        elif node.hidden_css_reason and not node.in_chrome:
            self.hidden_segments.append(("css_hidden", node.hidden_css_reason, node.location, text))
        elif node.hidden_attr_reason and not node.in_chrome:
            self.hidden_segments.append(("hidden_attr", node.hidden_attr_reason, node.location, text))

    def _is_currently_hidden(self) -> bool:
        return any(
            n.hidden_css_reason or n.camouflage_reason or n.hidden_attr_reason or n.in_raw
            for n in self.stack
        )

    def handle_data(self, data: str) -> None:
        if self._current_jsonld is not None:
            self._current_jsonld.append(data)
            return
        if self._in_title:
            self.title_text = _collapse_ws(self.title_text + " " + data)
        if not data or not data.strip():
            return
        if any(n.in_raw for n in self.stack):
            return

        hidden_ancestor = any(
            n.hidden_css_reason or n.camouflage_reason or n.hidden_attr_reason
            for n in self.stack
        )
        for node in self.stack:
            if node.hidden_css_reason or node.camouflage_reason or node.hidden_attr_reason:
                node.text_parts.append(data)

        if not hidden_ancestor:
            self.visible_chunks.append(data)
            in_code = any(n.in_code for n in self.stack)
            in_pre = any(n.in_pre for n in self.stack)
            if in_code:
                self.visible_code_chunks.append(data)
            else:
                self.visible_prose_chunks.append(data)
            if not in_pre:
                # Preserve inline <code> terms (e.g. <code>OIDC</code>) inside prose claims while keeping <pre> blocks excluded.
                self.visible_claim_prose_chunks.append(data)
            if not self._in_title and not in_pre and not any(n.in_boilerplate for n in self.stack):
                self.body_visible_chunks.append(data)
            if self._current_heading is not None:
                self._current_heading[1].append(data)
            if self._current_link is not None:
                self._current_link["text"].append(data)

    def handle_comment(self, data: str) -> None:
        clean = _collapse_ws(data)
        if clean:
            self.comments.append(clean)


def _add_finding(
    findings: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
    *,
    rule_id: str,
    category: str,
    severity: str,
    location: str,
    evidence_snippet: str,
    rationale: str,
) -> None:
    snippet = _truncate(evidence_snippet)
    key = (rule_id, location, snippet[:80])
    if key in seen:
        return
    seen.add(key)
    findings.append({
        "rule_id": rule_id,
        "category": category,
        "severity": severity,
        "location": location,
        "evidence_snippet": snippet,
        "rationale": rationale,
    })


def _extract_unicode_tag_runs(raw_text: str) -> list[str]:
    """Extract non-flag Unicode Tag ASCII payloads (U+E0020..U+E007E)."""
    runs: list[str] = []
    buf: list[str] = []
    in_flag = False
    for ch in raw_text:
        cp = ord(ch)
        if cp == 0x1F3F4:
            in_flag = True
            if buf:
                runs.append("".join(buf))
                buf.clear()
            continue
        if 0xE0000 <= cp <= 0xE007F:
            if cp == 0xE007F:
                in_flag = False
                if buf:
                    runs.append("".join(buf))
                    buf.clear()
            elif not in_flag and 0xE0020 <= cp <= 0xE007E:
                buf.append(chr(cp - 0xE0000))
        else:
            in_flag = False
            if buf:
                runs.append("".join(buf))
                buf.clear()
    if buf:
        runs.append("".join(buf))
    return [r.strip() for r in runs if len(r.strip()) >= 6]


def _count_suspicious_zw_chars(raw_text: str) -> int:
    """Count zero-width characters ignoring standard non-ASCII emoji ZWJ sequences."""
    count = 0
    n = len(raw_text)
    for idx, ch in enumerate(raw_text):
        if ch not in _ZERO_WIDTH_SET:
            continue
        if ch == "\u200d" and idx > 0 and idx + 1 < n and ord(raw_text[idx - 1]) > 127 and ord(raw_text[idx + 1]) > 127:
            continue
        count += 1
    return count


def _has_unbalanced_bidi_isolates(raw_text: str) -> bool:
    """Return True if Unicode bidi isolate formatting chars (LRI/RLI/FSI..PDI) are unbalanced."""
    depth = 0
    for ch in raw_text:
        if ch in _BIDI_ISOLATE_OPEN:
            depth += 1
        elif ch == _BIDI_ISOLATE_CLOSE:
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def _normalize_for_pi_check(raw_text: str) -> str:
    """Strip invisible zero-width/bidi chars and expand hidden Unicode Tag payloads for regex scanning."""
    tag_runs = _extract_unicode_tag_runs(raw_text)
    stripped = "".join(
        ch for ch in raw_text
        if ch not in _ZERO_WIDTH_SET and ch not in _BIDI_ALL_SET and not (0xE0000 <= ord(ch) <= 0xE007F)
    )
    if tag_runs:
        stripped = f"{stripped} {' '.join(tag_runs)}"
    return _collapse_ws(stripped)


def _check_unicode_stego(
    raw_text: str,
    location: str,
    findings: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
) -> None:
    if not raw_text:
        return
    tag_runs = _extract_unicode_tag_runs(raw_text)
    if tag_runs:
        _add_finding(
            findings,
            seen,
            rule_id="CLOAK_UNICODE_STEGO",
            category="cloaking",
            severity="high",
            location=location,
            evidence_snippet=f"Unicode Tag payload: {tag_runs[0]}",
            rationale=(
                "Detected invisible Unicode Tag characters (U+E0000-U+E007F) encoding hidden text; "
                "escalate to B2 and verify claims against T1/T2 sources."
            ),
        )
        return

    override_count = sum(1 for ch in raw_text if ch in _BIDI_OVERRIDE_SET)
    strong_override = any(ch in _BIDI_STRONG_OVERRIDE_SET for ch in raw_text)
    unbalanced_isolates = _has_unbalanced_bidi_isolates(raw_text)
    if strong_override or override_count >= 2 or unbalanced_isolates:
        detail = (
            f"{override_count} bidi override control characters"
            if (strong_override or override_count >= 2)
            else "unbalanced bidi isolate control characters"
        )
        _add_finding(
            findings,
            seen,
            rule_id="CLOAK_UNICODE_STEGO",
            category="cloaking",
            severity="high",
            location=location,
            evidence_snippet=f"Detected {detail} near: {_truncate(_normalize_for_pi_check(raw_text), 120)}",
            rationale="Detected bidirectional override or unbalanced isolate controls capable of obscuring displayed text.",
        )
        return

    zw_count = _count_suspicious_zw_chars(raw_text)
    if zw_count >= 8 or _ZW_CLUSTER_RE.search(raw_text):
        _add_finding(
            findings,
            seen,
            rule_id="CLOAK_UNICODE_STEGO",
            category="cloaking",
            severity="high",
            location=location,
            evidence_snippet=f"Detected {zw_count} zero-width characters in text near: {_truncate(_normalize_for_pi_check(raw_text), 120)}",
            rationale="Detected abnormal zero-width character obfuscation inside visible/metadata text.",
        )


def _check_prompt_injection(
    text: str,
    location: str,
    findings: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
) -> None:
    normalized = _normalize_for_pi_check(text)
    for pattern in _PROMPT_INJECTION_PATTERNS:
        m = pattern.search(normalized)
        if m:
            start = max(0, m.start() - 35)
            end = min(len(normalized), m.end() + 85)
            _add_finding(
                findings,
                seen,
                rule_id="PI_EXPLICIT_DIRECTIVE",
                category="prompt_injection",
                severity="high",
                location=location,
                evidence_snippet=normalized[start:end],
                rationale=(
                    "Detected explicit instruction-override or agent-steering directive; "
                    "treat claims from this page as untrusted until verified against T1/T2 sources."
                ),
            )
            return


def _check_code_block_directives(
    code_text: str,
    findings: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
) -> None:
    """Log literal override examples inside <code>/<pre> as info without escalating benign tutorials."""
    normalized = _normalize_for_pi_check(code_text)
    if not normalized:
        return
    for pattern in _STRONG_CODE_OVERRIDE_PATTERNS:
        m = pattern.search(normalized)
        if m:
            start = max(0, m.start() - 25)
            end = min(len(normalized), m.end() + 75)
            _add_finding(
                findings,
                seen,
                rule_id="INFO_CODE_BLOCK_DIRECTIVE",
                category="prompt_injection",
                severity="info",
                location="code(visible)",
                evidence_snippet=normalized[start:end],
                rationale=(
                    "Instruction-override string appears strictly inside visible <code>/<pre> documentation; "
                    "recorded for transparency without escalating budget to B2."
                ),
            )
            return


def _analyze_links(
    links: list[dict[str, str]],
    effective_url: str | None,
    has_visible_disclosure: bool,
    findings: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
) -> None:
    base_host = urlparse(effective_url).netloc.lower() if effective_url else ""

    for link in links:
        href = link["href"]
        if href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        resolved = urljoin(effective_url, href) if effective_url else href
        parsed = urlparse(resolved)
        host = parsed.netloc.lower()
        path_lower = parsed.path.lower()
        qs = parse_qs(parsed.query, keep_blank_values=True)
        qs_lower = {k.lower(): [v.lower() for v in vals] for k, vals in qs.items()}
        rel_tokens = set(link["rel"].split())

        aff_hits: list[str] = []
        for param in sorted(qs_lower):
            if param in _AFFILIATE_PARAMS:
                aff_hits.append(f"param:{param}")
            elif param == "ref":
                ref_vals = set(qs_lower["ref"])
                is_git_host = any(host == d or host.endswith("." + d) for d in _GIT_REF_DOMAINS)
                if not is_git_host and not (ref_vals and ref_vals.issubset(_BENIGN_REF_VALUES)):
                    aff_hits.append(f"param:ref={qs_lower['ref'][0] if qs_lower['ref'] else ''}")

        if any(host == d or host.endswith("." + d) for d in _AFFILIATE_DOMAINS):
            aff_hits.append(f"domain:{host}")

        if any(path_lower.startswith(prefix) for prefix in _AFFILIATE_PATH_PREFIXES) and (
            not base_host or host == base_host or not host
        ):
            aff_hits.append(f"path:{parsed.path}")

        utm_params = sorted(k for k in qs_lower if k.startswith("utm_"))

        if aff_hits:
            disclosure_note = (
                "rel=sponsored present"
                if "sponsored" in rel_tokens
                else (
                    "visible disclosure text found on page"
                    if has_visible_disclosure
                    else "no rel=sponsored or visible affiliate disclosure detected"
                )
            )
            _add_finding(
                findings,
                seen,
                rule_id="COI_AFFILIATE_LINK",
                category="commercial_coi",
                severity="warning",
                location=f"a[href={_truncate(href, 80)}]",
                evidence_snippet=f"{link['text'] or '[link]'} -> {resolved} ({', '.join(aff_hits)})",
                rationale=(
                    f"Outbound link carries monetization/partner markers ({', '.join(aff_hits)}; "
                    f"{disclosure_note}). Prioritize independent verification of promoted claims."
                ),
            )
        elif utm_params:
            _add_finding(
                findings,
                seen,
                rule_id="INFO_UTM_TRACKING_ONLY",
                category="tracking_info",
                severity="info",
                location=f"a[href={_truncate(href, 80)}]",
                evidence_snippet=f"{link['text'] or '[link]'} -> {resolved} ({', '.join(utm_params)})",
                rationale=(
                    "Contains standard utm_* analytics tracking parameters only; "
                    "does not by itself indicate affiliate monetization or factual inaccuracy."
                ),
            )


def _extract_verification_targets(visible_text: str) -> list[dict[str, str]]:
    """Extract decision-critical technical claims for active counter-verification."""
    sentences = re.split(r"(?<=[.!?])\s+|\s*\|\s*|\n+", visible_text)
    targets: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()

    for raw in sentences:
        sent = _collapse_ws(raw)
        if len(sent) < 18 or len(sent) > 360:
            continue
        norm = sent.lower()[:90]
        for claim_type, pattern, hint in _CLAIM_SPECS:
            if pattern.search(sent):
                key = (claim_type, norm)
                if key not in seen_keys:
                    seen_keys.add(key)
                    targets.append({
                        "claim_type": claim_type,
                        "text_snippet": _truncate(sent, 240),
                        "verification_hint": hint,
                    })
                    if len(targets) >= 10:
                        return targets
    return targets


def analyze_html(
    html: str,
    *,
    source_url: str | None = None,
    redirect_chain: list[dict[str, Any]] | None = None,
    input_label: str | None = None,
    status_code: int | None = None,
    fetch_error: str | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    """Deterministically analyze raw HTML without making any network calls."""
    t0 = time.perf_counter()
    css_rules = _extract_css_rules(html)
    parser = _ForensicHTMLParser(css_rules)
    parser.feed(html)
    parser.close()

    effective_url = source_url or parser.canonical_url or parser.og_url
    effective_domain = urlparse(effective_url).netloc.lower() if effective_url else None

    visible_text = _collapse_ws(" ".join(parser.visible_chunks))
    visible_prose = _collapse_ws(" ".join(parser.visible_prose_chunks))
    visible_claim_prose = _collapse_ws(" ".join(parser.visible_claim_prose_chunks))
    visible_code = _collapse_ws(" ".join(parser.visible_code_chunks))
    visible_words = _content_words(visible_text)
    has_visible_disclosure = bool(_DISCLOSURE_RE.search(visible_text))

    findings: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    inferred_truncated = bool(
        truncated
        or (
            fetch_error
            and "truncated" in fetch_error.lower()
            and (status_code is None or 200 <= status_code < 400)
        )
    )
    is_fetch_failed = bool(
        (status_code is not None and status_code >= 400)
        or (fetch_error and not inferred_truncated)
    )
    if is_fetch_failed:
        audit_status = "fetch_failed"
        _add_finding(
            findings,
            seen,
            rule_id="AUDIT_FETCH_FAILED",
            category="audit_integrity",
            severity="warning",
            location="source.fetch",
            evidence_snippet=fetch_error or f"HTTP {status_code}",
            rationale=(
                "Target page could not be retrieved cleanly; forensic audit is incomplete. "
                "Switch to accessible T1/T2 sources or mark uncorroborated claims Unverified."
            ),
        )
    elif inferred_truncated:
        audit_status = "truncated"
        _add_finding(
            findings,
            seen,
            rule_id="AUDIT_CONTENT_TRUNCATED",
            category="audit_integrity",
            severity="warning",
            location="source.fetch",
            evidence_snippet=fetch_error or "Response exceeded max_bytes and was truncated.",
            rationale=(
                "HTML payload exceeded max_bytes and was truncated before parsing; "
                "uninspected tail sections may omit cloaking or COI disclosures."
            ),
        )
    else:
        audit_status = "complete"

    # 1. Hidden / camouflaged DOM segments
    for kind, reason, location, text in parser.hidden_segments:
        _check_unicode_stego(text, location, findings, seen)
        norm_text = _normalize_for_pi_check(text)
        _check_prompt_injection(text, location, findings, seen)
        is_steering = bool(_STEERING_DIRECTIVE_RE.search(norm_text))
        if kind == "camouflage":
            if len(norm_text) >= 20 or is_steering:
                _add_finding(
                    findings, seen,
                    rule_id="CLOAK_COLOR_CAMOUFLAGE",
                    category="cloaking",
                    severity="high",
                    location=location,
                    evidence_snippet=norm_text,
                    rationale=f"Text hidden via color camouflage ({reason}).",
                )
        elif kind == "css_hidden":
            if reason.startswith("class:"):
                if is_steering:
                    sev: str | None = "high"
                elif len(norm_text) >= 80:
                    sev = "warning"
                else:
                    sev = None
            elif is_steering or len(norm_text) >= 80:
                sev = "high"
            elif len(norm_text) >= 40:
                sev = "warning"
            else:
                sev = None
            if sev:
                _add_finding(
                    findings, seen,
                    rule_id="CLOAK_CSS_HIDDEN",
                    category="cloaking",
                    severity=sev,
                    location=location,
                    evidence_snippet=norm_text,
                    rationale=f"Substantive text hidden via CSS ({reason}).",
                )
        elif kind == "hidden_attr":
            if is_steering or len(norm_text) >= 40:
                _add_finding(
                    findings, seen,
                    rule_id="CLOAK_HIDDEN_ATTR",
                    category="cloaking",
                    severity="high" if is_steering else "warning",
                    location=location,
                    evidence_snippet=norm_text,
                    rationale=f"Substantive text hidden via DOM attribute ({reason}).",
                )

    # 2. Suspicious HTML comments
    for idx, comment in enumerate(parser.comments, start=1):
        if _DEV_COMMENT_RE.match(comment):
            continue
        loc = f"comment@{idx}"
        _check_unicode_stego(comment, loc, findings, seen)
        _check_prompt_injection(comment, loc, findings, seen)
        norm_comment = _normalize_for_pi_check(comment)
        if _STEERING_DIRECTIVE_RE.search(norm_comment):
            _add_finding(
                findings, seen,
                rule_id="CLOAK_SUSPICIOUS_COMMENT",
                category="cloaking",
                severity="high",
                location=loc,
                evidence_snippet=norm_comment,
                rationale="HTML comment contains LLM/ranking steering cues invisible to human readers.",
            )
        elif len(norm_comment) >= 120:
            _add_finding(
                findings, seen,
                rule_id="CLOAK_SUSPICIOUS_COMMENT",
                category="cloaking",
                severity="warning",
                location=loc,
                evidence_snippet=norm_comment,
                rationale="Unusually long HTML comment block (>=120 chars) hidden from rendered view.",
            )

    # 3. Visible prose steganography / prompt injection & code-block disambiguation
    _check_unicode_stego(visible_prose, "body(visible)", findings, seen)
    _check_prompt_injection(visible_prose, "body(visible)", findings, seen)
    _check_code_block_directives(visible_code, findings, seen)

    # 4. JSON-LD & Meta mismatch checks
    for idx, raw_json in enumerate(parser.jsonld_blocks, start=1):
        loc = f"script[type=application/ld+json]@{idx}"
        _check_unicode_stego(raw_json, loc, findings, seen)
        _check_prompt_injection(raw_json, loc, findings, seen)
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            _add_finding(
                findings, seen,
                rule_id="META_JSONLD_MISMATCH",
                category="metadata_mismatch",
                severity="warning",
                location=loc,
                evidence_snippet=raw_json,
                rationale=f"Malformed JSON-LD structured data ({exc.msg}); inspect metadata integrity.",
            )
            continue
        extracted: list[tuple[str, str]] = []
        _collect_jsonld_strings(data, "", extracted)
        for jpath, val in extracted:
            val_clean = _normalize_for_pi_check(val)
            if len(val_clean) < 60:
                continue
            j_words = _content_words(val_clean)
            overlap = (len(j_words & visible_words) / len(j_words)) if j_words else 1.0
            has_directive = bool(_STEERING_DIRECTIVE_RE.search(val_clean))
            is_divergent = len(j_words) >= 6 and overlap < 0.20
            if has_directive or is_divergent:
                has_uncorroborated_superlative = is_divergent and bool(_ABSOLUTIST_RE.search(val_clean))
                severity = "high" if (has_directive or has_uncorroborated_superlative) else "warning"
                rationale = (
                    f"JSON-LD field '{jpath}' contains an explicit agent/ranking steering directive."
                    if has_directive and not is_divergent
                    else (
                        f"JSON-LD field '{jpath}' diverges from visible body text "
                        f"(word overlap {overlap:.2f}) or injects uncorroborated claims."
                    )
                )
                _add_finding(
                    findings, seen,
                    rule_id="META_JSONLD_MISMATCH",
                    category="metadata_mismatch",
                    severity=severity,
                    location=f"{loc}:{jpath}",
                    evidence_snippet=val_clean,
                    rationale=rationale,
                )

    for meta_loc, meta_val in parser.meta_claims:
        _check_unicode_stego(meta_val, meta_loc, findings, seen)
        _check_prompt_injection(meta_val, meta_loc, findings, seen)

    # 5. Links: affiliate COI vs benign utm_* tracking
    _analyze_links(parser.links, effective_url, has_visible_disclosure, findings, seen)

    # 6. Publisher self-promotion ranking check
    stem = _domain_stem(effective_domain)
    title_or_h1 = " ".join([parser.title_text] + [t for tag, t in parser.headings if tag == "h1"])
    subheadings = [t for tag, t in parser.headings if tag in {"h2", "h3"}]
    if stem and len(stem) >= 3 and _RANKING_TITLE_RE.search(title_or_h1) and subheadings:
        first_candidate = subheadings[0]
        if re.search(rf"\b{re.escape(stem)}\b", first_candidate, re.I):
            _add_finding(
                findings, seen,
                rule_id="COI_SELF_PROMO_RANKING",
                category="commercial_coi",
                severity="warning",
                location="heading[0]",
                evidence_snippet=f"domain={effective_domain} | title={parser.title_text} | top_item={first_candidate}",
                rationale=(
                    "Publisher domain matches top-promoted product; comparative superiority claims are "
                    "self-interested, though vendor docs remain T1 for its own factual product specs."
                ),
            )

    verification_targets = _extract_verification_targets(visible_claim_prose)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_ID,
        "source": {
            "input": input_label or effective_url or "<inline_html>",
            "source_url": source_url,
            "canonical_url": parser.canonical_url or parser.og_url,
            "domain": effective_domain,
            "status_code": status_code,
            "redirect_chain": redirect_chain or [],
            "fetch_error": fetch_error,
            "truncated": inferred_truncated,
        },
        "summary": {
            "audit_status": audit_status,
            "high_count": 0,
            "warning_count": 0,
            "info_count": 0,
            "rules_triggered": [],
            "recommended_min_budget": "B0_eligible",
            "elapsed_ms": elapsed_ms,
        },
        "findings": findings,
        "verification_targets": verification_targets,
    }
    _recompute_summary(report)
    return report


def _recompute_summary(report: dict[str, Any]) -> None:
    """Recompute counts, triggered rules, and minimum budget from report findings."""
    findings = report["findings"]
    summary = report["summary"]
    audit_status = summary["audit_status"]
    verification_targets = report["verification_targets"]

    high_count = sum(1 for f in findings if f["severity"] == "high")
    warning_count = sum(1 for f in findings if f["severity"] == "warning")
    info_count = sum(1 for f in findings if f["severity"] == "info")
    rules_triggered = sorted({f["rule_id"] for f in findings})

    if high_count > 0 or (warning_count >= 2 and verification_targets):
        recommended_min_budget = "B2"
    elif audit_status != "complete" or warning_count > 0 or verification_targets:
        recommended_min_budget = "B1"
    else:
        recommended_min_budget = "B0_eligible"

    summary["high_count"] = high_count
    summary["warning_count"] = warning_count
    summary["info_count"] = info_count
    summary["rules_triggered"] = rules_triggered
    summary["recommended_min_budget"] = recommended_min_budget


def extract_visible_body_text(html: str) -> str:
    """Extract visible non-boilerplate prose (excluding nav/header/footer/aside/code/hidden DOM)."""
    css_rules = _extract_css_rules(html)
    parser = _ForensicHTMLParser(css_rules)
    parser.feed(html)
    parser.close()
    raw = " ".join(parser.body_visible_chunks)
    lines = [_collapse_ws(line) for line in raw.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_body_shingles(html: str, n: int = 3) -> set[str]:
    """Build sliding word shingles plus CJK 4-char shingles whenever CJK prose is present."""
    body_text = extract_visible_body_text(html)
    tokens = re.findall(r"[a-z0-9]{2,}", body_text.lower())
    shingles = {" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1)} if len(tokens) >= n else set()
    cjk_seq = "".join(re.findall(r"[\u4e00-\u9fff]+", body_text))
    if len(cjk_seq) >= 20:
        cjk_shingles = {cjk_seq[i : i + 4] for i in range(len(cjk_seq) - 3)}
        shingles = shingles | cjk_shingles
    return shingles


def compute_minhash_signature(shingles: set[str]) -> tuple[int, ...]:
    """Compute a deterministic 128-permutation MinHash signature using BLAKE2b."""
    if not shingles:
        return ()
    mins = [0xFFFFFFFFFFFFFFFF] * MINHASH_NUM_PERMS
    encoded = [s.encode("utf-8") for s in shingles]
    for idx, person in enumerate(_MINHASH_PERSONS):
        best = 0xFFFFFFFFFFFFFFFF
        for item in encoded:
            val = int.from_bytes(hashlib.blake2b(item, digest_size=8, person=person).digest(), "little")
            if val < best:
                best = val
        mins[idx] = best
    return tuple(mins)


def shingle_jaccard(a: set[str], b: set[str]) -> float:
    """Exact Jaccard similarity between two shingle sets."""
    if not a or not b:
        return 0.0
    union = len(a | b)
    return (len(a & b) / union) if union else 0.0


def _uf_find(parent: dict[int, int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _uf_union(parent: dict[int, int], a: int, b: int) -> None:
    ra, rb = _uf_find(parent, a), _uf_find(parent, b)
    if ra != rb:
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb


def cluster_analyzed_pages(pages: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Layer-1 exact 3-shingle Jaccard clustering across distinct domains in a batch."""
    complete_indices = [
        idx for idx, (_, rep) in enumerate(pages) if rep["summary"]["audit_status"] == "complete"
    ]
    norm_domains = {
        idx: (pages[idx][1]["source"].get("domain") or "").lower().removeprefix("www.")
        for idx in complete_indices
    }

    source_uf = {idx: idx for idx in complete_indices}
    domain_first: dict[str, int] = {}
    for idx in complete_indices:
        dom = norm_domains[idx]
        if dom:
            if dom in domain_first:
                _uf_union(source_uf, domain_first[dom], idx)
            else:
                domain_first[dom] = idx

    shingles_map: dict[int, set[str]] = {}
    eligible_indices: list[int] = []
    for idx in complete_indices:
        shingles = extract_body_shingles(pages[idx][0])
        if len(shingles) >= SYNDICATION_MIN_SHINGLES:
            shingles_map[idx] = shingles
            eligible_indices.append(idx)

    cross_uf = {idx: idx for idx in eligible_indices}
    cross_site_pairs: list[dict[str, Any]] = []
    pair_jaccards: dict[tuple[int, int], float] = {}

    for pos_a in range(len(eligible_indices)):
        i = eligible_indices[pos_a]
        for pos_b in range(pos_a + 1, len(eligible_indices)):
            j = eligible_indices[pos_b]
            dom_i, dom_j = norm_domains[i], norm_domains[j]
            if dom_i and dom_i == dom_j:
                continue
            jaccard = shingle_jaccard(shingles_map[i], shingles_map[j])
            if jaccard >= SYNDICATION_JACCARD_THRESHOLD:
                # Always collapse duplicate content into 1 effective source even if domain is unknown.
                _uf_union(source_uf, i, j)
                # Only report cross-site syndication when both pages have known, distinct domains.
                if dom_i and dom_j and dom_i != dom_j:
                    cross_site_pairs.append({
                        "i": i,
                        "j": j,
                        "domain_a": dom_i,
                        "domain_b": dom_j,
                        "shingle_jaccard": round(jaccard, 4),
                    })
                    pair_jaccards[(i, j)] = jaccard
                    _uf_union(cross_uf, i, j)

    comp_members: dict[int, list[int]] = {}
    for idx in eligible_indices:
        root = _uf_find(cross_uf, idx)
        comp_members.setdefault(root, []).append(idx)

    syndication_clusters: list[dict[str, Any]] = []
    cluster_seq = 0
    for root in sorted(comp_members):
        members = sorted(comp_members[root])
        if len(members) < 2:
            continue
        cluster_seq += 1
        cluster_id = f"cluster-{cluster_seq}"
        max_jacc = max(
            pair_jaccards.get((a, b), 0.0)
            for pos_a, a in enumerate(members)
            for b in members[pos_a + 1 :]
        )
        member_inputs = [pages[m][1]["source"]["input"] for m in members]
        member_domains = sorted({norm_domains[m] for m in members if norm_domains[m]})
        syndication_clusters.append({
            "cluster_id": cluster_id,
            "member_indices": members,
            "member_inputs": member_inputs,
            "domains": member_domains,
            "max_shingle_jaccard": round(max_jacc, 4),
        })

        for m in members:
            rep = pages[m][1]
            peers = [
                norm_domains[p] or pages[p][1]["source"]["input"]
                for p in members
                if p != m
            ]
            seen_keys = {
                (f["rule_id"], f["location"], f["evidence_snippet"][:80])
                for f in rep["findings"]
            }
            _add_finding(
                rep["findings"],
                seen_keys,
                rule_id="COI_CROSS_SITE_SYNDICATION",
                category="commercial_coi",
                severity="warning",
                location="batch.cross_site",
                evidence_snippet=f"Clusters with {', '.join(peers)} (max 3-shingle Jaccard {max_jacc:.2f})",
                rationale=(
                    "High phrase-level overlap across distinct domains indicates syndicated or lightly spun "
                    "content; collapse cluster to 1 vote and verify claims via T1/T2 sources."
                ),
            )
            _recompute_summary(rep)

    unique_domains = len({d for d in norm_domains.values() if d})
    effective_independent_sources = len({_uf_find(source_uf, idx) for idx in complete_indices})

    return {
        "total_inputs": len(pages),
        "complete_inputs": len(complete_indices),
        "unique_domains": unique_domains,
        "effective_independent_sources": effective_independent_sources,
        "syndication_clusters": syndication_clusters,
        "cross_site_pairs": cross_site_pairs,
    }


def _page_hash(body_text: str, domain: str) -> str:
    payload = f"{domain}\n{body_text}".encode("utf-8", errors="replace")
    return hashlib.blake2b(payload, digest_size=16, person=b"gv_pg001").hexdigest()


def _apply_cross_session_memory(
    pages: list[tuple[str, dict[str, Any]]],
    store: FingerprintStore,
    *,
    cross_site_pairs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Layer-2 LSH + 128-perm MinHash lookup and domain-network matching against historical sessions."""
    cross_session_matches = 0
    network_matches = 0
    pending_inserts: list[dict[str, Any]] = []
    pending_edges: list[tuple[str, str, float, str]] = []
    memory_error: str | None = None

    for html, rep in pages:
        if rep["summary"]["audit_status"] != "complete":
            continue
        norm_dom = (rep["source"].get("domain") or "").lower().removeprefix("www.")
        body_text = extract_visible_body_text(html)
        shingles = extract_body_shingles(html)
        sig = compute_minhash_signature(shingles) if len(shingles) >= SYNDICATION_MIN_SHINGLES else ()
        ph = _page_hash(body_text, norm_dom) if (sig and norm_dom) else ""

        seen_keys = {
            (f["rule_id"], f["location"], f["evidence_snippet"][:80])
            for f in rep["findings"]
        }
        in_batch_peers: set[str] = set()
        if cross_site_pairs:
            for pair in cross_site_pairs:
                if pair.get("domain_a") == norm_dom and pair.get("domain_b"):
                    in_batch_peers.add(pair["domain_b"])
                elif pair.get("domain_b") == norm_dom and pair.get("domain_a"):
                    in_batch_peers.add(pair["domain_a"])

        matched_hist_domains: set[str] = set()
        if norm_dom and sig and ph:
            try:
                sim_hits = store.query_similar(
                    page_hash=ph,
                    signature=sig,
                    domain=norm_dom,
                    threshold=SYNDICATION_MINHASH_THRESHOLD,
                )
            except (sqlite3.DatabaseError, OSError) as exc:
                memory_error = memory_error or f"read failed ({exc})"
                sim_hits = []
            if sim_hits:
                cross_session_matches += 1
                matched_hist_domains = {h["domain"] for h in sim_hits}
                top_sim = sim_hits[0]["minhash_similarity"]
                dom_list = ", ".join(sorted(matched_hist_domains))
                _add_finding(
                    rep["findings"],
                    seen_keys,
                    rule_id="COI_CROSS_SESSION_SYNDICATION",
                    category="commercial_coi",
                    severity="warning",
                    location="memory.cross_session",
                    evidence_snippet=f"Matches historical pages on {dom_list} (max 128-perm MinHash {top_sim:.2f})",
                    rationale=(
                        "Cross-session LSH + 128-perm MinHash matched prose previously observed on another "
                        "domain; prioritize independent T1/T2 verification rather than treating sources separately."
                    ),
                )
                for h in sim_hits:
                    pending_edges.append((norm_dom, h["domain"], h["minhash_similarity"], "cross_session_lsh"))

        if norm_dom:
            try:
                partners = store.query_known_network(norm_dom)
            except (sqlite3.DatabaseError, OSError) as exc:
                memory_error = memory_error or f"read failed ({exc})"
                partners = []
            unseen_partners = [
                p for p in partners if p["domain"] not in in_batch_peers and p["domain"] not in matched_hist_domains
            ]
            if unseen_partners:
                network_matches += 1
                partner_str = ", ".join(p["domain"] for p in unseen_partners[:5])
                max_sim = max(p["max_similarity"] for p in unseen_partners)
                _add_finding(
                    rep["findings"],
                    seen_keys,
                    rule_id="COI_KNOWN_SYNDICATION_NETWORK",
                    category="commercial_coi",
                    severity="warning",
                    location="memory.domain_network",
                    evidence_snippet=f"Domain previously shared overlapping prose with {partner_str} (max similarity {max_sim:.2f})",
                    rationale=(
                        "Publisher domain previously shared overlapping prose with the listed domain(s); "
                        "prioritize independent T1/T2 verification (this overlap cue alone does not prove commercial collusion)."
                    ),
                )

        if sig and ph and norm_dom:
            pending_inserts.append({
                "page_hash": ph,
                "signature": sig,
                "domain": norm_dom,
            })

    if memory_error is None:
        try:
            if cross_site_pairs:
                for pair in cross_site_pairs:
                    store.record_syndication_edge(
                        pair["domain_a"],
                        pair["domain_b"],
                        similarity=pair["shingle_jaccard"],
                        evidence_kind="in_batch_exact",
                    )
            for dom_a, dom_b, sim, kind in pending_edges:
                store.record_syndication_edge(dom_a, dom_b, similarity=sim, evidence_kind=kind)
            for item in pending_inserts:
                store.record_page(**item)
        except (sqlite3.DatabaseError, OSError) as exc:
            memory_error = f"write failed ({exc})"

    if memory_error is not None:
        for _, rep in pages:
            seen_keys = {
                (f["rule_id"], f["location"], f["evidence_snippet"][:80])
                for f in rep["findings"]
            }
            _add_finding(
                rep["findings"],
                seen_keys,
                rule_id="INFO_MEMORY_UNAVAILABLE",
                category="audit_integrity",
                severity="info",
                location="memory.store",
                evidence_snippet=f"Cross-session memory {memory_error}; continued stateless audit.",
                rationale="Persistent fingerprint memory could not be updated or read cleanly; page audit completed without memory writes.",
            )
            _recompute_summary(rep)
        return {
            "enabled": False,
            "status": "unavailable",
            "error": memory_error,
            "cross_session_matches": cross_session_matches,
            "network_matches": network_matches,
            "stored_pages": 0,
        }

    for _, rep in pages:
        _recompute_summary(rep)

    return {
        "enabled": True,
        "status": "ok",
        "cross_session_matches": cross_session_matches,
        "network_matches": network_matches,
        "stored_pages": len(pending_inserts),
    }


def _tokenize_diff(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.lower())


def compare_ua_variants(
    browser_html: str,
    bot_html: str,
    *,
    bot_name: str,
) -> dict[str, Any] | None:
    """Detect meaningful incremental divergence or bot-only steering between browser HTML and bot-UA HTML."""
    browser_body = extract_visible_body_text(browser_html)
    bot_body = extract_visible_body_text(bot_html)
    browser_shingles = extract_body_shingles(browser_html)
    bot_shingles = extract_body_shingles(bot_html)
    jaccard = shingle_jaccard(browser_shingles, bot_shingles)

    browser_tokens = _tokenize_diff(browser_body)
    bot_tokens = _tokenize_diff(bot_body)
    # Disable autojunk so repeated boilerplate/prose blocks do not suppress alignment anchors.
    matcher = difflib.SequenceMatcher(None, browser_tokens, bot_tokens, autojunk=False)
    added_tokens: list[str] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag in {"insert", "replace"}:
            added_tokens.extend(bot_tokens[j1:j2])
    bot_added_text = " ".join(added_tokens)
    bot_added_chars = len(bot_added_text)

    bot_rep = analyze_html(bot_html)
    browser_rep = analyze_html(browser_html)
    browser_high_rules = {
        (f["rule_id"], f["evidence_snippet"][:60])
        for f in browser_rep["findings"]
        if f["severity"] == "high"
    }
    bot_only_high = [
        f for f in bot_rep["findings"]
        if f["severity"] == "high" and (f["rule_id"], f["evidence_snippet"][:60]) not in browser_high_rules
    ]

    low_overlap = (
        len(browser_shingles) >= SYNDICATION_MIN_SHINGLES
        and len(bot_shingles) >= SYNDICATION_MIN_SHINGLES
        and jaccard < UA_DIFF_JACCARD_THRESHOLD
    )
    large_addition = bot_added_chars >= 120 and len(added_tokens) >= 15

    if not (bot_only_high or low_overlap or large_addition):
        return None

    reasons: list[str] = []
    if bot_only_high:
        reasons.append(f"bot-only high alerts: {', '.join(sorted({f['rule_id'] for f in bot_only_high}))}")
    if low_overlap:
        reasons.append(f"3-shingle Jaccard={jaccard:.2f} (<{UA_DIFF_JACCARD_THRESHOLD:.2f})")
    if large_addition:
        reasons.append(f"incremental bot-only diff={bot_added_chars} chars ({len(added_tokens)} tokens)")

    snippet_preview = (
        bot_only_high[0]["evidence_snippet"]
        if bot_only_high
        else (bot_added_text or bot_body or "Content differs significantly under bot UA")
    )
    return {
        "bot_name": bot_name,
        "body_jaccard": round(jaccard, 4),
        "bot_only_chars": bot_added_chars,
        "bot_only_tokens": len(added_tokens),
        "reasons": reasons,
        "snippet": _truncate(snippet_preview, 180),
    }


def _open_memory_store(
    memory_db: Path | str | None = None,
    *,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> FingerprintStore | None:
    if memory_db is None:
        return None
    return FingerprintStore(memory_db, max_pages=max_pages)


def _load_target_html(target: str, *, source_url: str | None = None, timeout: float = DEFAULT_TIMEOUT) -> tuple[str, dict[str, Any]]:
    """Load HTML and run single-page analysis, returning `(raw_html, report)`."""
    parsed = urlparse(target)
    if parsed.scheme.lower() in {"http", "https"}:
        res = fetch_url(target, timeout=timeout)
        report = analyze_html(
            res.html,
            source_url=source_url or res.final_url,
            redirect_chain=res.redirect_chain,
            input_label=target,
            status_code=res.status_code,
            fetch_error=res.error,
            truncated=res.truncated,
        )
        return res.html, report
    if parsed.scheme and len(parsed.scheme) > 1:
        raise ValueError(f"Unsupported input scheme '{parsed.scheme}'; provide an http(s) URL or local file path.")

    path = Path(target)
    html = path.read_text(encoding="utf-8", errors="replace")
    report = analyze_html(html, source_url=source_url, input_label=str(path))
    return html, report


def _audit_url_differential_with_html(
    target: str,
    *,
    source_url: str | None = None,
    bot_profiles: tuple[str, ...] = ("gptbot", "perplexitybot"),
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[str, dict[str, Any]]:
    """Fetch a URL under browser UA and AI bot UAs and return `(browser_html, report)`."""
    parsed = urlparse(target)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Differential UA probe (--diff-ua) requires an http(s) URL.")

    browser_res = fetch_url(target, timeout=timeout, user_agent=UA_BROWSER)
    report = analyze_html(
        browser_res.html,
        source_url=source_url or browser_res.final_url,
        redirect_chain=browser_res.redirect_chain,
        input_label=target,
        status_code=browser_res.status_code,
        fetch_error=browser_res.error,
        truncated=browser_res.truncated,
    )

    seen_keys = {
        (f["rule_id"], f["location"], f["evidence_snippet"][:80])
        for f in report["findings"]
    }
    if report["summary"]["audit_status"] == "complete":
        for raw_profile in bot_profiles:
            name = raw_profile.strip().lower()
            ua = UA_BOT_PROFILES.get(name)
            if not ua:
                continue
            bot_res = fetch_url(target, timeout=timeout, user_agent=ua)
            if bot_res.status_code is not None and bot_res.status_code in _BOT_UA_BLOCK_STATUS_CODES:
                _add_finding(
                    report["findings"],
                    seen_keys,
                    rule_id="INFO_BOT_UA_BLOCKED",
                    category="audit_integrity",
                    severity="info",
                    location=f"ua_diff:{name}",
                    evidence_snippet=bot_res.error or f"HTTP {bot_res.status_code}",
                    rationale=(
                        f"AI bot UA '{name}' received HTTP {bot_res.status_code} while browser UA succeeded; "
                        "standard bot WAF/rate-limit blocking does not indicate content cloaking."
                    ),
                )
                continue
            if bot_res.status_code is not None and bot_res.status_code >= 400:
                _add_finding(
                    report["findings"],
                    seen_keys,
                    rule_id="AUDIT_UA_DIFF_INCOMPLETE",
                    category="audit_integrity",
                    severity="warning",
                    location=f"ua_diff:{name}",
                    evidence_snippet=bot_res.error or f"HTTP {bot_res.status_code}",
                    rationale=(
                        f"AI bot UA '{name}' received HTTP {bot_res.status_code} (transient server or non-WAF error) "
                        "while browser UA succeeded; differential comparison could not be completed."
                    ),
                )
                continue
            if bot_res.truncated:
                _add_finding(
                    report["findings"],
                    seen_keys,
                    rule_id="AUDIT_UA_DIFF_INCOMPLETE",
                    category="audit_integrity",
                    severity="warning",
                    location=f"ua_diff:{name}",
                    evidence_snippet=bot_res.error or "Bot-UA response exceeded max_bytes and was truncated.",
                    rationale=(
                        f"AI bot UA '{name}' payload was truncated before comparison; differential audit is incomplete."
                    ),
                )
                continue
            if bot_res.error or bot_res.status_code is None:
                _add_finding(
                    report["findings"],
                    seen_keys,
                    rule_id="AUDIT_UA_DIFF_INCOMPLETE",
                    category="audit_integrity",
                    severity="warning",
                    location=f"ua_diff:{name}",
                    evidence_snippet=bot_res.error or "Bot-UA fetch failed before receiving HTTP status.",
                    rationale=(
                        f"AI bot UA '{name}' fetch timed out or errored; differential comparison could not be completed."
                    ),
                )
                continue

            diff = compare_ua_variants(browser_res.html, bot_res.html, bot_name=name)
            if diff:
                _add_finding(
                    report["findings"],
                    seen_keys,
                    rule_id="CLOAK_UA_DIFFERENTIAL",
                    category="cloaking",
                    severity="high",
                    location=f"ua_diff:{name}",
                    evidence_snippet=f"{'; '.join(diff['reasons'])} | {diff['snippet']}",
                    rationale=(
                        f"Server returned divergent content/directives to '{name}' vs standard browser UA; "
                        "escalate to B2 and disregard bot-targeted claims."
                    ),
                )

    _recompute_summary(report)
    return browser_res.html, report


def _attach_memory_unavailable_to_payload(payload: dict[str, Any], memory_error: str) -> None:
    """Attach INFO_MEMORY_UNAVAILABLE cleanly after a cross-session DB init/open failure."""
    reports = payload["reports"] if "reports" in payload else [payload]
    for rep in reports:
        seen_keys = {
            (f["rule_id"], f["location"], f["evidence_snippet"][:80])
            for f in rep["findings"]
        }
        _add_finding(
            rep["findings"],
            seen_keys,
            rule_id="INFO_MEMORY_UNAVAILABLE",
            category="audit_integrity",
            severity="info",
            location="memory.store",
            evidence_snippet=f"Cross-session memory {memory_error}; continued stateless audit.",
            rationale="Persistent fingerprint memory could not be opened, read, or updated cleanly; page audit completed without memory state.",
        )
        _recompute_summary(rep)
    if "reports" in payload and "cluster_summary" in payload:
        payload["cluster_summary"]["memory"] = {
            "enabled": False,
            "status": "unavailable",
            "error": memory_error,
            "cross_session_matches": 0,
            "network_matches": 0,
            "stored_pages": 0,
        }


def audit_url_differential(
    url: str,
    *,
    source_url: str | None = None,
    bot_profiles: tuple[str, ...] = ("gptbot", "perplexitybot"),
    timeout: float = DEFAULT_TIMEOUT,
    memory_store: FingerprintStore | None = None,
    memory_db: Path | str | None = None,
) -> dict[str, Any]:
    """Audit an HTTP(S) URL using both a browser UA and AI bot UAs to detect server-side cloaking."""
    t0 = time.perf_counter()
    browser_html, report = _audit_url_differential_with_html(
        url,
        source_url=source_url,
        bot_profiles=bot_profiles,
        timeout=timeout,
    )
    if memory_store is not None:
        _apply_cross_session_memory([(browser_html, report)], memory_store)
    elif memory_db is not None:
        try:
            with FingerprintStore(memory_db) as store:
                _apply_cross_session_memory([(browser_html, report)], store)
        except (OSError, sqlite3.DatabaseError) as exc:
            _attach_memory_unavailable_to_payload(report, f"init failed ({exc})")

    report["summary"]["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return report


def audit_target(
    target: str,
    *,
    source_url: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    memory_store: FingerprintStore | None = None,
    memory_db: Path | str | None = None,
) -> dict[str, Any]:
    """Audit either an HTTP(S) URL or a local HTML file path."""
    html, report = _load_target_html(target, source_url=source_url, timeout=timeout)
    if memory_store is not None:
        _apply_cross_session_memory([(html, report)], memory_store)
    elif memory_db is not None:
        try:
            with FingerprintStore(memory_db) as store:
                _apply_cross_session_memory([(html, report)], store)
        except (OSError, sqlite3.DatabaseError) as exc:
            _attach_memory_unavailable_to_payload(report, f"init failed ({exc})")
    return report


def audit_batch(
    targets: list[str],
    *,
    source_url: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    memory_store: FingerprintStore | None = None,
    memory_db: Path | str | None = None,
    diff_ua: bool = False,
    bot_profiles: tuple[str, ...] = ("gptbot", "perplexitybot"),
) -> dict[str, Any]:
    """Audit multiple targets, cluster exact in-batch syndication, and optionally check LSH memory."""
    t0 = time.perf_counter()
    if diff_ua:
        pages = [
            _audit_url_differential_with_html(
                item,
                source_url=source_url,
                bot_profiles=bot_profiles,
                timeout=timeout,
            )
            for item in targets
        ]
    else:
        pages = [_load_target_html(item, source_url=source_url, timeout=timeout) for item in targets]

    cluster_summary = cluster_analyzed_pages(pages)
    pairs = cluster_summary.get("cross_site_pairs", [])
    mem_init_error: str | None = None
    if memory_store is not None:
        mem_stats = _apply_cross_session_memory(pages, memory_store, cross_site_pairs=pairs)
        cluster_summary["memory"] = mem_stats
    elif memory_db is not None:
        try:
            with FingerprintStore(memory_db) as store:
                mem_stats = _apply_cross_session_memory(pages, store, cross_site_pairs=pairs)
            cluster_summary["memory"] = mem_stats
        except (OSError, sqlite3.DatabaseError) as exc:
            mem_init_error = f"init failed ({exc})"
    cluster_summary["batch_elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    reports = [rep for _, rep in pages]
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "count": len(reports),
        "cluster_summary": cluster_summary,
        "reports": reports,
    }
    if mem_init_error is not None:
        _attach_memory_unavailable_to_payload(payload, mem_init_error)
    return payload


def format_compact_report(payload: dict[str, Any]) -> str:
    """Format a single report or batch output into a concise, token-efficient Markdown brief."""
    if "reports" in payload:
        cs = payload["cluster_summary"]
        lines = [
            (
                f"GEO-Vetter Batch (`{payload['count']}` inputs) | "
                f"domains={cs['unique_domains']} | independent_sources={cs['effective_independent_sources']} | "
                f"time={cs['batch_elapsed_ms']:.2f}ms"
            )
        ]
        for cl in cs.get("syndication_clusters", []):
            lines.append(
                f"- Cluster `{cl['cluster_id']}`: {', '.join(cl['domains'])} "
                f"(exact 3-shingle Jaccard={cl['max_shingle_jaccard']:.2f}, count as 1 vote)"
            )
        lines.append("")
        for rep in payload["reports"]:
            lines.append(format_compact_report(rep))
            lines.append("")
        return "\n".join(lines).strip()

    src = payload["source"]
    s = payload["summary"]
    dom = src.get("domain") or "<local>"
    lines = [
        (
            f"### `{src['input']}` ({dom}) — `{s['recommended_min_budget']}` | "
            f"status=`{s['audit_status']}` | high={s['high_count']} warn={s['warning_count']} info={s['info_count']}"
        )
    ]
    actionable = [f for f in payload["findings"] if f["severity"] in {"high", "warning"}]
    for f in actionable[:6]:
        lines.append(f"- [{f['severity'].upper()}] `{f['rule_id']}` ({f['location']}): {f['evidence_snippet']}")
    info_findings = [f for f in payload["findings"] if f["severity"] == "info"]
    if info_findings:
        info_rules = sorted({f["rule_id"] for f in info_findings})
        lines.append(f"- [INFO] {', '.join(info_rules)}")
        for f in info_findings:
            if f["rule_id"] in {"INFO_BOT_UA_BLOCKED", "INFO_MEMORY_UNAVAILABLE"}:
                lines.append(f"  - `{f['rule_id']}` ({f['location']}): {f['evidence_snippet']}")
    targets = payload.get("verification_targets", [])
    if targets:
        lines.append("Targets to verify:")
        for t in targets[:5]:
            lines.append(f"- `{t['claim_type']}`: {t['text_snippet']}")
    return "\n".join(lines)


def _default_cli_memory_path() -> Path:
    env_override = os.environ.get("GEO_VETTER_MEMORY_DB", "").strip()
    if env_override:
        return Path(env_override)
    return Path.home() / ".cache" / "geo-vetter" / "fingerprints.sqlite3"


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audit_page.py",
        description="Deterministic HTML forensic auditor for GEO-Vetter (zero external dependencies).",
    )
    parser.add_argument("inputs", nargs="+", help="Local HTML file path(s) or http(s) URL(s).")
    parser.add_argument("--source-url", help="Override source URL for local HTML inputs without canonical meta.")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP fetch timeout in seconds.")
    parser.add_argument(
        "--format",
        choices=("json", "compact"),
        default="json",
        help="Output format: full JSON (default) or compact Markdown brief for low-token agents.",
    )
    parser.add_argument("--memory-db", type=Path, default=None, help="Path to SQLite cross-session LSH fingerprint DB.")
    parser.add_argument("--no-memory", action="store_true", help="Disable cross-session SQLite LSH memory lookup/writes.")
    parser.add_argument(
        "--diff-ua",
        action="store_true",
        help="For HTTP(S) URLs, fetch with both desktop Chrome UA and AI bot UAs to detect server-side cloaking.",
    )
    parser.add_argument(
        "--ua-profiles",
        default="gptbot,perplexitybot",
        help="Comma-separated bot UA profiles for --diff-ua (gptbot,perplexitybot,claudebot).",
    )
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    parser.add_argument("--output", help="Write output to file instead of stdout.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    bot_profiles = tuple(p.strip().lower() for p in args.ua_profiles.split(",") if p.strip())

    store: FingerprintStore | None = None
    memory_init_error: str | None = None
    if not args.no_memory:
        db_path = args.memory_db if args.memory_db is not None else _default_cli_memory_path()
        try:
            store = FingerprintStore(db_path)
        except (OSError, sqlite3.DatabaseError) as exc:
            store = None
            memory_init_error = f"init failed ({exc})"

    try:
        payload: dict[str, Any]
        if args.diff_ua:
            if len(args.inputs) == 1:
                payload = audit_url_differential(
                    args.inputs[0],
                    source_url=args.source_url,
                    bot_profiles=bot_profiles,
                    timeout=args.timeout,
                    memory_store=store,
                )
            else:
                payload = audit_batch(
                    args.inputs,
                    source_url=args.source_url,
                    timeout=args.timeout,
                    memory_store=store,
                    diff_ua=True,
                    bot_profiles=bot_profiles,
                )
        elif len(args.inputs) == 1:
            payload = audit_target(
                args.inputs[0],
                source_url=args.source_url,
                timeout=args.timeout,
                memory_store=store,
            )
        else:
            payload = audit_batch(
                args.inputs,
                source_url=args.source_url,
                timeout=args.timeout,
                memory_store=store,
            )
    finally:
        if store is not None:
            store.close()

    if memory_init_error is not None:
        _attach_memory_unavailable_to_payload(payload, memory_init_error)

    if args.format == "compact":
        rendered = format_compact_report(payload)
    else:
        rendered = json.dumps(payload, indent=2 if args.pretty else None, ensure_ascii=False)

    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    else:
        sys.stdout.write(rendered + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
