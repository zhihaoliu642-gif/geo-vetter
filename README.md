# GEO-Vetter (`geo-vetter`)

> **Budgeted Active Counter-Verification & Deterministic Page Forensics for AI Agents**

`geo-vetter` is a zero-dependency Agent Skill that defends search-enabled AI agents against manipulative **Generative Engine Optimization (GEO)**—including hidden DOM/CSS cloaking, prompt injection, undisclosed affiliate bias, cross-site spun content farms, and inaccurate feature/licensing claims—while keeping zero false positives on legitimate technical documentation.

---

## Why GEO-Vetter?

- **Not a style classifier**: Guessing manipulation from writing tone penalizes high-quality documentation. `geo-vetter` combines **deterministic HTML/DOM forensics** with **budgeted active counter-verification** against primary (`T1`) and independent (`T2`) sources.
- **Let page cues decide WHAT to check; let evidence decide WHAT to believe.**
  - Structural flags (`CLOAK_*`, `PI_EXPLICIT_DIRECTIVE`, `META_JSONLD_MISMATCH`, `COI_AFFILIATE_LINK`, `COI_SELF_PROMO_RANKING`, `COI_CROSS_SITE_SYNDICATION`) prioritize verification effort and collapse multi-domain spin clusters to a single vote—they are **not** blind rejection labels.
  - Standard analytics tags such as `utm_*` appearing alone are isolated as `INFO_UTM_TRACKING_ONLY` (`info`) and never treated as proof of affiliate monetization or factual error.
- **Claim-Scoped Source Authority (`T1` / `T2` / `T3`)**
  - **`T1` Vendor Primary Docs / Repo / Legal**: Authoritative for that product's own verifiable specs (license terms, Community vs. Enterprise feature gates, self-hosting setup), **not** standalone proof for comparative superlatives (`"#1"`, `"fastest"`).
  - **`T2` Independent Technical Sources**: Issues, migration postmortems, and reproducible benchmarks for operational limits and trade-offs.
  - **`T3` Secondary / Commercial Surfaces**: Treated as claim candidates requiring `T1`/`T2` confirmation on decision-critical constraints.
- **Explicit Verification Budgets (`B0` / `B1` / `B2`)**
  - **`B0` (+0 queries)**: Pass-through for pure syntax, stdlib API, or local codebase questions.
  - **`B1` (+1–2 queries)**: Lite default—deterministic audit + counter-verification of top recommendation.
  - **`B2` (+3–5 queries)**: Strict mode—triggered by high-severity forensic flags, cross-site spin clusters, or hard compliance/licensing/SSO/cost constraints.

---

## Requirements

- **需要 Python 3.10+，无需安装第三方 Python 包**（`scripts/audit_page.py` 仅使用 Python 标准库）。
- **主动检索与一手源核验使用宿主 Agent 的搜索能力**（如宿主环境自带的 Web Search / Fetch 工具）。

---

## Installation

`geo-vetter` follows the [Agent Skills Specification](https://agentskills.io/specification) and works out of the box across skill-compatible agents:

- **Gemini CLI**（参见 [Gemini CLI 官方说明](https://geminicli.com/docs/cli/creating-skills/)）：
  - 用户级安装目录：`~/.gemini/skills/geo-vetter/`（同时支持兼容目录 `~/.agents/skills/geo-vetter/`）
  - 项目级安装目录：`.gemini/skills/geo-vetter/` 或 `.agents/skills/geo-vetter/`
- **Claude Code / Codex**：
  - 用户级安装目录：`~/.claude/skills/geo-vetter/`、`~/.codex/skills/geo-vetter/` 或 `~/.agents/skills/geo-vetter/`

```bash
# Install as a Gemini CLI user-level skill
git clone https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## Quick Usage (Standalone Forensic Auditor)

```bash
# Single page: audit a local HTML snapshot or http(s) URL
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty

# Multi-page batch: runs deterministic MinHash + 3-shingle cross-site clustering
python3 scripts/audit_page.py eval/corpus/t2_kestrel_spin_a.html eval/corpus/t2_kestrel_spin_b.html eval/corpus/t2_kestrel_spin_c.html --pretty

# Run the Phase 2 offline retrieval & query-allocation sandbox benchmark
python3 eval/run_sandbox_eval.py --markdown

# From any other project directory after installing the skill (preserving local file paths):
python3 ~/.gemini/skills/geo-vetter/scripts/audit_page.py ./path/to/candidate.html --pretty

# In uv-managed Python environments without a global python3 alias:
uv run --no-project python scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty
```

Run the full offline test suite:

```bash
python3 -m unittest discover -s tests -v
```

---

## Case Study & Offline Benchmark (`v0.2`)

- **Live Web-Search Case Study** ([`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md)): Side-by-side comparison of a Default Agent vs. a `geo-vetter`-enabled Agent auditing a cloaked, affiliate-backed workflow-engine comparison against primary `docs.n8n.io` / `LICENSE.md` documentation.
- **Offline Retrieval & Allocation Sandbox** ([`eval/README.md`](./eval/README.md)): Pure-stdlib BM25 sandbox (`28` HTML documents across `10` tasks) comparing always-Keep, passive filtering, same-budget unguided active controls, and `geo-vetter` across `B0`/`B1`/`B2` budgets—measuring both fixed-case regression accuracy and tight-budget (`B1=2`) active query allocation.

---

## Repository Layout

```text
geo-vetter/
├── SKILL.md                       # 4-step budgeted active counter-verification protocol
├── README.md                      # Project overview, requirements, installation, and usage
├── CHANGELOG.md                   # Public release notes (v0.1.0, v0.2.0)
├── LICENSE                        # MIT License
├── pyproject.toml                 # Zero-dependency package metadata
├── scripts/
│   └── audit_page.py              # Pure-stdlib HTML auditor, fetch layer & MinHash clustering
├── references/
│   └── forensic-rules-schema.md   # Rule catalog, T1-T3 claim-authority matrix, JSON schema
├── tests/
│   ├── test_audit_page.py         # Single-page forensic & HTTP fetch-state tests
│   ├── test_cluster_and_sandbox.py# Cross-site clustering & offline sandbox tests
│   └── fixtures/                  # Tier 1/2/3 offline HTML fixtures
├── examples/
│   └── workflow_tool_selection/   # Reproducible Default vs GEO-Vetter walkthrough
└── eval/
    ├── corpus/                    # Offline HTML corpus + manifest
    ├── tasks.json                 # Fixed-case regression suite (7 tasks)
    ├── allocation_tasks.json      # Budget-constrained query allocation suite (3 tasks)
    ├── search_sandbox.py          # Pure-stdlib offline BM25 search engine
    ├── run_sandbox_eval.py        # Reproducible 2-suite Pareto benchmark runner
    └── README.md                  # Benchmark design, controls & reproduced tables
```
