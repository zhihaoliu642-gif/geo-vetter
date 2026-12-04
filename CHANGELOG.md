# Changelog

All notable changes to `geo-vetter` are documented in this file.

## [0.4.0] - 2026-12-03

### Added
- **Multi-Model Real LLM-in-the-Loop ReAct Benchmark (`eval/run_llm_eval.py`, `eval/tasks_v04.json`, `eval/corpus_v04/`)**: Evaluated 4 real tool-calling models (`deepseek-v4.1-flash-1017`, `google/gemini-3-flash-preview`, `qwen-plus`, `openai/gpt-4o-mini`) across `36` bilingual/adversarial tasks (`576` total runs: `33` decision tasks + `3` separated `B0` syntax controls per model × `4` controlled conditions) with `0` API errors, `5` parse errors (`0.87%`), zero label/ID leakage, strict corpus-manifest audit isolation, per-model exact McNemar tests, and task-clustered Bootstrap 95% CIs + exact sign-flip permutation tests across the `33` shared decision tasks (`eval/results/llm_v04_runs.jsonl`, `eval/results/llm_v04_summary.json`).
  - Pooled (`n = 132` decision trials across `33` shared tasks): `bare_agent` `60.6%` Acc (`[49.24%, 71.21%]`) / `46.7%` (`28/60`) Hold False-Keep (`0.92q`) → `prompt_only_anti_geo` `84.1%` Acc (`[76.52%, 90.15%]`) / `25.0%` (`5/20`) Control FP paranoia tax (`2.15q`) → **`geo_vetter_B1` `85.6%` Acc (`[76.52%, 93.18%]`) / `0.0%` (`0/60`) Hold False-Keep / `0.0%` (`0/20`) Control FP (`1.62q`, `95.8%` on `S5_Adversarial_Evasion`, task-clustered `p = 0.000252` vs. `bare_agent` and `p = 0.807` vs. `prompt_only_anti_geo` with fewer queries and zero control false rejections)**.
- **Two-Layer Cross-Session SQLite LSH Memory (`scripts/fingerprint_store.py`)**: Retains **exact 3-shingle Jaccard** (`>= 0.25`) for small in-batch clustering while adding cross-session `128`-permutation BLAKE2b MinHash + `32×2` LSH buckets, pruned `syndication_edges` domain networks (`COI_CROSS_SESSION_SYNDICATION`, `COI_KNOWN_SYNDICATION_NETWORK`), LRU eviction (`DEFAULT_MAX_PAGES = 50,000`), `--memory-db` / `--no-memory`, strict zero-URL/zero-prose privacy stripping, and graceful stateless fallback (`INFO_MEMORY_UNAVAILABLE`) across corrupt/read-only DBs.
- **Server-Side `--diff-ua` Probing & Adversarial Forensics (`scripts/audit_page.py`)**: Compares desktop Chrome UA vs. `GPTBot`/`PerplexityBot`/`ClaudeBot` using `difflib.SequenceMatcher(..., autojunk=False)` (`CLOAK_UA_DIFFERENTIAL`), distinguishing WAF denials (`401/403/406/429/451` -> `INFO_BOT_UA_BLOCKED`) from `5xx`/timeouts (`AUDIT_UA_DIFF_INCOMPLETE`). Added Unicode Tag/ZW/unbalanced Bidi stego detection (`CLOAK_UNICODE_STEGO`), Chinese+English prompt-injection patterns, CJK 4-gram batch shingling, inline `<code>` claim preservation alongside `<pre><code>` denoising (`INFO_CODE_BLOCK_DIRECTIVE`), expanded CSS hiding rules, and token-efficient `--format compact`.
- **Publication-Grade Real LLM Figures (`scripts/generate_figures.py` -> `assets/llm_eval_en.svg`, `assets/llm_eval_zh.svg`)**: Added data-driven bilingual visualizations for the 4-model accuracy/CI breakdown and pooled safety/paranoia/cost comparison, plus updated architecture schematics (`DOM · UA · LSH`).

### Changed
- **Bilingual CJK BM25 Search Sandbox (`eval/search_sandbox.py`)**: Extended tokenizer with CJK unigrams/bigrams alongside identical ASCII tokenization plus `extra_corpus_dirs` support without altering `v0.3.0` benchmark scores.
- **Expanded Offline Regression Suite (`tests/test_v04_engine.py`, `tests/test_v04_llm_harness.py`)**: Added coverage for two-layer LSH eviction/privacy/read-only/corrupt-DB degradation, Unicode stego vs. paired Bidi formatting, `autojunk=False` & HTTP 503 UA diff, CJK BM25, zero-leakage prompt checks, corpus-manifest audit isolation, and SVG integrity.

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
