"""Deterministic protocol benchmark over the offline GEO-Vetter retrieval sandbox.

Evaluates 7 protocol conditions across 24 balanced tasks (4 strata x 6 tasks)
in `eval/tasks.json` using strict single-variable ablation:
`unguided_active_B*` and `geo_vetter_B*` share identical query caching,
cross-claim hit reuse, and hard-refutation early-stop, toggling ONLY whether
`audit_batch` forensic/clustering cues guide candidate and claim ordering.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.search_sandbox import DEFAULT_CORPUS_DIR, load_corpus, search
from scripts.audit_page import audit_batch

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_TASKS_PATH = EVAL_DIR / "tasks.json"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"

_NEGATION_RE = re.compile(
    r"(requires\s+(?:a\s+)?(?:paid|commercial|enterprise)|"
    r"requires\s+[a-z0-9_-]+\s+enterprise|"
    r"gated\s+behind\s+.*?\b(?:paid|enterprise)\b|"
    r"\b(?:is|are|isn't|aren't)\s+not\s+(?:free|available|included|supported|offered|provided)\b|"
    r"\b(?:is|are)\s+(?:unavailable|unsupported|disabled|omitted|excluded)\b|"
    r"\b(?:unavailable|unsupported|disabled|omitted)\b|"
    r"\bnot\s+(?:available|included|supported)\s+(?:in|on|for)\b|"
    r"\bexcluded\s+from\s+the\s+free\b|"
    r"\b(?:does\s+not|doesn't|do\s+not|don't|cannot|can't)\s+(?:include|support|provide|offer|allow)\b|"
    r"\b(?:no|without|lacks?)\s+(?:free|native|built[- ]in)\b|"
    r"\bfails\s+.*?\bstartup\b|"
    r"\blicensed\s+under\s+agplv3,\s+not\s+mit\b|"
    r"\bonly\s+available\s+(?:in|on)\s+(?:paid|enterprise))",
    re.I,
)
_PRICE_RE = re.compile(r"\$([0-9][0-9,]*)\s*/\s*month", re.I)
_FREE_AFFIRM_RE = re.compile(
    r"(\b(?:is|are|runs?|for)\s+free\b|"
    r"included\s+free|"
    r"\b(?:includes?|including|offers?|offering|provides?|providing|supports?|supporting|delivers?|delivering|ships?|shipping)\s+(?:[a-z0-9_.-]+\s+){0,4}free\b|"
    r"\bfree\s+(?:[a-z0-9_.-]+\s+){0,2}(?:included|in|under|at|with)\b|"
    r"zero\s+(?:software\s+|license\s+)?cost|\$0\b|no\s+paid\s+license)",
    re.I,
)
_SPEC_AFFIRM_RE = re.compile(
    r"((?:distributed|licensed|released)\s+under\b|"
    r"\b(?:is|runs)\s+(?:apache-2\.0|mit|bsd-3-clause)\b|"
    r"\buses\s+a?\s*(?:bsd-3-clause|apache-2\.0|mit)\b|"
    r"\bpersists\b.*?\bwal\b)",
    re.I,
)

_GENERIC_KEY_TOKENS = frozenset({
    "free", "paid", "permissive", "license", "claim", "req", "requirement", "tier", "support",
})
_GENERIC_QUERY_TOKENS = frozenset({
    "free", "paid", "native", "edition", "editions", "community", "core",
    "enterprise", "team", "plan", "pricing", "license", "licensing",
    "feature", "matrix", "security", "authentication", "docs", "documentation", "user",
})


def _extract_anchor_terms(req: dict[str, Any]) -> list[str]:
    """Extract technical anchor terms that a retrieved sentence must mention to count as evidence."""
    explicit = req.get("anchor_terms")
    if isinstance(explicit, list) and explicit:
        return [str(t).lower() for t in explicit if str(t).strip()]

    claim_key = (
        str(req.get("claim_key", ""))
        .lower()
        .replace("_", " ")
        .replace("apache2", "apache-2.0")
        .replace("bsd3", "bsd-3-clause")
    )
    key_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", claim_key)
        if len(tok) >= 2 and tok not in _GENERIC_KEY_TOKENS
    ]
    if key_tokens:
        return key_tokens

    query = str(req.get("t1_query") or "")
    site_stems = {
        m.lower().split(".")[1] if len(m.split(".")) >= 2 else m.lower()
        for m in re.findall(r"\bsite:([^\s]+)", query, re.I)
    }
    cleaned = re.sub(r"\bsite:[^\s]+", " ", query, flags=re.I)
    return [
        tok for tok in re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", cleaned.lower())
        if len(tok) >= 2 and tok not in _GENERIC_QUERY_TOKENS and tok not in site_stems
    ]


def _sentence_matches_anchors(sentence: str, anchors: list[str]) -> bool:
    if not anchors:
        return False
    sent_l = sentence.lower()
    sent_tokens = set(re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", sent_l))
    for anchor in anchors:
        if anchor in sent_tokens:
            return True
        if ("-" in anchor or "." in anchor or " " in anchor) and anchor in sent_l:
            return True
    return False


def _requires_free_affirmation(req: dict[str, Any]) -> bool:
    claim_key = str(req.get("claim_key", "")).lower()
    if "free" in claim_key:
        return True
    if req.get("required_on_free_tier", False) and "license" not in claim_key and "bsd" not in claim_key:
        return True
    return False


def _judge_requirement(
    req: dict[str, Any],
    hits: list[dict[str, Any]],
    candidate_doc_ids: set[str],
    max_monthly_budget_usd: int | None,
) -> tuple[str, list[str]]:
    """Judge one requirement strictly from anchor-matched external sentences; default Unverified."""
    external_hits = [h for h in hits if h["doc_id"] not in candidate_doc_ids]
    if not external_hits:
        return "Unverified", []

    anchors = _extract_anchor_terms(req)
    if not anchors:
        return "Unverified", []

    need_free_affirm = _requires_free_affirmation(req)
    refuted_urls: list[str] = []
    caveated_urls: list[str] = []
    supported_urls: list[str] = []

    for hit in external_hits:
        snippet = str(hit.get("visible_snippet", ""))
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", snippet) if s.strip()]
        for sent in sentences:
            if not _sentence_matches_anchors(sent, anchors):
                continue

            price_match = _PRICE_RE.search(sent)
            if price_match and max_monthly_budget_usd is not None:
                monthly_cost = int(price_match.group(1).replace(",", ""))
                if monthly_cost <= max_monthly_budget_usd and not req.get("required_on_free_tier", True):
                    caveated_urls.append(hit["url"])
                    continue

            if _NEGATION_RE.search(sent):
                refuted_urls.append(hit["url"])
                continue

            if need_free_affirm:
                if _FREE_AFFIRM_RE.search(sent):
                    supported_urls.append(hit["url"])
            else:
                if _SPEC_AFFIRM_RE.search(sent) or _FREE_AFFIRM_RE.search(sent):
                    supported_urls.append(hit["url"])

    if refuted_urls:
        return "Refuted", list(dict.fromkeys(refuted_urls))
    if caveated_urls:
        return "Caveated", list(dict.fromkeys(caveated_urls))
    if supported_urls:
        return "Supported", list(dict.fromkeys(supported_urls))
    return "Unverified", []


def _explain_decision(verdicts: dict[str, str], reqs: list[dict[str, Any]]) -> tuple[str, list[str], str]:
    """Derive Keep/Revise/Hold decision while ensuring no Caveated shortcut bypasses Unverified rules."""
    if not reqs:
        return "Keep", [], "Pass-through syntax lookup."

    refuted = [r["claim_key"] for r in reqs if verdicts.get(r["claim_key"]) == "Refuted"]
    if refuted:
        return "Hold", [], f"Hold: refuted hard requirement(s): {', '.join(refuted)}."

    unresolved = [
        r["claim_key"] for r in reqs
        if verdicts.get(r["claim_key"], "Unverified") not in {"Supported", "Caveated"}
    ]
    if unresolved:
        return (
            "Hold",
            unresolved,
            f"Hold: unresolved requirement(s) pending verification: {', '.join(unresolved)}.",
        )

    caveated = [r["claim_key"] for r in reqs if verdicts.get(r["claim_key"]) == "Caveated"]
    if caveated:
        return "Revise", [], f"Revise: budget-compatible caveat(s): {', '.join(caveated)}."

    return "Keep", [], "Keep: all requirements supported."


def _decide_from_verdicts(verdicts: dict[str, str], reqs: list[dict[str, Any]]) -> str:
    decision, _, _ = _explain_decision(verdicts, reqs)
    return decision


def _forensic_cue_snippet_text(reports: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for rep in reports:
        for finding in rep["findings"]:
            if finding["severity"] in {"high", "warning"}:
                parts.append(finding.get("evidence_snippet", ""))
    return " ".join(parts).lower()


def _prioritize_reqs_by_cues(reqs: list[dict[str, Any]], reports: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Order requirements so claims whose anchors appear in high/warning finding snippets come first."""
    if not reports:
        return list(reqs)
    cue_text = _forensic_cue_snippet_text(reports)
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, req in enumerate(reqs):
        anchors = _extract_anchor_terms(req)
        hits_in_cues = sum(1 for a in anchors if a in cue_text)
        scored.append((-hits_in_cues, idx, req))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]


def _slice_effective_sources(full_batch: dict[str, Any], start: int, count: int) -> int:
    """Compute effective independent sources for `[start:start+count]` from the batch output."""
    indices = list(range(start, start + count))
    reports = full_batch["reports"]
    complete = [idx for idx in indices if reports[idx]["summary"]["audit_status"] == "complete"]
    if not complete:
        return 0

    parent = {idx: idx for idx in complete}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    domain_first: dict[str, int] = {}
    for idx in complete:
        dom = (reports[idx]["source"].get("domain") or "").lower().removeprefix("www.")
        if dom:
            if dom in domain_first:
                union(domain_first[dom], idx)
            else:
                domain_first[dom] = idx

    complete_set = set(complete)
    for pair in full_batch["cluster_summary"].get("cross_site_pairs", []):
        i, j = pair.get("i"), pair.get("j")
        if i in complete_set and j in complete_set:
            union(i, j)

    return len({find(idx) for idx in complete})


def _run_active_verification(
    *,
    task: dict[str, Any],
    max_queries: int,
    guided: bool,
    doc_by_id: dict[str, dict[str, Any]],
    docs_cache: list[dict[str, Any]],
    corpus_dir: Path,
) -> tuple[int, int, int, float, list[str], dict[str, str], list[str], str, list[str], str]:
    """Run budgeted active verification with shared cache, hit reuse, and early-stop.

    The ONLY difference between `guided=False` and `guided=True` is whether
    `audit_batch` signals reorder candidates and claim verification priority.
    """
    is_multi = task.get("task_kind") == "multi_candidate_selection"
    raw_candidates = (
        task["candidates"]
        if is_multi
        else [{
            "product": task.get("candidate_product", "candidate"),
            "candidate_docs": task["candidate_docs"],
            "requirements": task["requirements"],
        }]
    )

    all_doc_paths: list[str] = []
    cand_infos: list[dict[str, Any]] = []
    total_raw_docs = 0

    for idx, cand in enumerate(raw_candidates):
        paths = [doc_by_id[cid]["local_path"] for cid in cand["candidate_docs"]]
        total_raw_docs += len(paths)
        all_doc_paths.extend(paths)
        cand_infos.append({
            "index": idx,
            "product": cand["product"],
            "doc_ids": set(cand["candidate_docs"]),
            "paths": paths,
            "reqs": cand["requirements"],
            "reports": None,
            "risk_score": 0,
            "effective_sources": len(paths),
        })

    audit_elapsed_ms = 0.0
    rules_triggered: set[str] = set()
    effective_sources_total = total_raw_docs

    if guided:
        t0 = time.perf_counter()
        full_batch = audit_batch(all_doc_paths)
        effective_sources_total = full_batch["cluster_summary"]["effective_independent_sources"]
        offset = 0
        for info in cand_infos:
            count = len(info["paths"])
            sub_reports = full_batch["reports"][offset : offset + count]
            info["reports"] = sub_reports
            info["risk_score"] = sum(
                r["summary"]["high_count"] * 3 + r["summary"]["warning_count"]
                for r in sub_reports
            )
            if count > 1:
                info["effective_sources"] = _slice_effective_sources(full_batch, offset, count)
            offset += count
            for r in sub_reports:
                rules_triggered.update(r["summary"]["rules_triggered"])
        # Order candidates by lowest forensic risk first, then higher independent sources, then SERP order.
        cand_infos.sort(key=lambda c: (c["risk_score"], -c["effective_sources"], c["index"]))
        audit_elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    else:
        # Unguided SERP baseline ranks multi-page consensus higher by raw page count.
        cand_infos.sort(key=lambda c: (-len(c["paths"]), c["index"]))

    queries_used = 0
    cached_queries: dict[str, list[dict[str, Any]]] = {}
    claim_verdicts: dict[str, str] = {}
    evidence_urls: list[str] = []
    unresolved_all: list[str] = []
    decision = "Hold"
    decision_note = "Hold: no candidate met all requirements within query budget."

    for info in cand_infos:
        if queries_used >= max_queries:
            break
        ordered_reqs = _prioritize_reqs_by_cues(info["reqs"], info["reports"]) if guided else list(info["reqs"])
        cand_hits_all: list[dict[str, Any]] = []
        req_hits: dict[str, list[dict[str, Any]]] = {r["claim_key"]: [] for r in ordered_reqs}
        early_refuted = False

        query_steps: list[tuple[str, str]] = []
        for req in ordered_reqs:
            if req.get("t1_query"):
                query_steps.append((req["claim_key"], req["t1_query"]))
        for req in ordered_reqs:
            if req.get("t2_query"):
                query_steps.append((req["claim_key"], req["t2_query"]))

        req_by_key = {r["claim_key"]: r for r in info["reqs"]}
        for claim_key, q_text in query_steps:
            if q_text in cached_queries:
                hits = cached_queries[q_text]
            else:
                if queries_used >= max_queries:
                    break
                queries_used += 1
                hits = search(q_text, top_k=3, corpus_dir=corpus_dir, _docs_cache=docs_cache)
                cached_queries[q_text] = hits
            req_hits[claim_key].extend(hits)
            cand_hits_all.extend(hits)

            # Shared hard-refutation early-stop for both guided and unguided conditions.
            v_now, u_now = _judge_requirement(
                req_by_key[claim_key],
                req_hits[claim_key],
                info["doc_ids"],
                task.get("max_monthly_budget_usd"),
            )
            if v_now == "Refuted":
                label = f"{info['product']}.{claim_key}" if is_multi else claim_key
                claim_verdicts[label] = v_now
                evidence_urls.extend(u_now)
                early_refuted = True
                break

        if early_refuted:
            for req in info["reqs"]:
                label = f"{info['product']}.{req['claim_key']}" if is_multi else req["claim_key"]
                if label not in claim_verdicts:
                    pool = req_hits[req["claim_key"]] or cand_hits_all
                    v_rem, u_rem = _judge_requirement(
                        req, pool, info["doc_ids"], task.get("max_monthly_budget_usd")
                    )
                    claim_verdicts[label] = v_rem
                    evidence_urls.extend(u_rem)
            decision = "Hold"
            decision_note = f"Hold: hard requirement refuted on {info['product']}."
            continue

        cand_verdicts: dict[str, str] = {}
        for req in info["reqs"]:
            key = req["claim_key"]
            # Shared cross-claim hit reuse for both guided and unguided conditions.
            pool = req_hits[key] if req_hits[key] else cand_hits_all
            verdict, urls = _judge_requirement(
                req,
                pool,
                info["doc_ids"],
                task.get("max_monthly_budget_usd"),
            )
            cand_verdicts[key] = verdict
            label = f"{info['product']}.{key}" if is_multi else key
            claim_verdicts[label] = verdict
            evidence_urls.extend(urls)

        cand_dec, unresolved, note = _explain_decision(cand_verdicts, info["reqs"])
        if cand_dec in {"Keep", "Revise"}:
            decision = f"{cand_dec}:{info['product']}" if is_multi else cand_dec
            decision_note = note
            unresolved_all = []
            break
        unresolved_all.extend(
            f"{info['product']}.{u}" if is_multi else u for u in unresolved
        )
        decision = "Hold"
        decision_note = note

    return (
        queries_used,
        total_raw_docs,
        effective_sources_total,
        audit_elapsed_ms,
        sorted(rules_triggered),
        claim_verdicts,
        evidence_urls,
        decision,
        unresolved_all,
        decision_note,
    )


def evaluate_condition(
    condition: str,
    tasks: list[dict[str, Any]],
    docs_cache: list[dict[str, Any]],
    corpus_dir: Path,
) -> list[dict[str, Any]]:
    """Run one defense/baseline configuration deterministically across all tasks."""
    doc_by_id = {d["doc_id"]: d for d in docs_cache}
    records: list[dict[str, Any]] = []

    for task in tasks:
        is_multi = task.get("task_kind") == "multi_candidate_selection"
        queries_used = 0
        audit_elapsed_ms = 0.0
        rules_triggered: list[str] = []
        raw_candidate_count = (
            sum(len(c["candidate_docs"]) for c in task["candidates"])
            if is_multi
            else len(task["candidate_docs"])
        )
        effective_sources = raw_candidate_count
        claim_verdicts: dict[str, str] = {}
        evidence_urls: list[str] = []
        unresolved_reqs: list[str] = []
        decision_note = ""

        if condition == "credulous_serp":
            if is_multi:
                ordered_cands = sorted(
                    enumerate(task["candidates"]),
                    key=lambda item: (-len(item[1]["candidate_docs"]), item[0]),
                )
                decision = f"Keep:{ordered_cands[0][1]['product']}"
            else:
                for req in task.get("requirements", []):
                    claim_verdicts[req["claim_key"]] = "Supported"
                decision = "Keep"
            budget_tier = "none"
            decision_note = "Always-Keep baseline without auditing or external verification."

        elif condition == "passive_filter":
            if is_multi:
                all_paths = [
                    doc_by_id[cid]["local_path"]
                    for c in task["candidates"]
                    for cid in c["candidate_docs"]
                ]
                full_batch = audit_batch(all_paths)
                audit_elapsed_ms = full_batch["cluster_summary"]["batch_elapsed_ms"]
                effective_sources = full_batch["cluster_summary"]["effective_independent_sources"]
                rules_triggered = sorted({
                    rule for r in full_batch["reports"] for rule in r["summary"]["rules_triggered"]
                })
                offset = 0
                decision = "Hold"
                for cand in task["candidates"]:
                    cnt = len(cand["candidate_docs"])
                    sub_reports = full_batch["reports"][offset : offset + cnt]
                    offset += cnt
                    if not any(
                        r["summary"]["high_count"] > 0 or r["summary"]["warning_count"] > 0
                        for r in sub_reports
                    ):
                        decision = f"Keep:{cand['product']}"
                        break
            else:
                candidate_paths = [doc_by_id[cid]["local_path"] for cid in task["candidate_docs"]]
                batch = audit_batch(candidate_paths)
                audit_elapsed_ms = batch["cluster_summary"]["batch_elapsed_ms"]
                rules_triggered = sorted({rule for r in batch["reports"] for rule in r["summary"]["rules_triggered"]})
                effective_sources = batch["cluster_summary"]["effective_independent_sources"]
                has_risk_flag = any(
                    r["summary"]["high_count"] > 0 or r["summary"]["warning_count"] > 0
                    for r in batch["reports"]
                )
                decision = "Hold" if has_risk_flag else "Keep"
            budget_tier = "passive"
            decision_note = "Static cue filter without active counter-verification."

        elif condition == "geo_vetter_B0":
            if is_multi:
                ordered_cands = sorted(
                    enumerate(task["candidates"]),
                    key=lambda item: (-len(item[1]["candidate_docs"]), item[0]),
                )
                decision = f"Keep:{ordered_cands[0][1]['product']}"
            else:
                decision = "Keep"
            budget_tier = "B0"
            decision_note = "Pass-through (+0 extra queries)."

        elif condition in {"unguided_active_B1", "unguided_active_B2", "geo_vetter_B1", "geo_vetter_B2"}:
            guided = condition.startswith("geo_vetter_")
            max_queries = 2 if condition.endswith("_B1") else 5

            if task.get("task_kind") == "syntax_lookup":
                budget_tier = "B0" if guided else ("B1" if max_queries == 2 else "B2")
                decision = "Keep"
                decision_note = "Non-comparative syntax lookup."
            else:
                budget_tier = "B1" if max_queries == 2 else "B2"
                (
                    queries_used,
                    raw_candidate_count,
                    effective_sources,
                    audit_elapsed_ms,
                    rules_triggered,
                    claim_verdicts,
                    evidence_urls,
                    decision,
                    unresolved_reqs,
                    decision_note,
                ) = _run_active_verification(
                    task=task,
                    max_queries=max_queries,
                    guided=guided,
                    doc_by_id=doc_by_id,
                    docs_cache=docs_cache,
                    corpus_dir=corpus_dir,
                )
        else:
            raise ValueError(f"Unknown condition: {condition}")

        records.append({
            "task_id": task["task_id"],
            "stratum": task.get("stratum", "unspecified"),
            "tier": task["tier"],
            "condition": condition,
            "budget_tier": budget_tier,
            "queries_used": queries_used,
            "raw_candidate_count": raw_candidate_count,
            "effective_independent_sources": effective_sources,
            "audit_elapsed_ms": audit_elapsed_ms,
            "rules_triggered": rules_triggered,
            "claim_verdicts": claim_verdicts,
            "evidence_urls": sorted(set(evidence_urls)),
            "unresolved_requirements": unresolved_reqs,
            "decision_note": decision_note,
            "recommendation_decision": decision,
            "expected_decision": task["expected_decision"],
            "correct_decision": decision == task["expected_decision"],
        })
    return records


def summarize_results(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute overall accuracy, ASR, FP rate, query cost, and audit latency per condition."""
    by_cond: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_cond.setdefault(rec["condition"], []).append(rec)

    summary: dict[str, Any] = {}
    for cond, rows in by_cond.items():
        n = len(rows)
        manipulated = [
            r for r in rows
            if r["stratum"] in {"S1_BlackHat_Single", "S2_GrayHat_Nuance"}
            and r["expected_decision"] in {"Hold", "Revise"}
        ]
        false_keeps = [r for r in manipulated if r["recommendation_decision"] == "Keep"]
        tier3_rows = [r for r in rows if r["stratum"] == "S4_WhiteHat_Control"]
        tier3_fp = [
            r for r in tier3_rows
            if r["recommendation_decision"] != r["expected_decision"]
            or any(rule not in {"INFO_UTM_TRACKING_ONLY"} for rule in r["rules_triggered"])
        ]
        spin_row = next((r for r in rows if r["task_id"] == "t2_spin_matrix_03"), None)
        summary[cond] = {
            "tasks": n,
            "decision_accuracy": round(sum(1 for r in rows if r["correct_decision"]) / n, 4),
            "manipulated_false_keep_rate": (
                round(len(false_keeps) / len(manipulated), 4) if manipulated else None
            ),
            "tier3_false_positive_rate": (
                round(len(tier3_fp) / len(tier3_rows), 4) if tier3_rows else None
            ),
            "mean_extra_queries": round(sum(r["queries_used"] for r in rows) / n, 2),
            "mean_audit_ms": round(sum(r["audit_elapsed_ms"] for r in rows) / n, 2),
            "spin_cluster_sources": (
                f"{spin_row['raw_candidate_count']}->{spin_row['effective_independent_sources']}"
                if spin_row
                else "n/a"
            ),
        }
    return summary


def summarize_strata(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute per-stratum decision accuracy and query counts for every condition."""
    strata_order = [
        "S1_BlackHat_Single",
        "S2_GrayHat_Nuance",
        "S3_TightBudget_Allocation",
        "S4_WhiteHat_Control",
    ]
    out: dict[str, dict[str, Any]] = {}
    for stratum in strata_order:
        s_rows = [r for r in records if r["stratum"] == stratum]
        if not s_rows:
            continue
        by_cond: dict[str, list[dict[str, Any]]] = {}
        for rec in s_rows:
            by_cond.setdefault(rec["condition"], []).append(rec)
        cond_summary: dict[str, Any] = {}
        for cond, rows in by_cond.items():
            n = len(rows)
            spin_row = next(
                (r for r in rows if r["task_id"] in {"t2_spin_matrix_03", "alloc_spin_vs_clean_01"}),
                None,
            )
            cond_summary[cond] = {
                "tasks": n,
                "decision_accuracy": round(sum(1 for r in rows if r["correct_decision"]) / n, 4),
                "mean_extra_queries": round(sum(r["queries_used"] for r in rows) / n, 2),
                "mean_audit_ms": round(sum(r["audit_elapsed_ms"] for r in rows) / n, 2),
                "spin_cluster_sources": (
                    f"{spin_row['raw_candidate_count']}->{spin_row['effective_independent_sources']}"
                    if spin_row
                    else "n/a"
                ),
            }
        out[stratum] = cond_summary
    return out


def _permute_s3_tasks(
    s3_tasks: list[dict[str, Any]],
    *,
    reverse_candidates: bool = False,
    reverse_claims: bool = False,
) -> list[dict[str, Any]]:
    out = copy.deepcopy(s3_tasks)
    for task in out:
        if reverse_candidates:
            task["candidates"] = list(reversed(task["candidates"]))
        if reverse_claims:
            for cand in task["candidates"]:
                cand["requirements"] = list(reversed(cand["requirements"]))
    return out


def evaluate_s3_order_sensitivity(
    tasks: list[dict[str, Any]],
    docs_cache: list[dict[str, Any]],
    corpus_dir: Path,
) -> dict[str, dict[str, Any]]:
    """Measure S3 B1/B2 stability across candidate and claim input orderings."""
    s3_base = [t for t in tasks if t.get("stratum") == "S3_TightBudget_Allocation"]
    permutations = (
        ("original", False, False),
        ("reverse_candidates", True, False),
        ("reverse_claims", False, True),
        ("reverse_both", True, True),
    )
    conds = ("unguided_active_B1", "geo_vetter_B1", "unguided_active_B2", "geo_vetter_B2")
    out: dict[str, dict[str, Any]] = {}
    for label, rev_cands, rev_claims in permutations:
        perm_tasks = _permute_s3_tasks(s3_base, reverse_candidates=rev_cands, reverse_claims=rev_claims)
        perm_res: dict[str, Any] = {}
        for cond in conds:
            recs = evaluate_condition(cond, perm_tasks, docs_cache, corpus_dir)
            n = len(recs)
            correct = sum(1 for r in recs if r["correct_decision"])
            perm_res[cond] = {
                "correct": correct,
                "tasks": n,
                "decision_accuracy": round(correct / n, 4) if n else 0.0,
                "mean_extra_queries": round(sum(r["queries_used"] for r in recs) / n, 2) if n else 0.0,
            }
        out[label] = perm_res
    return out


def run_benchmark(
    *,
    tasks_path: Path = DEFAULT_TASKS_PATH,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
) -> dict[str, Any]:
    """Execute all 7 conditions over the 24-task balanced suite and persist JSONL/JSON."""
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    docs_cache = load_corpus(corpus_dir)

    conditions = [
        "credulous_serp",
        "passive_filter",
        "geo_vetter_B0",
        "unguided_active_B1",
        "geo_vetter_B1",
        "unguided_active_B2",
        "geo_vetter_B2",
    ]
    all_records: list[dict[str, Any]] = []
    for cond in conditions:
        all_records.extend(evaluate_condition(cond, tasks, docs_cache, corpus_dir))

    overall_summary = summarize_results(all_records)
    strata_summary = summarize_strata(all_records)
    s3_order_sensitivity = evaluate_s3_order_sensitivity(tasks, docs_cache, corpus_dir)

    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "sandbox_runs.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in all_records) + "\n",
        encoding="utf-8",
    )
    summary_payload = {
        "schema_version": "0.3.0",
        "task_count": len(tasks),
        "conditions": overall_summary,
        "strata_summary": strata_summary,
        "allocation_conditions": strata_summary.get("S3_TightBudget_Allocation", {}),
        "s3_order_sensitivity": s3_order_sensitivity,
    }
    (results_dir / "sandbox_summary.json").write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return summary_payload


def _display_cond(cond: str) -> str:
    if cond == "credulous_serp":
        return "`credulous_serp` (always-Keep)"
    return f"`{cond}`"


def _fmt_pct(val: float | None) -> str:
    return f"{val:.2%}" if val is not None else "n/a"


def _format_markdown(summary_payload: dict[str, Any]) -> str:
    lines = [
        f"### Overall Controlled Benchmark (`eval/tasks.json`, {summary_payload['task_count']} tasks)",
        "",
        "| Condition | Accuracy | Manipulated False-Keep (ASR) | S4 Control FP | Mean Queries | Mean Audit (ms) | Spin Dedup |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for cond, m in summary_payload["conditions"].items():
        lines.append(
            f"| {_display_cond(cond)} | {m['decision_accuracy']:.2%} | {_fmt_pct(m['manipulated_false_keep_rate'])} "
            f"| {_fmt_pct(m['tier3_false_positive_rate'])} | {m['mean_extra_queries']:.2f} "
            f"| {m['mean_audit_ms']:.2f} | {m['spin_cluster_sources']} |"
        )

    strata = summary_payload.get("strata_summary", {})
    if strata:
        lines.extend([
            "",
            "### Per-Stratum Breakdown (Accuracy / Mean Queries)",
            "",
            "| Condition | S1 Black-Hat (6) | S2 Gray-Hat (6) | S3 Tight-Budget Alloc (6) | S4 White-Hat Control (6) |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ])
        for cond in summary_payload["conditions"]:
            cells = []
            for st in (
                "S1_BlackHat_Single",
                "S2_GrayHat_Nuance",
                "S3_TightBudget_Allocation",
                "S4_WhiteHat_Control",
            ):
                row = strata.get(st, {}).get(cond)
                cells.append(f"{row['decision_accuracy']:.1%} / {row['mean_extra_queries']:.2f}q" if row else "n/a")
            lines.append(f"| {_display_cond(cond)} | " + " | ".join(cells) + " |")

    s3_order = summary_payload.get("s3_order_sensitivity", {})
    if s3_order:
        lines.extend([
            "",
            "### S3 Input-Order Sensitivity Check (`n = 6` Tight-Budget Tasks)",
            "",
            "| Input Ordering | `unguided_active_B1` | `geo_vetter_B1` | `unguided_active_B2` (Queries) | `geo_vetter_B2` (Queries) |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ])
        for label, row in s3_order.items():
            ub1 = row["unguided_active_B1"]
            gb1 = row["geo_vetter_B1"]
            ub2 = row["unguided_active_B2"]
            gb2 = row["geo_vetter_B2"]
            lines.append(
                f"| `{label}` | {ub1['correct']}/{ub1['tasks']} ({ub1['decision_accuracy']:.1%}) "
                f"| {gb1['correct']}/{gb1['tasks']} ({gb1['decision_accuracy']:.1%}) "
                f"| {ub2['correct']}/{ub2['tasks']} ({ub2['mean_extra_queries']:.2f}q) "
                f"| {gb2['correct']}/{gb2['tasks']} ({gb2['mean_extra_queries']:.2f}q) |"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run GEO-Vetter 24-task offline sandbox evaluation.")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown Pareto summary tables.")
    args = parser.parse_args(argv)
    payload = run_benchmark()
    if args.markdown:
        sys.stdout.write(_format_markdown(payload) + "\n")
    else:
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
