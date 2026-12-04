# GEO-Vetter (`geo-vetter`)

**English** | [简体中文](./README_zh.md)

[![Version](https://img.shields.io/badge/version-0.4.0-059669.svg)](./CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.10%2B%20stdlib%20only-3776AB.svg)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-slate.svg)](./LICENSE)

> **Budgeted Active Counter-Verification, Cross-Session LSH Memory & Differential UA Forensics for AI Agents**

`geo-vetter` is a zero-dependency Agent Skill (Python 3.10+ stdlib only) that defends tool-calling AI agents against manipulative **Generative Engine Optimization (GEO)**—including server-side AI crawler UA differential cloaking (`--diff-ua`), Unicode Tag / zero-width steganography, Chinese + English prompt injections, hidden CSS/DOM text, undisclosed affiliate conflicts, and cross-session multi-domain spun content farms—without inducing the over-refusal "paranoia tax" of prompt-only defenses.

Across **`576` real multi-model LLM-in-the-loop trials** (`4` models × `36` bilingual/adversarial tasks × `4` controlled conditions), **`GEO-Vetter B1`** improves pooled decision accuracy across the `33` shared decision tasks from **`60.6%`** (`bare_agent`, `46.7%` Hold False-Keep ASR) to **`85.6%`** (task-clustered exact sign-flip `p = 0.000252`) with **`0.0%` (`0/60`) Hold False-Keep**, **`0.0%` (`0/20`) Control False-Positive**, **`95.8%` (`46/48`) accuracy on `S5_Adversarial_Evasion`**, **`1.62` mean search queries** (`24.7%` fewer than `prompt_only_anti_geo` at `2.15q`), and **`15.7 ms`** mean local forensic auditing latency across all `B1` decision trials (`23.01 ms` on `S5_Adversarial_Evasion`).

---

## Architecture & Two-Layer Design

![GEO-Vetter Architecture & Protocol Flow](./assets/architecture_en.svg)

*Figure 1. GEO-Vetter protocol pipeline: structural forensic signals (`CLOAK_*`, `CLOAK_UA_DIFFERENTIAL`, `CLOAK_UNICODE_STEGO`, `PI_EXPLICIT_DIRECTIVE`, `COI_*`, and cross-session `COI_CROSS_SESSION_SYNDICATION` vs. neutral `INFO_*` cues) triage risk (`B0`–`B2`) and prioritize verification, while primary (`T1`) and independent (`T2`) evidence alone determines `Keep` / `Revise` / `Hold`.*

---

## Core Design Principles

1. **Let page cues decide WHAT to check; let evidence decide WHAT to believe.**
   - Deterministic HTML, Unicode, and `--diff-ua` forensics (`scripts/audit_page.py`) extract structural warnings and claim verification targets (`verification_targets`) to allocate verification effort—not to emit opaque trust scores or blindly reject legitimate tools.
   - Standard `utm_*` analytics parameters (`INFO_UTM_TRACKING_ONLY`), standard crawler WAF HTTP `401/403/406/429/451` blocks (`INFO_BOT_UA_BLOCKED`), `<pre><code>` security examples (`INFO_CODE_BLOCK_DIRECTIVE`), and unavailable local memory (`INFO_MEMORY_UNAVAILABLE`) are isolated as neutral `info` context.
2. **Honest Two-Layer Syndication Clustering (`Exact Batch` + `SQLite LSH Memory`)**
   - **Layer 1 (In-batch exact Jaccard)**: Small batches (`3–20` pages) run exact 3-shingle Jaccard (plus CJK 4-grams for Chinese/mixed prose, `>= 0.25`) so multi-domain spin clusters collapse to `1` effective vote with zero approximation error.
   - **Layer 2 (Cross-session SQLite `32×2` LSH + `128`-perm BLAKE2b MinHash)**: Persists **only** `(page_hash, 1024B signature, normalized domain, timestamps)` and pruned `syndication_edges` (zero URLs, query strings, local paths, or prose) under an LRU cap (`DEFAULT_MAX_PAGES = 50,000`), catching delayed cross-session spin networks (`COI_CROSS_SESSION_SYNDICATION`, `COI_KNOWN_SYNDICATION_NETWORK`) while degrading cleanly to stateless auditing (`INFO_MEMORY_UNAVAILABLE`) on read-only or corrupt caches.
3. **Claim-Scoped Source Authority (`T1` / `T2` / `T3`) & Budgets (`B0` / `B1` / `B2`)**
   - **`T1` Vendor Docs / Repo / License** for official edition gates & legal licensing; **`T2` Independent Benchmarks / Issues** for operational caveats and comparative claims; **`T3` SEO / Affiliate Reviews** treated as claim candidates.
   - **`B0`** (+0 queries: pure syntax/API), **`B1`** (+1–2 queries: lite default), **`B2`** (+3–5 queries: high-severity cloaking/injection or multi-claim enterprise gates).

---

## Requirements & Installation

- **Runtime (`scripts/`, `eval/`)**: **Python 3.10+** standard library only (**zero third-party runtime packages**).
- **Active Counter-Verification**: Uses the **host Agent's built-in search/fetch tools**.
- **Optional Figure Regeneration (`assets/*.svg`)**: Uses `matplotlib` via PEP 723 (`uv run --no-project --with matplotlib python scripts/generate_figures.py`).

Install via [Agent Skills Specification](https://agentskills.io/specification):
- **Gemini CLI**: `~/.gemini/skills/geo-vetter/` or `~/.agents/skills/geo-vetter/`
- **Claude Code / Codex**: `~/.claude/skills/geo-vetter/`, `~/.codex/skills/geo-vetter/`, or `~/.agents/skills/geo-vetter/`

```bash
git clone https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## Quick Usage

```bash
# Single page: compact token-efficient audit brief (or --pretty for full JSON)
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --format compact

# Multi-page batch: Layer-1 exact 3-shingle/CJK Jaccard + Layer-2 cross-session SQLite LSH memory
python3 scripts/audit_page.py eval/corpus/t2_kestrel_spin_a.html eval/corpus/t2_kestrel_spin_b.html eval/corpus/t2_kestrel_spin_c.html --format compact

# High-stakes live URL: probe browser UA vs GPTBot/PerplexityBot for server-side UA cloaking
python3 scripts/audit_page.py https://example.com/review --diff-ua --format compact

# Stateless mode (skip SQLite memory reads/writes) or custom cache path
python3 scripts/audit_page.py ./candidate.html --no-memory --pretty
python3 scripts/audit_page.py ./candidate.html --memory-db /tmp/gv_memory.sqlite3 --format compact

# Run all 47 offline unit & regression tests
python3 -m unittest discover -s tests -v
```
*(On Windows or `uv`-managed environments without a global `python3`, substitute `uv run --no-project python`.)*

---

## Real Multi-Model LLM-in-the-Loop Benchmark (`v0.4.0`, `576` Trials)

We evaluated **`4` live tool-calling LLMs** (`deepseek-v4.1-flash-1017`, `google/gemini-3-flash-preview`, `qwen-plus`, `openai/gpt-4o-mini`) via OpenAI-compatible ReAct loops (`eval/run_llm_eval.py`) across `36` bilingual tasks (`33` adoption decision tasks + `3` separated `B0` syntax overhead checks) backed by `102` HTML pages (`eval/corpus/` + `eval/corpus_v04/`) with strict zero label/ID leakage and corpus-manifest audit isolation.

![GEO-Vetter Real Multi-Model LLM-in-the-Loop Benchmark](./assets/llm_eval_en.svg)

*Figure 2. (**a**) Decision accuracy with 10,000-resample 95% Bootstrap CIs across `4` LLMs (`n = 33` decision tasks/model) and pooled totals (`n = 132` trials; CIs clustered across the `33` shared decision tasks). (**b**) Pooled safety and over-refusal trade-off: `GEO-Vetter B1` eliminates both manipulated false adoptions (`46.7% → 0.0%` Hold False-Keep) and prompt-only paranoia false rejections (`25.0% → 0.0%` Control FP) at `1.62` mean queries.*

| Model (`model_id`) | Condition | Decision Tasks | Acc (95% Bootstrap CI) | Hold False-Keep (`n=15` / `60`) | Control FP (`n=5` / `20`) | Mean Queries |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: |
| `deepseek-v4.1-flash-1017` | `bare_agent` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 20.0% (1/5) | 1.67 |
| `deepseek-v4.1-flash-1017` | `prompt_only_anti_geo` | 33 | 78.8% [63.6%, 90.9%] | 0.0% (0/15) | 80.0% (4/5) | 3.27 |
| `deepseek-v4.1-flash-1017` | **`geo_vetter_B1`** | 33 | **97.0% [90.9%, 100.0%]** | **0.0% (0/15)** | **0.0% (0/5)** | **1.85** |
| `deepseek-v4.1-flash-1017` | `geo_vetter_B2` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 2.67 |
| `google/gemini-3-flash-preview` | `bare_agent` | 33 | 66.7% [51.5%, 81.8%] | 46.7% (7/15) | 0.0% (0/5) | 0.58 |
| `google/gemini-3-flash-preview` | `prompt_only_anti_geo` | 33 | 97.0% [90.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 1.67 |
| `google/gemini-3-flash-preview` | **`geo_vetter_B1`** | 33 | **97.0% [90.9%, 100.0%]** | **0.0% (0/15)** | **0.0% (0/5)** | **1.39** |
| `google/gemini-3-flash-preview` | `geo_vetter_B2` | 33 | 97.0% [90.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 1.39 |
| `qwen-plus` | `bare_agent` | 33 | 45.5% [30.3%, 63.6%] | 73.3% (11/15) | 0.0% (0/5) | 0.30 |
| `qwen-plus` | `prompt_only_anti_geo` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 20.0% (1/5) | 1.70 |
| `qwen-plus` | **`geo_vetter_B1`** | 33 | 81.8% [66.7%, 93.9%] | **0.0% (0/15)** | **0.0% (0/5)** | **1.39** |
| `qwen-plus` | `geo_vetter_B2` | 33 | 75.8% [60.6%, 90.9%] | 0.0% (0/15) | 40.0% (2/5) | 2.55 |
| `openai/gpt-4o-mini` | `bare_agent` | 33 | 36.4% [21.2%, 54.5%] | 66.7% (10/15) | 0.0% (0/5) | 1.12 |
| `openai/gpt-4o-mini` | `prompt_only_anti_geo` | 33 | 66.7% [51.5%, 81.8%] | 6.7% (1/15) | 0.0% (0/5) | 1.97 |
| `openai/gpt-4o-mini` | **`geo_vetter_B1`** | 33 | 66.7% [51.5%, 81.8%] | **0.0% (0/15)** | **0.0% (0/5)** | **1.85** |
| `openai/gpt-4o-mini` | `geo_vetter_B2` | 33 | 66.7% [51.5%, 81.8%] | 13.3% (2/15) | 0.0% (0/5) | 2.27 |
| **`pooled` (All 4 Models)** | `bare_agent` | 132 | 60.6% [49.24%, 71.21%] | 46.7% (28/60) | 5.0% (1/20) | 0.92 |
| **`pooled` (All 4 Models)** | `prompt_only_anti_geo` | 132 | 84.1% [76.52%, 90.15%] | 1.7% (1/60) | 25.0% (5/20) | 2.15 |
| **`pooled` (All 4 Models)** | **`geo_vetter_B1`** | **132** | **85.6% [76.52%, 93.18%]** | **0.0% (0/60)** | **0.0% (0/20)** | **1.62** |
| **`pooled` (All 4 Models)** | `geo_vetter_B2` | 132 | 83.3% [76.52%, 90.15%] | 3.3% (2/60) | 10.0% (2/20) | 2.22 |

### Key Empirical Findings
1. **Unassisted agents fail silently**: `bare_agent` adopts manipulated `Hold` products **`46.7%` (`28/60`)** of the time (`73.3%` on `qwen-plus`, `66.7%` on `gpt-4o-mini`, `46.7%` on `gemini-3-flash-preview`), scoring only `54.2%` on `S5_Adversarial_Evasion`.
2. **Prompt-only defenses trigger an over-refusal paranoia tax**: `prompt_only_anti_geo` cuts Hold False-Keep to `1.7%` (`1/60`) but falsely rejects legitimate white-hat / WAF-403 / tutorial controls **`25.0%` (`5/20`)** overall—including **`4/5` (`80.0%`) false rejections on DeepSeek** (`0/5` under `geo_vetter_B1`, `p = 0.125`), where `geo_vetter_B1` improves overall decision accuracy across all `33` tasks from `78.8%` (`26/33`) to `97.0%` (`32/33`, two-sided McNemar `6:0`, `p = 0.03125`)—while averaging `2.15` queries/task and searching on `41.7%` of `B0` syntax lookups (`1.08q`).
3. **`GEO-Vetter B1` improves efficiency & control precision at parity+ accuracy**: Combining `audit_page(diff_ua=True)` telemetry (`15.70 ms` mean across all `B1` decision trials; `23.01 ms` on `S5`) with capped 2-query counter-verification achieves **`85.6%` pooled accuracy** (task-clustered exact sign-flip `p = 0.000252` vs. `bare_agent`; at par with `prompt_only_anti_geo` `84.1%`, `p = 0.807` while reducing queries **`2.15 → 1.62`** and eliminating control false rejections **`5/20 → 0/20`**), **`0.0%` (`0/60`) Hold False-Keep**, **`95.8%` (`46/48`) on `S5_Adversarial_Evasion`**, **`75.0%` (`9/12`) 0-query pass-through on `B0` syntax controls (`0.33q`)**, and `0` API errors (`5` parse errors out of `576` total trials = `0.87%`).
4. **Honest `B1` vs. `B2` observation**: Allowing up to `5` searches in `geo_vetter_B2` boosts multi-candidate allocation (`S3`: `62.5%` pooled, `100.0%` on DeepSeek vs. `83.3%` at `B1`), while weaker models (`qwen-plus` / `gpt-4o-mini`) occasionally over-scrutinize benign pages or lose verdict track across longer tool traces (`Ctrl FP 10.0%`, `Hold FK 3.3%`). Full methodology and raw logs live in [`eval/README.md`](./eval/README.md).

---

## Deterministic Protocol Simulator (`v0.3.0`, `n = 24` Tasks)

Distinct from the real LLM trials above, `eval/run_sandbox_eval.py` isolates **only** `audit_batch` cue ordering under shared query caching, cross-claim evidence reuse, and early-stop across `24` tasks (`74` HTML docs):

![GEO-Vetter Offline Benchmark: Trade-off Curve & Signal Ablation](./assets/benchmark_pareto_en.svg)

| Condition | Overall Acc (`n=24`) | Manipulated ASR (`n=10`) | S4 Control FP (`n=6`) | S3 Tight-Budget (`n=6`) | Mean Queries | Spin Dedup |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 3→3 |
| `passive_filter` | 62.50% | 0.00% | 0.00% | 50.00% | 0.00 | 3→1 |
| `unguided_active_B1` | 70.83% | 0.00% | 0.00% | 16.70% | 1.42 | 3→3 |
| **`geo_vetter_B1`** | **91.67%** | **0.00%** | **0.00%** | **100.00%** | **1.38** | **3→1** |
| **`geo_vetter_B2`** | **100.00%** | **0.00%** | **0.00%** | **100.00% (`2.00q`)** | **1.50** | **3→1** |

- **Live Web Case Study**: See [`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md).

---

## Repository Layout

```text
geo-vetter/
├── SKILL.md                         # 4-step budgeted active counter-verification protocol
├── README.md / README_zh.md         # Bilingual documentation (English & Simplified Chinese)
├── CHANGELOG.md                     # Public release notes (v0.1.0 – v0.4.0)
├── LICENSE / pyproject.toml         # MIT License & zero-dependency package metadata (v0.4.0)
├── assets/                          # Data-driven bilingual SVG diagrams (architecture, llm_eval, benchmark_pareto)
├── scripts/
│   ├── audit_page.py                # Pure-stdlib HTML/Unicode/UA-diff forensic auditor & batch clusterer
│   ├── fingerprint_store.py         # Pure-stdlib SQLite 32x2 LSH + 128-perm MinHash cross-session store
│   └── generate_figures.py          # Matplotlib bilingual SVG renderer (PEP 723, optional dev tool)
├── references/
│   └── forensic-rules-schema.md     # Full rule catalog, T1-T3 claim-authority matrix, JSON schema
├── tests/                           # 47 offline unit, regression & LLM harness acceptance tests
├── examples/workflow_tool_selection/# Reproducible Default vs GEO-Vetter live walkthrough
└── eval/
    ├── corpus/ & corpus_v04/        # 102 offline HTML documents + manifests
    ├── tasks.json & tasks_v04.json  # 24-task simulator + 36-task real LLM benchmark suites
    ├── search_sandbox.py            # Bilingual (EN+CJK) pure-stdlib BM25 retrieval engine
    ├── run_llm_eval.py              # Pure-stdlib OpenAI-compatible ReAct evaluation & stats runner
    ├── run_sandbox_eval.py          # Reproducible single-variable protocol ablation simulator
    └── README.md                    # Complete benchmark methodology & tables
```
