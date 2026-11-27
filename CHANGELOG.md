# Changelog

All notable changes to `geo-vetter` are documented in this file.

## [0.3.0] - 2026-11-27

### Added
- **24-Task Balanced Offline Benchmark (`eval/tasks.json`, `eval/corpus/`)**: Expanded the offline evaluation suite to 4 balanced strata × 6 tasks (`S1_BlackHat_Single`, `S2_GrayHat_Nuance`, `S3_TightBudget_Allocation`, `S4_WhiteHat_Control`) over 74 offline HTML documents, including tied-risk claim-prioritization tasks, 3-claim `Revise` tasks producing a clean `B0 < B1 < B2` trade-off curve, and a 4-way S3 input-order sensitivity check.
- **Data-Driven Bilingual SVG Generator (`scripts/generate_figures.py` -> `assets/`)**: `matplotlib`-based publication vector renderer (PEP 723 standalone runner; zero runtime dependencies added to `geo-vetter`) reading `eval/results/sandbox_summary.json` to emit validated English and Simplified Chinese system schematics (`architecture_*.svg`) and Budget–Accuracy Trade-off & ablation (`benchmark_pareto_*.svg`) diagrams.
- **Bilingual Documentation (`README.md` & `README_zh.md`)**: Split pure English (`README.md`) and full Simplified Chinese (`README_zh.md`) project landing pages with embedded visual figures, calibrated benchmark denominators/scope notes, and cross-navigation links.

### Changed
- **Strict Single-Variable Ablation & Polarity Fixes (`eval/run_sandbox_eval.py`)**: Unified query caching, cross-claim hit reuse, and hard-refutation early-stop across both `unguided_active_B*` and `geo_vetter_B*`, toggling strictly `audit_batch` candidate/claim ordering (`70.83% -> 91.67%` overall at `B1`; `16.7% -> 100.0%` on `S3` original order and `6/6` across all 4 input permutations; `3.17 -> 2.00` mean queries on `S3` at `B2`), reused batch clustering in-memory under full guided timing, and fixed `_judge_requirement` negation/polarity detection (`"is not free"` / `"unavailable on the free plan"` -> `Refuted`).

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
