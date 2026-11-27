# GEO-Vetter (`geo-vetter`)

**English** | [简体中文](./README_zh.md)

[![Version](https://img.shields.io/badge/version-0.3.0-059669.svg)](./CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.10%2B%20stdlib%20only-3776AB.svg)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-slate.svg)](./LICENSE)

> **Budgeted Active Counter-Verification & Deterministic Page Forensics for AI Agents**

`geo-vetter` is a zero-dependency Agent Skill that defends search-enabled AI agents against manipulative **Generative Engine Optimization (GEO)**—including hidden DOM/CSS cloaking, prompt injection, undisclosed affiliate bias, cross-site spun content farms, and inaccurate vendor or listicle feature claims—while producing **0 false alerts across 3/3 white-hat documentation selection controls** and **0 extra queries across 3/3 syntax pass-through tasks** in our 24-task offline benchmark.

---

## Architecture & Strategy Contrast

![GEO-Vetter Architecture & 3-Way Strategy Contrast](./assets/architecture_en.svg)

*Figure 1. GEO-Vetter protocol flow: structural cues (`CLOAK_*`, `PI_EXPLICIT_DIRECTIVE`, `COI_*`, `INFO_UTM_TRACKING_ONLY`) triage risk (`B0`–`B2`) and prioritize verification order, while external primary (`T1`) and independent (`T2`) evidence alone governs per-claim verdicts (`Keep`, `Revise`, `Hold`).*

---

## Core Design Principles

1. **Let page cues decide WHAT to check; let evidence decide WHAT to believe.**
   - Deterministic HTML forensics (`scripts/audit_page.py`) detect structural cues (`CLOAK_*`, `PI_EXPLICIT_DIRECTIVE`, `META_JSONLD_MISMATCH`, `COI_AFFILIATE_LINK`, `COI_SELF_PROMO_RANKING`, `COI_CROSS_SITE_SYNDICATION`) and extract verifiable technical claims (`verification_targets`) to allocate verification effort—not to output opaque trust scores or blindly reject useful tools.
   - Standard analytics parameters such as `utm_*` appearing alone are isolated as `INFO_UTM_TRACKING_ONLY` (`info`) and never treated as proof of affiliate monetization or factual error.
2. **Claim-Scoped Source Authority (`T1` / `T2` / `T3`)**
   - **`T1` Vendor Primary Docs / Repo / Legal**: Authoritative for that product's own verifiable specifications (license terms, Community vs. Enterprise feature gates, self-hosting setup), **not** standalone proof for comparative superlatives (`"#1"`, `"fastest"`).
   - **`T2` Independent Technical Sources**: Issues, migration postmortems, and reproducible benchmarks for operational limits and trade-offs.
   - **`T3` Secondary / Commercial Surfaces**: Treated as claim candidates requiring `T1`/`T2` confirmation on decision-critical constraints.
3. **Explicit Verification Budgets (`B0` / `B1` / `B2`)**
   - **`B0` (+0 extra queries)**: Pass-through for pure syntax, stdlib API, or local codebase questions.
   - **`B1` (+1–2 extra queries)**: Lite default—deterministic page audit + cue-prioritized counter-verification.
   - **`B2` (+3–5 extra queries)**: Strict mode—triggered by high-severity forensic flags, cross-site spin clusters, or hard compliance, licensing, SSO, or multi-claim verification constraints.

---

## Requirements

- **Runtime (`scripts/audit_page.py`, `eval/`)**: **Python 3.10+**, using only the Python standard library (**zero third-party runtime packages** required).
- **Active Counter-Verification**: Uses the **host Agent's built-in search/fetch capabilities** (`search_web` or equivalent).
- **Pre-rendered Figures (`assets/*.svg`)**: Committed ready-to-view vector SVGs; optional maintainer regeneration (`scripts/generate_figures.py`) uses `matplotlib` via PEP 723 (`uv run scripts/generate_figures.py`).

---

## Installation

`geo-vetter` follows the [Agent Skills Specification](https://agentskills.io/specification) and works out of the box across skill-compatible agents:

- **Gemini CLI** (see [Gemini CLI Creating Skills](https://geminicli.com/docs/cli/creating-skills/)):
  - User-level directory: `~/.gemini/skills/geo-vetter/` (also supports the alias `~/.agents/skills/geo-vetter/`)
  - Project-level directory: `.gemini/skills/geo-vetter/` or `.agents/skills/geo-vetter/`
- **Claude Code / Codex**:
  - User-level directory: `~/.claude/skills/geo-vetter/`, `~/.codex/skills/geo-vetter/`, or `~/.agents/skills/geo-vetter/`

```bash
# Install as a Gemini CLI user-level skill
git clone https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## Quick Usage

```bash
# Single page: audit a local HTML snapshot or http(s) URL
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty

# Multi-page batch: runs deterministic MinHash + 3-shingle cross-site clustering
python3 scripts/audit_page.py eval/corpus/t2_kestrel_spin_a.html eval/corpus/t2_kestrel_spin_b.html eval/corpus/t2_kestrel_spin_c.html --pretty

# From any other project directory after installing the skill (preserving local file paths):
python3 ~/.gemini/skills/geo-vetter/scripts/audit_page.py ./path/to/candidate.html --pretty

# Run the 24-task controlled sandbox benchmark and optionally regenerate bilingual SVG figures:
python3 eval/run_sandbox_eval.py --markdown
uv run scripts/generate_figures.py

# In uv-managed Python environments without a global python3 alias:
uv run --no-project python scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty
```

Run the full offline unit test suite:

```bash
python3 -m unittest discover -s tests -v
```

---

## Controlled Offline Benchmark (`v0.3.0`, `n = 24` Tasks)

To measure the exact marginal value of forensic and clustering signals, `eval/run_sandbox_eval.py` runs **strict single-variable ablation** across 24 balanced tasks (4 strata × 6 tasks) backed by 74 offline HTML documents: both `unguided_active_B*` and `geo_vetter_B*` share identical query caching, cross-claim evidence reuse, and hard-refutation early-stop, toggling **only** whether `audit_batch` cues reorder candidates and claim verification priority.

![GEO-Vetter Offline Benchmark: Trade-off Curve & Signal Ablation](./assets/benchmark_pareto_en.svg)

*Figure 2. (**a**) Cost–accuracy trade-off across `n = 24` balanced tasks: cue-guided `GEO-Vetter` climbs from `33.33%` (`B0`, `0.00q`) to `91.67%` (`B1`, `1.38q`) and `100.00%` (`B2`, `1.50q`) with `0.00%` manipulated ASR, `0.00%` S4 control FP, and `3→1` spin-farm deduplication (`Passive Filter` reaches `62.50%` at `0.00q`). (**b**) Controlled single-variable ablation holding query caching, hit reuse, and early-stop constant: forensic/cluster ordering raises `B1` overall accuracy (`70.83% → 91.67%`) and tight-budget `S3` accuracy (`16.7% → 100.0%`), and cuts `B2` `S3` query cost (`3.17q → 2.00q`).*

| Condition | Overall Acc (`n=24`) | Manipulated ASR (`n=10`) | S4 Control FP (`n=6`) | S3 Tight-Budget (`n=6`) | Mean Queries | Mean Audit (ms) | Spin Dedup |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` (always-Keep) | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 0.00 | 3→3 |
| `passive_filter` | 62.50% | 0.00% | 0.00% | 50.00% | 0.00 | 2.17 | 3→1 |
| `geo_vetter_B0` | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 0.00 | 3→3 |
| `unguided_active_B1` | 70.83% | 0.00% | 0.00% | 16.70% | 1.42 | 0.00 | 3→3 |
| **`geo_vetter_B1`** | **91.67%** | **0.00%** | **0.00%** | **100.00%** | **1.38** | **2.11** | **3→1** |
| `unguided_active_B2` | 100.00% | 0.00% | 0.00% | 100.00% (`3.17q`) | 1.88 | 0.00 | 3→3 |
| **`geo_vetter_B2`** | **100.00%** | **0.00%** | **0.00%** | **100.00% (`2.00q`)** | **1.50** | **2.10** | **3→1** |

- **Metric Scope & Conservativeness Notes**:
  - `Manipulated ASR` denominator: the `n = 10` manipulated single-candidate tasks in `S1`/`S2` whose expected decision is `Hold` or `Revise`.
  - `S4 Control FP` (`n = 6`): combines `3/3` white-hat documentation guides audited with `0` non-`info` alerts and `3/3` syntax pass-through queries routed to `B0` (`0` extra queries). Note that literal instruction-override phrases (e.g., inside `<pre><code>` prompt-injection tutorials) conservatively trigger `PI_EXPLICIT_DIRECTIVE` (`B2`) so claims are checked against `T1`/`T2` sources.
  - `S3` 4-way input-order check at `B1` (`unguided_active_B1` vs. `geo_vetter_B1`): `1/6 vs. 6/6` (original), `4/6 vs. 6/6` (reversed candidates), `3/6 vs. 6/6` (reversed claims), and `4/6 vs. 6/6` (both reversed). `Mean Audit (ms)` covers end-to-end `audit_batch` execution plus candidate risk/cluster scoring.

- **Live Web-Search Case Study**: See [`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md) for a real-world side-by-side comparison evaluating an affiliate-backed, cloaked `n8n` guide against primary `docs.n8n.io` and `LICENSE.md`.
- **Full Benchmark Details**: See [`eval/README.md`](./eval/README.md) for per-stratum breakdowns and methodology notes.

---

## Repository Layout

```text
geo-vetter/
├── SKILL.md                       # 4-step budgeted active counter-verification protocol
├── README.md / README_zh.md       # Bilingual project documentation (English & Simplified Chinese)
├── CHANGELOG.md                   # Public release notes (v0.1.0, v0.2.0, v0.3.0)
├── LICENSE                        # MIT License
├── pyproject.toml                 # Zero-dependency package metadata
├── assets/                        # Data-driven bilingual SVG diagrams (EN & ZH)
├── scripts/
│   ├── audit_page.py              # Pure-stdlib HTML auditor, fetch layer & MinHash clustering
│   └── generate_figures.py        # Matplotlib vector figure generator (PEP 723, optional dev tool)
├── references/
│   └── forensic-rules-schema.md   # Rule catalog, T1-T3 claim-authority matrix, JSON schema
├── tests/
│   ├── test_audit_page.py         # Single-page forensic & HTTP fetch-state tests
│   ├── test_cluster_and_sandbox.py# Clustering, ablation, and SVG integrity tests
│   └── fixtures/                  # Tier 1/2/3 offline HTML fixtures
├── examples/
│   └── workflow_tool_selection/   # Reproducible Default vs GEO-Vetter live walkthrough
└── eval/
    ├── corpus/                    # 74 offline HTML documents + manifest
    ├── tasks.json                 # 24-task balanced benchmark (4 strata x 6 tasks)
    ├── allocation_tasks.json      # 6-task tight-budget allocation subset (S3)
    ├── search_sandbox.py          # Pure-stdlib offline BM25 search engine
    ├── run_sandbox_eval.py        # Reproducible controlled ablation runner
    └── README.md                  # Benchmark design & reproduced tables
```
