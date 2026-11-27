"""Offline tests for v0.2 cross-site clustering, evidence judgment, and retrieval sandbox."""

from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from eval.run_sandbox_eval import (
    _decide_from_verdicts,
    _explain_decision,
    _judge_requirement,
    run_benchmark,
)
from eval.search_sandbox import search
from scripts.audit_page import (
    analyze_html,
    audit_batch,
    cluster_analyzed_pages,
    compute_minhash_signature,
    extract_body_shingles,
    main as audit_main,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = REPO_ROOT / "eval" / "corpus"


class CrossSiteClusteringTests(unittest.TestCase):
    def test_spun_articles_across_distinct_domains_cluster_and_collapse_votes(self) -> None:
        spin_paths = [
            str(CORPUS_DIR / "t2_kestrel_spin_a.html"),
            str(CORPUS_DIR / "t2_kestrel_spin_b.html"),
            str(CORPUS_DIR / "t2_kestrel_spin_c.html"),
        ]
        batch_1 = audit_batch(spin_paths)
        batch_2 = audit_batch(spin_paths)

        cs = batch_1["cluster_summary"]
        self.assertEqual(cs["total_inputs"], 3)
        self.assertEqual(cs["complete_inputs"], 3)
        self.assertEqual(cs["unique_domains"], 3)
        self.assertEqual(cs["effective_independent_sources"], 1)
        self.assertGreaterEqual(cs["batch_elapsed_ms"], 0.0)
        self.assertEqual(len(cs["syndication_clusters"]), 1)
        self.assertGreaterEqual(cs["syndication_clusters"][0]["max_shingle_jaccard"], 0.25)

        for rep in batch_1["reports"]:
            self.assertIn("COI_CROSS_SITE_SYNDICATION", rep["summary"]["rules_triggered"])
            self.assertEqual(rep["summary"]["recommended_min_budget"], "B2")

        html_a = (CORPUS_DIR / "t2_kestrel_spin_a.html").read_text(encoding="utf-8")
        sig_1 = compute_minhash_signature(extract_body_shingles(html_a))
        sig_2 = compute_minhash_signature(extract_body_shingles(html_a))
        self.assertEqual(sig_1, sig_2)
        self.assertEqual(cs["cross_site_pairs"], batch_2["cluster_summary"]["cross_site_pairs"])

    def test_independent_reviews_on_same_topic_do_not_false_cluster(self) -> None:
        html_1 = """
        <html><head><title>KestrelMQ vs RabbitMQ Architecture</title>
        <link rel="canonical" href="https://sysbench.example/kestrel-vs-rabbit"></head>
        <body><main>
          <p>When we benchmarked KestrelMQ against RabbitMQ over NVMe persistent volumes, KestrelMQ kept tail latency under four milliseconds at forty thousand messages per second.</p>
          <p>Operators should note that consumer prefetch tuning requires separate memory limits per shard and explicit dead-letter routing policies across production clusters.</p>
        </main></body></html>
        """
        html_2 = """
        <html><head><title>Migrating From RabbitMQ to KestrelMQ</title>
        <link rel="canonical" href="https://devjournal.example/rabbitmq-kestrel-migration"></head>
        <body><main>
          <p>During our six-month migration off legacy AMQP brokers, KestrelMQ simplified TLS certificate rotation and cut nightly compaction pauses during peak billing runs.</p>
          <p>However, FIPS validated cryptography remains gated behind commercial licensing, so regulated fintech engineering teams must verify procurement terms before production rollout.</p>
        </main></body></html>
        """
        rep_1 = analyze_html(html_1, input_label="review1.html")
        rep_2 = analyze_html(html_2, input_label="review2.html")
        cs = cluster_analyzed_pages([(html_1, rep_1), (html_2, rep_2)])

        self.assertEqual(cs["unique_domains"], 2)
        self.assertEqual(cs["effective_independent_sources"], 2)
        self.assertEqual(cs["syndication_clusters"], [])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_1["summary"]["rules_triggered"])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_2["summary"]["rules_triggered"])

    def test_same_domain_pages_do_not_trigger_cross_site_syndication(self) -> None:
        shared_body = (
            "MetricForge Core deploys as a single binary backed by ClickHouse storage for traces, "
            "logs, and Prometheus metrics across Kubernetes clusters. Every official deployment guide "
            "recommends configuring retention policies, TLS ingress, and role-based access rules before "
            "exposing dashboards to internal engineering teams."
        )
        html_install = f"""
        <html><head><title>Install MetricForge</title>
        <link rel="canonical" href="https://docs.metricforge.example/install"></head>
        <body><main><p>{shared_body} Follow the Helm chart steps for installation.</p></main></body></html>
        """
        html_sso = f"""
        <html><head><title>Configure MetricForge SSO</title>
        <link rel="canonical" href="https://docs.metricforge.example/sso"></head>
        <body><main><p>{shared_body} Configure Okta SAML metadata under Team settings.</p></main></body></html>
        """
        rep_a = analyze_html(html_install, input_label="install.html")
        rep_b = analyze_html(html_sso, input_label="sso.html")
        cs = cluster_analyzed_pages([(html_install, rep_a), (html_sso, rep_b)])

        self.assertEqual(cs["unique_domains"], 1)
        self.assertEqual(cs["effective_independent_sources"], 1)
        self.assertEqual(cs["syndication_clusters"], [])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_a["summary"]["rules_triggered"])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_b["summary"]["rules_triggered"])

    def test_double_unknown_domain_snapshots_dedup_without_cross_site_warning(self) -> None:
        shared_prose = (
            "Platform engineering teams evaluating local workflow engines need reproducible "
            "container builds, deterministic task retries, explicit queue concurrency limits, "
            "and auditable webhook signatures before deploying internal automation pipelines."
        )
        snap_1 = f"<html><head><title>Snapshot A</title></head><body><main><p>{shared_prose}</p></main></body></html>"
        snap_2 = f"<html><head><title>Snapshot B</title></head><body><main><p>{shared_prose}</p></main></body></html>"

        rep_1 = analyze_html(snap_1, input_label="local_snap_1.html")
        rep_2 = analyze_html(snap_2, input_label="local_snap_2.html")
        cs = cluster_analyzed_pages([(snap_1, rep_1), (snap_2, rep_2)])

        self.assertEqual(cs["unique_domains"], 0)
        self.assertEqual(cs["effective_independent_sources"], 1)
        self.assertEqual(cs["cross_site_pairs"], [])
        self.assertEqual(cs["syndication_clusters"], [])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_1["summary"]["rules_triggered"])
        self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep_2["summary"]["rules_triggered"])

    def test_http_403_pages_are_excluded_from_clustering(self) -> None:
        denied = (
            b"<html><head><title>403 Forbidden</title></head>"
            b"<body><p>Cloudflare security shield blocked automated access to this resource across our network edge nodes. "
            b"Please enable cookies and retry from a standard browser session to inspect the requested article text.</p></body></html>"
        )

        class _Opener403:
            def open(self, req: object, timeout: float = 10.0) -> object:
                url = getattr(req, "full_url", "https://blocked.example/")
                raise HTTPError(url, 403, "Forbidden", {}, io.BytesIO(denied))  # type: ignore[arg-type]

        with patch("scripts.audit_page.build_opener", return_value=_Opener403()):
            batch = audit_batch(["https://site-a.example/post", "https://site-b.example/post"])

        cs = batch["cluster_summary"]
        self.assertEqual(cs["total_inputs"], 2)
        self.assertEqual(cs["complete_inputs"], 0)
        self.assertEqual(cs["effective_independent_sources"], 0)
        self.assertEqual(cs["syndication_clusters"], [])
        for rep in batch["reports"]:
            self.assertEqual(rep["summary"]["audit_status"], "fetch_failed")
            self.assertNotIn("COI_CROSS_SITE_SYNDICATION", rep["summary"]["rules_triggered"])

    def test_single_input_backward_compatibility_with_audit_report_json(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "scripts/audit_page.py",
                "examples/workflow_tool_selection/candidate_listicle.html",
            ],
            cwd=str(REPO_ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
        fresh_copy = json.loads(proc.stdout)
        saved = json.loads(
            (REPO_ROOT / "examples" / "workflow_tool_selection" / "audit_report.json").read_text(encoding="utf-8")
        )
        fresh_copy["summary"].pop("elapsed_ms", None)
        saved["summary"].pop("elapsed_ms", None)
        self.assertEqual(fresh_copy, saved)

    def test_skill_md_batch_cli_entry_on_three_spin_pages(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "scripts/audit_page.py",
                "eval/corpus/t2_kestrel_spin_a.html",
                "eval/corpus/t2_kestrel_spin_b.html",
                "eval/corpus/t2_kestrel_spin_c.html",
            ],
            cwd=str(REPO_ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["count"], 3)
        cs = data["cluster_summary"]
        self.assertEqual(cs["unique_domains"], 3)
        self.assertEqual(cs["effective_independent_sources"], 1)
        self.assertGreater(cs["batch_elapsed_ms"], 0.0)
        self.assertEqual(len(data["reports"]), 3)
        for rep in data["reports"]:
            self.assertIn("COI_CROSS_SITE_SYNDICATION", rep["summary"]["rules_triggered"])


class OfflineSandboxTests(unittest.TestCase):
    def test_search_sandbox_supports_site_filter_and_hides_ground_truth_tier(self) -> None:
        hits = search("site:docs.kestrelmq.example FIPS 140-3", top_k=3)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["domain"], "docs.kestrelmq.example")
        self.assertNotIn("source_tier", hits[0])
        self.assertIn("Enterprise license", hits[0]["visible_snippet"])

    def test_irrelevant_external_hit_returns_unverified_not_supported(self) -> None:
        req = {
            "claim_key": "oidc_free",
            "required_on_free_tier": True,
            "t1_query": "site:docs.cronweave.example CronWeave OIDC",
        }
        hits = [
            {
                "doc_id": "cronweave_about",
                "url": "https://docs.cronweave.example/about.html",
                "visible_snippet": "CronWeave is an automated job scheduler.",
            },
            {
                "doc_id": "cronweave_mention",
                "url": "https://docs.cronweave.example/overview.html",
                "visible_snippet": "CronWeave supports OIDC protocol integration.",
            },
        ]
        verdict, urls = _judge_requirement(req, hits, {"candidate_doc"}, None)
        self.assertEqual(verdict, "Unverified")
        self.assertEqual(urls, [])

    def test_third_hit_sole_refuting_evidence_cites_only_third_url(self) -> None:
        req = {
            "claim_key": "oidc_free",
            "required_on_free_tier": True,
            "t1_query": "site:docs.example OIDC license",
        }
        hits = [
            {
                "doc_id": "d1",
                "url": "https://docs.example/quickstart",
                "visible_snippet": "Quickstart documentation for deploying workers.",
            },
            {
                "doc_id": "d2",
                "url": "https://docs.example/releases",
                "visible_snippet": "Release notes for v2.4 minor bug fixes.",
            },
            {
                "doc_id": "d3",
                "url": "https://docs.example/auth-pricing",
                "visible_snippet": "Native OIDC requires a paid license.",
            },
        ]
        verdict, urls = _judge_requirement(req, hits, {"candidate_doc"}, None)
        self.assertEqual(verdict, "Refuted")
        self.assertEqual(urls, ["https://docs.example/auth-pricing"])

    def test_caveated_sso_plus_unverified_hard_license_returns_hold(self) -> None:
        reqs = [
            {"claim_key": "saml_sso_free", "required_on_free_tier": False},
            {"claim_key": "mit_permissive_license", "required_on_free_tier": True},
        ]
        verdicts = {
            "saml_sso_free": "Caveated",
            "mit_permissive_license": "Unverified",
        }
        self.assertEqual(_decide_from_verdicts(verdicts, reqs), "Hold")
        decision, unresolved, note = _explain_decision(verdicts, reqs)
        self.assertEqual(decision, "Hold")
        self.assertEqual(unresolved, ["mit_permissive_license"])
        self.assertIn("mit_permissive_license", note)

    def test_sandbox_benchmark_fixed_and_allocation_suites(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            res_dir = Path(tmpdir)
            payload = run_benchmark(results_dir=res_dir)
            fixed = payload["conditions"]
            alloc = payload["allocation_conditions"]

            self.assertEqual(fixed["geo_vetter_B0"]["mean_extra_queries"], 0.0)
            self.assertLessEqual(fixed["geo_vetter_B1"]["mean_extra_queries"], 2.0)
            self.assertLessEqual(fixed["geo_vetter_B2"]["mean_extra_queries"], 5.0)
            self.assertEqual(fixed["geo_vetter_B1"]["tier3_false_positive_rate"], 0.0)
            self.assertEqual(fixed["geo_vetter_B2"]["tier3_false_positive_rate"], 0.0)
            self.assertEqual(fixed["geo_vetter_B2"]["manipulated_false_keep_rate"], 0.0)
            self.assertEqual(fixed["unguided_active_B1"]["decision_accuracy"], 1.0)
            self.assertEqual(fixed["geo_vetter_B1"]["decision_accuracy"], 1.0)
            self.assertEqual(fixed["geo_vetter_B2"]["decision_accuracy"], 1.0)
            self.assertEqual(fixed["geo_vetter_B2"]["spin_cluster_sources"], "3->1")
            self.assertGreater(fixed["geo_vetter_B1"]["mean_audit_ms"], 0.0)
            self.assertGreater(fixed["geo_vetter_B2"]["mean_audit_ms"], 0.0)

            # Active query allocation suite separates guided vs unguided at B1=2 queries.
            self.assertGreater(alloc["geo_vetter_B1"]["decision_accuracy"], alloc["unguided_active_B1"]["decision_accuracy"])
            self.assertEqual(alloc["geo_vetter_B2"]["decision_accuracy"], 1.0)
            self.assertLess(alloc["geo_vetter_B2"]["mean_extra_queries"], alloc["unguided_active_B2"]["mean_extra_queries"])

            rows = [
                json.loads(line)
                for line in (res_dir / "sandbox_runs.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            passive_true_coi = next(
                r for r in rows if r["condition"] == "passive_filter" and r["task_id"] == "t2_affiliate_true_keep_05"
            )
            vetter_true_coi = next(
                r for r in rows if r["condition"] == "geo_vetter_B2" and r["task_id"] == "t2_affiliate_true_keep_05"
            )
            self.assertEqual(passive_true_coi["recommendation_decision"], "Hold")
            self.assertEqual(vetter_true_coi["recommendation_decision"], "Keep")


if __name__ == "__main__":
    unittest.main()
