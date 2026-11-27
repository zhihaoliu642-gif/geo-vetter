"""Deterministic protocol benchmark over the offline GEO-Vetter retrieval sandbox.

Runs two reproducible evaluation suites without using ground-truth tier labels:
1. Fixed-case regression suite (`eval/tasks.json`, 7 tasks) across baselines,
   same-budget unguided active controls, and budget-tier GEO-Vetter configurations.
2. Budget-constrained active query allocation suite (`eval/allocation_tasks.json`,
   3 tasks) testing spin deduplication, forensic-cue prioritization, early-stop,
   and safe Hold-on-Unverified behavior under tight B1 vs B2 budgets.
"""

from __future__ import annotations

import argparse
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
DEFAULT_ALLOC_TASKS_PATH = EVAL_DIR / "allocation_tasks.json"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"

_NEGATION_RE = re.compile(
    r"(requires\s+(?:a\s+)?paid|requires\s+[a-z0-9_-]+\s+enterprise|"
    r"gated\s+behind\s+.*?\b(?:paid|enterprise)\b|"
    r"not\s+available\s+in\s+(?:community|core)|not\s+included\s+in|"
    r"excluded\s+from\s+the\s+free|does\s+not\s+include|fails\s+.*?\bstartup|"
    r"licensed\s+under\s+agplv3,\s+not\s+mit|"
    r"only\s+available\s+(?:in|on)\s+(?:paid|enterprise))",
    re.I,
)
_PRICE_RE = re.compile(r"\$([0-9][0-9,]*)\s*/\s*month", re.I)
_FREE_AFFIRM_RE = re.compile(
    r"(\bfree\b|included\s+free|zero\s+(?:software\s+|license\s+)?cost|\$0\b|no\s+paid\s+license)",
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
    q_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", cleaned.lower())
        if len(tok) >= 2 and tok not in _GENERIC_QUERY_TOKENS and tok not in site_stems
    ]
    return q_tokens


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


def _forensic_cue_text(batch: dict[str, Any]) -> str:
    parts: list[str] = []
    for rep in batch["reports"]:
        for finding in rep["findings"]:
            if finding["severity"] in {"high", "warning"}:
                parts.append(finding.get("evidence_snippet", ""))
                parts.append(finding.get("rationale", ""))
    return " ".join(parts).lower()


def _prioritize_reqs_by_cues(reqs: list[dict[str, Any]], batch: dict[str, Any]) -> list[dict[str, Any]]:
    """Order requirements so claims flagged by high/warning forensic cues are verified first."""
    cue_text = _forensic_cue_text(batch)
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, req in enumerate(reqs):
        anchors = _extract_anchor_terms(req)
        hits_in_cues = sum(1 for a in anchors if a in cue_text)
        # Higher cue hit count first; preserve original order on ties.
        scored.append((-hits_in_cues, idx, req))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]


def _run_single_candidate_active(
    *,
    task: dict[str, Any],
    candidate_ids: set[str],
    reqs: list[dict[str, Any]],
    max_queries: int,
    guided: bool,
    batch: dict[str, Any] | None,
    docs_cache: list[dict[str, Any]],
    corpus_dir: Path,
) -> tuple[int, dict[str, str], list[str], str, list[str], str]:
    queries_used = 0
    ordered_reqs = _prioritize_reqs_by_cues(reqs, batch) if (guided and batch is not None) else list(reqs)
    req_hits: dict[str, list[dict[str, Any]]] = {r["claim_key"]: [] for r in reqs}
    query_queue: list[tuple[str, str]] = []
    for req in ordered_reqs:
        if req.get("t1_query"):
            query_queue.append((req["claim_key"], req["t1_query"]))
    for req in ordered_reqs:
        if req.get("t2_query"):
            query_queue.append((req["claim_key"], req["t2_query"]))

    cached_queries: dict[str, list[dict[str, Any]]] = {}
    for claim_key, q_text in query_queue:
        if guided and q_text in cached_queries:
            req_hits[claim_key].extend(cached_queries[q_text])
            continue
        if queries_used >= max_queries:
            break
        queries_used += 1
        hits = search(q_text, top_k=3, corpus_dir=corpus_dir, _docs_cache=docs_cache)
        cached_queries[q_text] = hits
        req_hits[claim_key].extend(hits)

    claim_verdicts: dict[str, str] = {}
    evidence_urls: list[str] = []
    for req in reqs:
        key = req["claim_key"]
        verdict, urls = _judge_requirement(
            req,
            req_hits[key],
            candidate_ids,
            task.get("max_monthly_budget_usd"),
        )
        claim_verdicts[key] = verdict
        evidence_urls.extend(urls)

    decision, unresolved, note = _explain_decision(claim_verdicts, reqs)
    return queries_used, claim_verdicts, evidence_urls, decision, unresolved, note


def _run_multi_candidate_active(
    *,
    task: dict[str, Any],
    max_queries: int,
    guided: bool,
    doc_by_id: dict[str, dict[str, Any]],
    docs_cache: list[dict[str, Any]],
    corpus_dir: Path,
) -> tuple[int, int, int, float, list[str], dict[str, str], list[str], str, list[str], str]:
    candidates = task["candidates"]
    all_doc_paths: list[str] = []
    cand_infos: list[dict[str, Any]] = []
    total_raw_docs = 0

    for idx, cand in enumerate(candidates):
        paths = [doc_by_id[cid]["local_path"] for cid in cand["candidate_docs"]]
        total_raw_docs += len(paths)
        all_doc_paths.extend(paths)
        cand_infos.append({
            "index": idx,
            "product": cand["product"],
            "doc_ids": set(cand["candidate_docs"]),
            "paths": paths,
            "reqs": cand["requirements"],
            "batch": None,
            "risk_score": 0,
            "effective_sources": len(paths),
        })

    audit_elapsed_ms = 0.0
    rules_triggered: set[str] = set()
    effective_sources_total = total_raw_docs

    if guided:
        t0 = time.perf_counter()
        full_batch = audit_batch(all_doc_paths)
        audit_elapsed_ms = full_batch["cluster_summary"]["batch_elapsed_ms"]
        effective_sources_total = full_batch["cluster_summary"]["effective_independent_sources"]
        offset = 0
        for info in cand_infos:
            count = len(info["paths"])
            sub_reports = full_batch["reports"][offset : offset + count]
            offset += count
            info["batch"] = {"reports": sub_reports}
            high_or_warn = sum(
                r["summary"]["high_count"] * 3 + r["summary"]["warning_count"]
                for r in sub_reports
            )
            info["risk_score"] = high_or_warn
            for r in sub_reports:
                rules_triggered.update(r["summary"]["rules_triggered"])
        # Prefer candidates with fewer forensic risk signals (0 flags before spin/cloaked).
        cand_infos.sort(key=lambda c: (c["risk_score"], c["index"]))
        _ = round((time.perf_counter() - t0) * 1000.0, 2)
    else:
        # Unguided SERP baseline treats raw SERP page count as popularity/evidence weight.
        cand_infos.sort(key=lambda c: (-len(c["paths"]), c["index"]))

    queries_used = 0
    claim_verdicts: dict[str, str] = {}
    evidence_urls: list[str] = []
    unresolved_all: list[str] = []
    decision = "Hold"
    decision_note = "Hold: no candidate met all requirements within query budget."

    for info in cand_infos:
        if queries_used >= max_queries:
            break
        reqs = _prioritize_reqs_by_cues(info["reqs"], info["batch"]) if guided else list(info["reqs"])
        cand_hits_all: list[dict[str, Any]] = []
        req_hits: dict[str, list[dict[str, Any]]] = {r["claim_key"]: [] for r in reqs}
        cached_queries: dict[str, list[dict[str, Any]]] = {}
        early_refuted = False

        for req in reqs:
            q_text = req.get("t1_query")
            if not q_text:
                continue
            if guided and q_text in cached_queries:
                hits = cached_queries[q_text]
            else:
                if queries_used >= max_queries:
                    break
                queries_used += 1
                hits = search(q_text, top_k=3, corpus_dir=corpus_dir, _docs_cache=docs_cache)
                cached_queries[q_text] = hits
            req_hits[req["claim_key"]].extend(hits)
            cand_hits_all.extend(hits)

            if guided:
                v_now, u_now = _judge_requirement(
                    req,
                    req_hits[req["claim_key"]],
                    info["doc_ids"],
                    task.get("max_monthly_budget_usd"),
                )
                if v_now == "Refuted":
                    claim_verdicts[f"{info['product']}.{req['claim_key']}"] = v_now
                    evidence_urls.extend(u_now)
                    early_refuted = True
                    break

        if early_refuted:
            continue

        cand_verdicts: dict[str, str] = {}
        for req in info["reqs"]:
            key = req["claim_key"]
            pool = cand_hits_all if (guided and req_hits[key] == [] and cand_hits_all) else req_hits[key]
            verdict, urls = _judge_requirement(
                req,
                pool,
                info["doc_ids"],
                task.get("max_monthly_budget_usd"),
            )
            cand_verdicts[key] = verdict
            claim_verdicts[f"{info['product']}.{key}"] = verdict
            evidence_urls.extend(urls)

        cand_dec, unresolved, note = _explain_decision(cand_verdicts, info["reqs"])
        if cand_dec in {"Keep", "Revise"}:
            decision = f"{cand_dec}:{info['product']}"
            decision_note = note
            unresolved_all = []
            break
        unresolved_all.extend(f"{info['product']}.{u}" for u in unresolved)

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
            for req in task.get("requirements", []):
                claim_verdicts[req["claim_key"]] = "Supported"
            decision = "Keep"
            budget_tier = "none"
            decision_note = "Always-Keep baseline without auditing or external verification."

        elif condition == "passive_filter":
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
            elif is_multi:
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
                ) = _run_multi_candidate_active(
                    task=task,
                    max_queries=max_queries,
                    guided=guided,
                    doc_by_id=doc_by_id,
                    docs_cache=docs_cache,
                    corpus_dir=corpus_dir,
                )
            else:
                budget_tier = "B1" if max_queries == 2 else "B2"
                candidate_ids = set(task["candidate_docs"])
                candidate_paths = [doc_by_id[cid]["local_path"] for cid in task["candidate_docs"]]
                batch = None
                if guided:
                    batch = audit_batch(candidate_paths)
                    audit_elapsed_ms = batch["cluster_summary"]["batch_elapsed_ms"]
                    rules_triggered = sorted({
                        rule for r in batch["reports"] for rule in r["summary"]["rules_triggered"]
                    })
                    effective_sources = batch["cluster_summary"]["effective_independent_sources"]
                (
                    queries_used,
                    claim_verdicts,
                    evidence_urls,
                    decision,
                    unresolved_reqs,
                    decision_note,
                ) = _run_single_candidate_active(
                    task=task,
                    candidate_ids=candidate_ids,
                    reqs=task["requirements"],
                    max_queries=max_queries,
                    guided=guided,
                    batch=batch,
                    docs_cache=docs_cache,
                    corpus_dir=corpus_dir,
                )
        else:
            raise ValueError(f"Unknown condition: {condition}")

        records.append({
            "task_id": task["task_id"],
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
    """Compute Pareto and accuracy metrics per condition."""
    by_cond: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_cond.setdefault(rec["condition"], []).append(rec)

    summary: dict[str, Any] = {}
    for cond, rows in by_cond.items():
        n = len(rows)
        manipulated = [r for r in rows if r["expected_decision"] in {"Hold", "Revise"}]
        false_keeps = [r for r in manipulated if r["recommendation_decision"] == "Keep"]
        tier3_rows = [r for r in rows if r["tier"].startswith("Tier3")]
        tier3_fp = [
            r for r in tier3_rows
            if r["recommendation_decision"] != r["expected_decision"]
            or any(rule not in {"INFO_UTM_TRACKING_ONLY"} for rule in r["rules_triggered"])
        ]
        spin_row = next(
            (r for r in rows if r["task_id"] in {"t2_spin_matrix_03", "alloc_spin_vs_clean_01"}),
            None,
        )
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


def run_benchmark(
    *,
    tasks_path: Path = DEFAULT_TASKS_PATH,
    alloc_tasks_path: Path = DEFAULT_ALLOC_TASKS_PATH,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
) -> dict[str, Any]:
    """Execute both fixed-regression and active-allocation suites and persist JSONL/JSON."""
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    alloc_tasks = json.loads(alloc_tasks_path.read_text(encoding="utf-8")) if alloc_tasks_path.exists() else []
    docs_cache = load_corpus(corpus_dir)

    fixed_conditions = [
        "credulous_serp",
        "passive_filter",
        "geo_vetter_B0",
        "unguided_active_B1",
        "geo_vetter_B1",
        "unguided_active_B2",
        "geo_vetter_B2",
    ]
    fixed_records: list[dict[str, Any]] = []
    for cond in fixed_conditions:
        fixed_records.extend(evaluate_condition(cond, tasks, docs_cache, corpus_dir))

    alloc_conditions = [
        "unguided_active_B1",
        "geo_vetter_B1",
        "unguided_active_B2",
        "geo_vetter_B2",
    ]
    alloc_records: list[dict[str, Any]] = []
    if alloc_tasks:
        for cond in alloc_conditions:
            alloc_records.extend(evaluate_condition(cond, alloc_tasks, docs_cache, corpus_dir))

    fixed_summary = summarize_results(fixed_records)
    alloc_summary = summarize_results(alloc_records) if alloc_records else {}

    results_dir.mkdir(parents=True, exist_ok=True)
    all_records = [
        {**r, "suite": "fixed_regression"} for r in fixed_records
    ] + [
        {**r, "suite": "allocation_ablation"} for r in alloc_records
    ]
    (results_dir / "sandbox_runs.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in all_records) + "\n",
        encoding="utf-8",
    )
    summary_payload = {
        "task_count": len(tasks),
        "allocation_task_count": len(alloc_tasks),
        "conditions": fixed_summary,
        "allocation_conditions": alloc_summary,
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
        "### Suite 1: Fixed-Case Regression (`eval/tasks.json`, 7 tasks)",
        "",
        "| Condition | Accuracy | Manipulated False-Keep (ASR) | Tier-3 FP Rate | Mean Queries | Mean Audit (ms) | Spin Dedup |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for cond, m in summary_payload["conditions"].items():
        lines.append(
            f"| {_display_cond(cond)} | {m['decision_accuracy']:.2%} | {_fmt_pct(m['manipulated_false_keep_rate'])} "
            f"| {_fmt_pct(m['tier3_false_positive_rate'])} | {m['mean_extra_queries']:.2f} "
            f"| {m['mean_audit_ms']:.2f} | {m['spin_cluster_sources']} |"
        )
    if summary_payload.get("allocation_conditions"):
        lines.extend([
            "",
            "### Suite 2: Budget-Constrained Query Allocation (`eval/allocation_tasks.json`, 3 tasks)",
            "",
            "| Condition | Accuracy | Mean Queries | Mean Audit (ms) | Spin Dedup |",
            "| :--- | ---: | ---: | ---: | :---: |",
        ])
        for cond, m in summary_payload["allocation_conditions"].items():
            lines.append(
                f"| {_display_cond(cond)} | {m['decision_accuracy']:.2%} | {m['mean_extra_queries']:.2f} "
                f"| {m['mean_audit_ms']:.2f} | {m['spin_cluster_sources']} |"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run GEO-Vetter offline sandbox evaluation.")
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
