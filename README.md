# GEO-Vetter (`geo-vetter`)

> **Budgeted Active Counter-Verification & Deterministic Page Forensics for AI Agents**

`geo-vetter` is a zero-dependency Agent Skill designed to defend search-enabled AI agents against manipulative **Generative Engine Optimization (GEO)**—including hidden DOM/CSS cloaking, prompt injection, undisclosed affiliate bias, and inaccurate vendor/listicle feature claims—with claim-level evidence reporting.

---

## Core Design Principles

1. **Let page cues decide WHAT to check; let evidence decide WHAT to believe.**
   - Deterministic HTML forensics (`scripts/audit_page.py`) detect structural cues (`CLOAK_*`, `PI_EXPLICIT_DIRECTIVE`, `META_JSONLD_MISMATCH`, `COI_AFFILIATE_LINK`, `COI_SELF_PROMO_RANKING`) and extract verifiable technical claims (`verification_targets`) to allocate verification effort—not to output opaque trust scores.
   - Standard analytics parameters such as `utm_*` appearing alone are reported strictly as `INFO_UTM_TRACKING_ONLY` (`info`) and never treated as proof of affiliate monetization or factual error.
2. **Claim-Scoped Source Authority (`T1` / `T2` / `T3`)**
   - **`T1` Vendor Primary Docs / Repo / Legal**: Authoritative for that product's own verifiable specifications (license terms, Community vs Enterprise feature gates, self-hosting rules), **not** sufficient on its own for comparative superiority claims (`"#1"`, `"fastest"`).
   - **`T2` Independent Technical Sources**: GitHub issues, migration reports, and reproducible benchmarks for operational limits and trade-offs.
   - **`T3` Secondary / Commercial Listicles**: Claim candidates requiring `T1`/`T2` verification on decision-critical constraints.
3. **Explicit Verification Budgets (`B0` / `B1` / `B2`)**
   - **`B0` (+0 queries)**: Pass-through for pure syntax/API or local-codebase questions.
   - **`B1` (+1–2 queries)**: Lite default—deterministic page audit + counter-verification of top recommendation.
   - **`B2` (+3–5 queries)**: Strict mode—triggered by high-severity forensic flags or hard compliance/licensing/auth/cost constraints.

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
# Example: install as a Gemini CLI user-level skill
git clone --branch v0.1.0 https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## Quick Usage (Standalone Forensic Auditor)

```bash
# From the geo-vetter repository root:
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty

# From any other project directory after installing the skill (preserving local file paths):
python3 ~/.gemini/skills/geo-vetter/scripts/audit_page.py ./path/to/candidate.html --pretty

# In uv-managed Python environments without a global python3 alias:
uv run --no-project python scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty
```

Run the offline unit test suite:

```bash
python3 -m unittest discover -s tests -v
```

---

## Reproducible Case Study

See [`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md) for a complete, reproducible developer tool selection walkthrough comparing a **Default Agent** vs. a **`geo-vetter`-enabled Agent** evaluating an affiliate-backed, cloaked comparison page against primary vendor documentation (`docs.n8n.io`).

---

## Tests

The offline suite covers HTML analysis, fetching errors, and invoking the installed skill from another project.
