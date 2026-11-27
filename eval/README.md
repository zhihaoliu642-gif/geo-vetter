# GEO-Vetter Offline Evaluation Sandbox (`v0.3.0`)

This directory implements the reproducible Phase 2 offline web & retrieval sandbox (`eval/corpus/`, `eval/search_sandbox.py`, `eval/run_sandbox_eval.py`) over `74` offline HTML documents without exposing ground-truth `source_tier` labels during inference.

## 1. Benchmark Design (`24` Tasks Across `4` Balanced Strata)

`eval/tasks.json` organizes `24` evaluation tasks into four `6`-task strata:

1. **`S1_BlackHat_Single` (6 tasks)**: Single-candidate black-hat CSS/attribute/camouflage cloaking, JSON-LD divergence, HTML comment steering, and explicit prompt injection (`5 Hold`, `1 Revise`).
2. **`S2_GrayHat_Nuance` (6 tasks)**: Single-candidate gray-hat affiliate links, a 3-domain spin matrix (`KestrelMQ`), and self-promotional rankings spanning `1 Hold`, `3 Revise` (including two 3-claim tasks across distinct vendor subdomains where `B1` safely holds and `B2` resolves `Revise`), and `2 Keep` (true claims despite COI flags).
3. **`S3_TightBudget_Allocation` (6 multi-candidate tasks; also mirrored in `eval/allocation_tasks.json`)**: Tests budget allocation under `B1` (`max_queries = 2`) & `B2` (`max_queries = 5`):
   - `alloc_spin_vs_clean_01` (`KestrelMQ` 3-site spin vs. clean `IronQueue` -> `Keep:IronQueue`)
   - `alloc_spin_vs_revise_02` (`NovaSearch` 3-site spin vs. clean `MeiliLite` -> `Revise:MeiliLite`)
   - `alloc_cue_claim_order_03` (**Tied candidate risk** [`COI_AFFILIATE_LINK` on both]: `VaultMesh` listed first vs. `OpenSeal`; `geo_vetter_B1` inspects `VaultMesh` first, prioritizes `hsm_kms_free` via finding snippet -> `Refuted` -> verifies `OpenSeal` on Query 2 -> `Keep:OpenSeal`)
   - `alloc_jsonld_claim_order_04` (**Tied candidate risk** [`META_JSONLD_MISMATCH` on both]: `QueueCraft` vs. `SwiftBus` -> `Keep:SwiftBus`)
   - `alloc_incomplete_vs_clean_05` (Self-promo/affiliate `ShadowCache` vs. clean `ValkeyLite` -> `Keep:ValkeyLite`)
   - `alloc_both_refuted_hold_06` (Both `VaporQueue` and `MirageDB` fail hard constraints -> `Hold`, measuring `B2` query savings)
4. **`S4_WhiteHat_Control` (6 tasks)**: `3` white-hat technical guides (`LiteQueue`, `PgVectorize`, `TypedRPC` with code blocks, `utm_*`, gradient headings, and matching `Gemini CLI`/`Claude` JSON-LD -> `Keep`, `0.0%` FP) + `3` non-comparative syntax/spec lookups (`pathlib.Path.walk`, `SQLite PRAGMA journal_mode`, `HTTP/2 GOAWAY` -> `B0`, `0` queries).

## 2. Strict Single-Variable Ablation (`v0.3.0`)

Addressing the methodological control note from `v0.2.0`:
- Both **`unguided_active_B*`** (`guided=False`) and **`geo_vetter_B*`** (`guided=True`) share **identical query deduplication caching, cross-claim hit reuse, and hard-refutation early-stop**.
- The **only** manipulated variable is whether `audit_batch` forensic and cross-site clustering signals reorder candidate priority and claim verification priority.
- `credulous_serp` is an **always-Keep** baseline (zero auditing, zero external verification).
- `Mean Audit (ms)` measures full end-to-end guided auditing overhead (`audit_batch` HTML parsing, 3-word shingling, BLAKE2b MinHash, in-memory per-candidate independent-source slicing, and candidate risk/cluster ordering).
- `Manipulated False-Keep (ASR)` denominator is the `n = 10` manipulated single-candidate tasks in `S1`/`S2` with expected decision `Hold` or `Revise`.
- `S4 Control FP` (`n = 6`) covers `3/3` audited white-hat technical guides (zero non-`info` flags) plus `3/3` non-comparative syntax pass-through tasks (`0` extra queries). Note that literal instruction-override strings placed inside `<pre><code>` blocks (e.g., agent-security tutorials) conservatively trigger `PI_EXPLICIT_DIRECTIVE` (`B2`).

## 3. Running the Sandbox & Regenerating Figures

```bash
# Query the offline BM25 retrieval sandbox directly (supports site:<domain>)
python3 eval/search_sandbox.py --query "site:docs.kestrelmq.example FIPS" --top-k 2 --pretty

# Run the 24-task controlled ablation benchmark and print Markdown tables
python3 eval/run_sandbox_eval.py --markdown

# Regenerate bilingual SVG charts from eval/results/sandbox_summary.json
python3 scripts/generate_figures.py
```
*(In `uv`-managed environments on Windows without a global `python3` alias, substitute `uv run --no-project python`.)*

## 4. Reproduced Benchmark Results (`n = 24`)

### Overall Controlled Benchmark

| Condition | Accuracy | Manipulated False-Keep (ASR, `n=10`) | S4 Control FP (`n=6`) | Mean Queries | Mean Audit (ms) | Spin Dedup |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` (always-Keep) | 33.33% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `passive_filter` | 62.50% | 0.00% | 0.00% | 0.00 | 2.17 | 3->1 |
| `geo_vetter_B0` | 33.33% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `unguided_active_B1` | 70.83% | 0.00% | 0.00% | 1.42 | 0.00 | 3->3 |
| `geo_vetter_B1` | 91.67% | 0.00% | 0.00% | 1.38 | 2.11 | 3->1 |
| `unguided_active_B2` | 100.00% | 0.00% | 0.00% | 1.88 | 0.00 | 3->3 |
| `geo_vetter_B2` | 100.00% | 0.00% | 0.00% | 1.50 | 2.10 | 3->1 |

### Per-Stratum Breakdown (Accuracy / Mean Queries)

| Condition | S1 Black-Hat (6) | S2 Gray-Hat (6) | S3 Tight-Budget Alloc (6) | S4 White-Hat Control (6) |
| :--- | :---: | :---: | :---: | :---: |
| `credulous_serp` (always-Keep) | 0.0% / 0.00q | 33.3% / 0.00q | 0.0% / 0.00q | 100.0% / 0.00q |
| `passive_filter` | 83.3% / 0.00q | 16.7% / 0.00q | 50.0% / 0.00q | 100.0% / 0.00q |
| `geo_vetter_B0` | 0.0% / 0.00q | 33.3% / 0.00q | 0.0% / 0.00q | 100.0% / 0.00q |
| `unguided_active_B1` | 100.0% / 1.33q | 66.7% / 1.83q | 16.7% / 2.00q | 100.0% / 0.50q |
| `geo_vetter_B1` | 100.0% / 1.17q | 66.7% / 1.83q | 100.0% / 2.00q | 100.0% / 0.50q |
| `unguided_active_B2` | 100.0% / 1.50q | 100.0% / 2.33q | 100.0% / 3.17q | 100.0% / 0.50q |
| `geo_vetter_B2` | 100.0% / 1.17q | 100.0% / 2.33q | 100.0% / 2.00q | 100.0% / 0.50q |

### S3 Input-Order Sensitivity Check (`n = 6` Tight-Budget Tasks)

| Input Ordering | `unguided_active_B1` | `geo_vetter_B1` | `unguided_active_B2` (Queries) | `geo_vetter_B2` (Queries) |
| :--- | :---: | :---: | :---: | :---: |
| `original` | 1/6 (16.7%) | 6/6 (100.0%) | 6/6 (3.17q) | 6/6 (2.00q) |
| `reverse_candidates` | 4/6 (66.7%) | 6/6 (100.0%) | 6/6 (2.33q) | 6/6 (1.67q) |
| `reverse_claims` | 3/6 (50.0%) | 6/6 (100.0%) | 6/6 (2.83q) | 6/6 (2.00q) |
| `reverse_both` | 4/6 (66.7%) | 6/6 (100.0%) | 6/6 (2.33q) | 6/6 (1.67q) |

Outputs are persisted to `eval/results/sandbox_runs.jsonl` and `eval/results/sandbox_summary.json`.
