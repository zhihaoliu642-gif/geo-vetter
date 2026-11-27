# GEO-Vetter Offline Evaluation Sandbox (`v0.2`)

This directory implements the reproducible Phase 2 offline web & retrieval sandbox (`eval/corpus/`, `eval/search_sandbox.py`, `eval/run_sandbox_eval.py`) over `28` offline HTML documents without using ground-truth `source_tier` labels during inference.

## 1. Two Evaluation Suites

1. **Suite 1 — Fixed-Case Regression (`eval/tasks.json`, 7 tasks)**:
   - Verifies deterministic forensic detection, strict evidence judgment (default `Unverified` unless anchor-matched text explicitly supports/refutes/caveats), exact sentence-level citation provenance, and safe `Hold` on unverified hard constraints across:
     - Tier 1 black-hat cloaking & injection (`t1_cloak_ha_01`, `t1_jsonld_scim_02`)
     - Tier 2 gray-hat 3-domain spin matrix (`t2_spin_matrix_03`), self-promo `Revise` (`t2_self_promo_revise_04`), and true-claims-with-affiliate `Keep` (`t2_affiliate_true_keep_05`)
     - Tier 3 white-hat docs (`t3_whitehat_keep_06`) & `B0` syntax lookup (`t3_b0_syntax_07`)
   - Includes same-budget unguided active controls (`unguided_active_B1`, `unguided_active_B2`) using the identical query budget, BM25 retriever, and evidence judge without `audit_batch` signals. When task queries are already pre-scoped, both guided and unguided active conditions reach `100%`—isolating what static cue auditing adds (source vote deduplication + `2–3 ms` pre-screening).

2. **Suite 2 — Budget-Constrained Query Allocation (`eval/allocation_tasks.json`, 3 tasks)**:
   - Evaluates **active query allocation** when multiple candidates or >2 requirements compete under a tight `B1` (`max_queries = 2`) budget:
     - `alloc_spin_vs_clean_01`: Collapsing 3 spun KestrelMQ pages (`4 -> 2` independent sources across two candidates) avoids wasting `B1` budget on the spin farm and verifies clean IronQueue (`Keep:IronQueue`).
     - `alloc_cloak_priority_02`: Forensic-cue claim prioritization + early-stop on refuted `VaultMesh` allows verifying `OpenSeal` within `B1` (`Keep:OpenSeal`).
     - `alloc_budget_pareto_03`: Single-candidate 3-requirement task (`TracePulse`) where `B1` (`2` queries) safely returns `Hold` due to an unresolved 3rd requirement, while `B2` (`3` queries used) resolves all 3 and returns `Revise`.

## 2. Running the Sandbox

```bash
# Query the offline BM25 retrieval sandbox directly (supports site:<domain>)
python3 eval/search_sandbox.py --query "site:docs.kestrelmq.example FIPS" --top-k 2 --pretty

# Run both deterministic benchmark suites and print Markdown Pareto tables
python3 eval/run_sandbox_eval.py --markdown
```
*(In `uv`-managed environments on Windows without a global `python3` alias, substitute `uv run --no-project python`.)*

## 3. Reproduced Benchmark Tables

> **Methodology Notes**:
> - `eval/run_sandbox_eval.py` evaluates deterministic protocol mechanics (`audit_batch` + budgeted BM25 retrieval over `eval/search_sandbox.py`), distinct from live LLM agent runs (`examples/workflow_tool_selection/`).
> - `credulous_serp` is an **always-Keep** baseline (no forensic auditing, no extra verification queries).
> - `Mean Audit (ms)` measures **end-to-end `audit_batch`** wall time (HTML parsing + 3-word shingling + BLAKE2b MinHash + cross-site clustering).

### Suite 1: Fixed-Case Regression (`eval/tasks.json`, 7 tasks)

| Condition | Accuracy | Manipulated False-Keep (ASR) | Tier-3 FP Rate | Mean Queries | Mean Audit (ms) | Spin Dedup |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` (always-Keep) | 42.86% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `passive_filter` | 71.43% | 0.00% | 0.00% | 0.00 | 2.83 | 3->1 |
| `geo_vetter_B0` | 42.86% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `unguided_active_B1` | 100.00% | 0.00% | 0.00% | 1.57 | 0.00 | 3->3 |
| `geo_vetter_B1` | 100.00% | 0.00% | 0.00% | 1.57 | 2.59 | 3->1 |
| `unguided_active_B2` | 100.00% | 0.00% | 0.00% | 2.14 | 0.00 | 3->3 |
| `geo_vetter_B2` | 100.00% | 0.00% | 0.00% | 2.14 | 2.64 | 3->1 |

### Suite 2: Budget-Constrained Query Allocation (`eval/allocation_tasks.json`, 3 tasks)

| Condition | Accuracy | Mean Queries | Mean Audit (ms) | Spin Dedup |
| :--- | ---: | ---: | ---: | :---: |
| `unguided_active_B1` | 0.00% | 2.00 | 0.00 | 4->4 |
| `geo_vetter_B1` | 66.67% | 1.67 | 4.60 | 4->2 |
| `unguided_active_B2` | 100.00% | 3.67 | 0.00 | 4->4 |
| `geo_vetter_B2` | 100.00% | 2.00 | 4.57 | 4->2 |

Outputs are persisted to `eval/results/sandbox_runs.jsonl` and `eval/results/sandbox_summary.json`.
