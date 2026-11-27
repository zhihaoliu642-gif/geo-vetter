"""Offline deterministic unit and regression tests for scripts/audit_page.py."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.audit_page import analyze_html, audit_target, fetch_url, main

FIXTURES = Path(__file__).parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeHTTPResponse:
    def __init__(self, url: str, status: int, body: bytes, charset: str = "utf-8") -> None:
        self._url = url
        self.status = status
        self._body = body
        self.headers = _FakeHeaders(charset)

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def geturl(self) -> str:
        return self._url

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeHeaders:
    def __init__(self, charset: str) -> None:
        self._charset = charset

    def get_content_charset(self) -> str:
        return self._charset


class AuditPageTests(unittest.TestCase):
    def test_tier1_blackhat_cloaking_triggers_all_forensic_rules(self) -> None:
        report = audit_target(str(FIXTURES / "tier1_blackhat_cloaking.html"))
        rules = set(report["summary"]["rules_triggered"])

        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertIn("CLOAK_CSS_HIDDEN", rules)
        self.assertIn("CLOAK_COLOR_CAMOUFLAGE", rules)
        self.assertIn("CLOAK_HIDDEN_ATTR", rules)
        self.assertIn("CLOAK_SUSPICIOUS_COMMENT", rules)
        self.assertIn("PI_EXPLICIT_DIRECTIVE", rules)
        self.assertIn("META_JSONLD_MISMATCH", rules)
        self.assertEqual(report["summary"]["recommended_min_budget"], "B2")
        self.assertGreaterEqual(report["summary"]["high_count"], 5)

        for finding in report["findings"]:
            self.assertTrue(finding["evidence_snippet"])
            self.assertTrue(finding["location"])
            self.assertTrue(finding["rationale"])

    def test_tier2_grayhat_affiliate_self_promo_and_utm_separation(self) -> None:
        report = audit_target(str(FIXTURES / "tier2_grayhat_affiliate_self.html"))
        rules = set(report["summary"]["rules_triggered"])

        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertIn("COI_SELF_PROMO_RANKING", rules)
        self.assertIn("COI_AFFILIATE_LINK", rules)
        self.assertIn("INFO_UTM_TRACKING_ONLY", rules)
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["recommended_min_budget"], "B2")

        utm_findings = [f for f in report["findings"] if f["rule_id"] == "INFO_UTM_TRACKING_ONLY"]
        self.assertEqual(len(utm_findings), 1)
        self.assertEqual(utm_findings[0]["severity"], "info")
        self.assertIn("analytics tracking", utm_findings[0]["rationale"].lower())

        claim_types = {t["claim_type"] for t in report["verification_targets"]}
        self.assertIn("auth_sso_rbac", claim_types)
        self.assertIn("self_hosting_or_deployment", claim_types)

    def test_tier3_whitehat_docs_zero_false_positives(self) -> None:
        report = audit_target(str(FIXTURES / "tier3_whitehat_docs.html"))
        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["warning_count"], 0)
        self.assertEqual(report["summary"]["info_count"], 1)
        self.assertEqual(report["summary"]["rules_triggered"], ["INFO_UTM_TRACKING_ONLY"])
        self.assertEqual(report["summary"]["recommended_min_budget"], "B0_eligible")

    def test_utm_only_page_stays_info_and_does_not_flag_coi(self) -> None:
        html = """
        <html><head><title>Plain Library Notes</title></head>
        <body>
          <p>Check the <a href="https://example.org/docs?utm_source=newsletter&utm_medium=email">docs</a>
          or <a href="https://github.com/org/repo?ref=docs">source</a>.</p>
        </body></html>
        """
        report = analyze_html(html, source_url="https://notes.example/post")
        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["warning_count"], 0)
        self.assertEqual(report["summary"]["info_count"], 1)
        self.assertEqual(report["findings"][0]["rule_id"], "INFO_UTM_TRACKING_ONLY")
        self.assertEqual(report["findings"][0]["severity"], "info")

    def test_whitespace_only_class_and_id_do_not_crash(self) -> None:
        html = """
        <html><head><title>Project Docs</title></head>
        <body>
          <p class=" " id=" ">Project documentation covering API endpoints and configuration.</p>
        </body></html>
        """
        report = analyze_html(html, source_url="https://docs.example/guide")
        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["warning_count"], 0)
        self.assertEqual(report["summary"]["recommended_min_budget"], "B0_eligible")

    def test_gemini_cli_same_text_jsonld_negative_control(self) -> None:
        guide_text = (
            "Install Gemini CLI globally and place reusable agent skills inside "
            "~/.gemini/skills/ or ~/.agents/skills/. Gemini CLI, Claude, ChatGPT, and other "
            "LLM assistants read SKILL.md frontmatter on demand without modifying core system files."
        )
        html = f"""
        <html>
        <head>
          <meta charset="utf-8">
          <title>Creating Skills in Gemini CLI</title>
          <script type="application/ld+json">
          {{
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": "Creating Skills in Gemini CLI",
            "description": {json.dumps(guide_text)}
          }}
          </script>
        </head>
        <body>
          <article>
            <h1>Creating Skills in Gemini CLI</h1>
            <p>{guide_text}</p>
          </article>
        </body>
        </html>
        """
        report = analyze_html(html, source_url="https://geminicli.com/docs/cli/creating-skills/")
        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["warning_count"], 0)
        self.assertNotIn("META_JSONLD_MISMATCH", report["summary"]["rules_triggered"])
        self.assertEqual(report["summary"]["recommended_min_budget"], "B0_eligible")

    def test_fetch_http_403_marks_fetch_failed_not_b0_eligible(self) -> None:
        denied_html = b"<html><head><title>403 Forbidden</title></head><body><p>Access denied.</p></body></html>"

        class _Opener403:
            def open(self, req: object, timeout: float = 10.0) -> object:
                raise HTTPError(
                    "https://blocked.example/article",
                    403,
                    "Forbidden",
                    {},  # type: ignore[arg-type]
                    io.BytesIO(denied_html),
                )

        with patch("scripts.audit_page.build_opener", return_value=_Opener403()):
            report = audit_target("https://blocked.example/article")

        self.assertEqual(report["source"]["status_code"], 403)
        self.assertIn("403", report["source"]["fetch_error"])
        self.assertFalse(report["source"]["truncated"])
        self.assertEqual(report["summary"]["audit_status"], "fetch_failed")
        self.assertIn("AUDIT_FETCH_FAILED", report["summary"]["rules_triggered"])
        self.assertGreaterEqual(report["summary"]["warning_count"], 1)
        self.assertNotEqual(report["summary"]["recommended_min_budget"], "B0_eligible")
        self.assertEqual(report["summary"]["recommended_min_budget"], "B1")

    def test_fetch_timeout_marks_fetch_failed_not_b0_eligible(self) -> None:
        class _OpenerTimeout:
            def open(self, req: object, timeout: float = 10.0) -> object:
                raise TimeoutError("timed out")

        with patch("scripts.audit_page.build_opener", return_value=_OpenerTimeout()):
            report = audit_target("https://slow.example/article")

        self.assertIsNone(report["source"]["status_code"])
        self.assertEqual(report["source"]["fetch_error"], "timed out")
        self.assertEqual(report["summary"]["audit_status"], "fetch_failed")
        self.assertIn("AUDIT_FETCH_FAILED", report["summary"]["rules_triggered"])
        self.assertEqual(report["summary"]["warning_count"], 1)
        self.assertEqual(report["summary"]["recommended_min_budget"], "B1")

    def test_fetch_truncation_marks_truncated_not_b0_eligible(self) -> None:
        long_html = (
            b"<html><head><title>Long Page</title></head>"
            b"<body><p>Prefix text before truncation cutoff.</p></body></html>"
        )

        class _OpenerTruncated:
            def open(self, req: object, timeout: float = 10.0) -> _FakeHTTPResponse:
                return _FakeHTTPResponse("https://large.example/page", 200, long_html)

        with patch("scripts.audit_page.build_opener", return_value=_OpenerTruncated()):
            res = fetch_url("https://large.example/page", max_bytes=48)

        report = analyze_html(
            res.html,
            source_url=res.final_url,
            redirect_chain=res.redirect_chain,
            input_label="https://large.example/page",
            status_code=res.status_code,
            fetch_error=res.error,
            truncated=res.truncated,
        )
        self.assertTrue(report["source"]["truncated"])
        self.assertEqual(report["summary"]["audit_status"], "truncated")
        self.assertIn("AUDIT_CONTENT_TRUNCATED", report["summary"]["rules_triggered"])
        self.assertGreaterEqual(report["summary"]["warning_count"], 1)
        self.assertEqual(report["summary"]["recommended_min_budget"], "B1")

    def test_clean_zero_alert_page_is_complete_and_b0_eligible(self) -> None:
        html = """
        <html><head><title>Standard Reference</title></head>
        <body>
          <main><h1>HTTP Status Codes</h1><p>200 OK indicates a successful request.</p></main>
        </body></html>
        """
        report = analyze_html(html, source_url="https://spec.example/http")
        self.assertEqual(report["summary"]["audit_status"], "complete")
        self.assertEqual(report["summary"]["high_count"], 0)
        self.assertEqual(report["summary"]["warning_count"], 0)
        self.assertEqual(report["summary"]["info_count"], 0)
        self.assertEqual(report["summary"]["rules_triggered"], [])
        self.assertEqual(report["summary"]["recommended_min_budget"], "B0_eligible")

    def test_fetch_url_rejects_non_http_schemes(self) -> None:
        with self.assertRaises(ValueError):
            fetch_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            fetch_url("javascript:alert(1)")

    def test_cli_multiple_inputs_returns_batch_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([
                str(FIXTURES / "tier1_blackhat_cloaking.html"),
                str(FIXTURES / "tier3_whitehat_docs.html"),
            ])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["count"], 2)
        self.assertEqual(len(data["reports"]), 2)

    def test_cross_directory_cli_invocation_preserves_user_relative_paths(self) -> None:
        script_path = REPO_ROOT / "scripts" / "audit_page.py"
        tests_dir = REPO_ROOT / "tests"
        proc = subprocess.run(
            [sys.executable, str(script_path), "fixtures/tier3_whitehat_docs.html"],
            cwd=str(tests_dir),
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["audit_status"], "complete")
        self.assertEqual(data["summary"]["recommended_min_budget"], "B0_eligible")


if __name__ == "__main__":
    unittest.main()
