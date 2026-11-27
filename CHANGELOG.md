# Changelog

All notable changes to `geo-vetter` are documented in this file.

## [0.2.0] - 2026-11-27

### Added
- **Cross-site syndication clustering (`scripts/audit_page.py`)**: Multi-input batch mode (`audit_batch` / `cluster_analyzed_pages`) computes deterministic 64-permutation MinHash signatures (`hashlib.blake2b`) and exact 3-word body-shingle Jaccard similarity after stripping boilerplate (`<nav>`, `<header>`, `<footer>`, `<aside>`, `<code>`, hidden DOM).
- **Cluster-aware `SKILL.md` Step 2**: Added batch invocation instructions and vote-collapsing rules for `cluster_summary.effective_independent_sources` and `syndication_clusters`.
- **Offline retrieval & query-allocation sandbox (`eval/`)**: Pure-stdlib BM25 retrieval engine (`eval/search_sandbox.py`, supporting `site:<domain>` without leaking ground-truth tiers) and two-suite benchmark runner (`eval/run_sandbox_eval.py`) over `28` offline HTML documents (`eval/tasks.json` + `eval/allocation_tasks.json`).
- **Expanded test suite (`tests/test_cluster_and_sandbox.py`)**: Offline regression coverage for cross-site spin deduplication, same-topic independent reviews, same-domain docs, double-unknown-domain local snapshots, HTTP 403 exclusion, strict `Unverified` fallback, exact sentence-level provenance, and safe `Hold` on unresolved hard constraints.

### Changed
- `COI_CROSS_SITE_SYNDICATION` triggers strictly when **both** pages have known, distinct domains; duplicate local snapshots with unknown domains still merge in `effective_independent_sources` without emitting cross-site warnings.
- `audit_batch` records full end-to-end `batch_elapsed_ms` (parsing + shingling + MinHash + clustering) in `cluster_summary`.

## [0.1.0] - 2026-11-27

### Added
- Initial public release of `geo-vetter`: 4-step `B0`/`B1`/`B2` protocol (`SKILL.md`), pure-stdlib forensic HTML auditor (`scripts/audit_page.py`), `INFO_UTM_TRACKING_ONLY` separation, claim-scoped `T1`/`T2`/`T3` guidance (`references/forensic-rules-schema.md`), offline tests (`tests/test_audit_page.py`), and reproducible `n8n` developer tool selection case study (`examples/workflow_tool_selection/`).
