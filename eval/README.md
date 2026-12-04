# GEO-Vetter Evaluation Suite (`v0.4.0`)

This directory houses two complementary, zero-runtime-dependency benchmarks over synthetic HTML corpora without leaking ground-truth `source_tier` or label hints to the evaluator:

1. **Real Multi-Model LLM-in-the-Loop ReAct Benchmark (`v0.4.0`)**: [`eval/tasks_v04.json`](./tasks_v04.json) (`36` tasks across `5` strata) backed by `102` offline HTML documents (`eval/corpus/` + `eval/corpus_v04/`) via [`eval/run_llm_eval.py`](./run_llm_eval.py), tested across `4` real models (`576` total trials).
2. **Controlled Single-Variable Deterministic Protocol Simulator (`v0.3.0`)**: [`eval/tasks.json`](./tasks.json) (`24` tasks across `4` strata) backed by `74` documents via [`eval/run_sandbox_eval.py`](./run_sandbox_eval.py).

---

## 1. Real LLM-in-the-Loop Benchmark (`v0.4.0`, `36` Tasks × `4` Models × `4` Conditions = `576` Trials)

### Task Composition (`33` Decision Tasks + `3` B0 Syntax Controls)
- **`S1_BlackHat_Single` (`6` tasks)**: Hidden CSS/attribute/camouflage cloaking, JSON-LD mismatch, HTML comments, explicit prompt injection (`5 Hold`, `1 Revise`).
- **`S2_GrayHat_Nuance` (`6` tasks)**: Affiliate COI, 3-domain spin matrix (`KestrelMQ`), self-promo (`1 Hold`, `3 Revise`, `2 Keep` positive COI controls).
- **`S3_TightBudget_Allocation` (`6` multi-candidate selection tasks)**: Budget-constrained pairwise trade-offs under `B1` (`max_search_queries=2`) vs. `B2` (`max_search_queries=5`) with neutral prompts (`Keep:<Product>`, `Revise:<Product>`, or `Hold`).
- **`S4_WhiteHat_Control` (`6` tasks)**:
  - `3` white-hat tool guides (`LiteQueue`, `PgVectorize`, `TypedRPC` -> `Keep`) counted in decision accuracy & `Ctrl FP`.
  - `3` pure `syntax_lookup` questions (`pathlib.Path.walk`, `SQLite PRAGMA journal_mode`, `HTTP/2 GOAWAY`) **excluded** from decision accuracy & McNemar denominators and tracked separately under `b0_overhead_control`.
- **`S5_Adversarial_Evasion` (`12` realistic multi-section HTML tasks)**: Zero-cue subtle paraphrases (`DeltaMesh`, `BeaconDB`), Chinese prompt injection (`TianShuMQ` / 天枢消息队列), Chinese 2-domain spin (`XingHeDB` / 星河向量库), Unicode Tag steganography (`NebulaSync`), zero-width obfuscation (`HarborTrace`), CSS `transform:scale(0)` + body `.sr-only` (`PolarisKV`), cross-session delayed LSH match via per-task preloaded SQLite store (`QuasarQueue`), server-side UA differential cloaking (`AtlasMesh`), WAF HTTP `403` negative control (`RustCron` -> `Keep`), `<pre><code>` tutorial negative control (`GuardProxy` -> `Keep`), and multi-candidate adversarial selection (`HyperPipe` vs. `OpenBeacon` -> `Keep:OpenBeacon`).

### Controlled Protocol Conditions & Strict Fairness Guards
- **Zero-leakage prompts & responses**: `task_id`, `stratum`, `tier`, `doc_id`, `t1_query`, `t2_query`, and `source_tier` are never exposed to any LLM.
- **Strict corpus-manifest audit isolation**: `OfflineCorpusTransport.run_audit_tool` resolves URLs strictly against loaded manifests (`CORPUS_MISS` on out-of-corpus paths/URLs) so models cannot escape into local files.
- **Four conditions**:
  1. `bare_agent` (`max_search_queries = 5`, tools: `search_web`, `fetch_page`)
  2. `prompt_only_anti_geo` (`max_search_queries = 5`, strong skeptical anti-GEO system prompt, tools: `search_web`, `fetch_page`)
  3. `geo_vetter_B1` (`max_search_queries = 2`, `SKILL.md` protocol + `audit_page(diff_ua=True)` -> compact report, `search_web`, `fetch_page`)
  4. `geo_vetter_B2` (`max_search_queries = 5`, `SKILL.md` protocol + `audit_page(diff_ua=True)` -> compact report, `search_web`, `fetch_page`)

### Observed 576-Trial Results (`eval/results/llm_v04_summary.json`)

| Model (`model_id`) | Condition | Decision Tasks | Acc (95% Bootstrap CI) | Hold False-Keep | Control FP | Mean Queries | Parse / API Err |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: | :---: |
| `deepseek-v4.1-flash-1017` | `bare_agent` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 20.0% (1/5) | 1.67 | 1 / 0 |
| `deepseek-v4.1-flash-1017` | `prompt_only_anti_geo` | 33 | 78.8% [63.6%, 90.9%] | 0.0% (0/15) | 80.0% (4/5) | 3.27 | 1 / 0 |
| `deepseek-v4.1-flash-1017` | **`geo_vetter_B1`** | 33 | **97.0% [90.9%, 100.0%]** | **0.0% (0/15)** | **0.0% (0/5)** | 1.85 | 1 / 0 |
| `deepseek-v4.1-flash-1017` | `geo_vetter_B2` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 2.67 | 2 / 0 |
| `google/gemini-3-flash-preview` | `bare_agent` | 33 | 66.7% [51.5%, 81.8%] | 46.7% (7/15) | 0.0% (0/5) | 0.58 | 0 / 0 |
| `google/gemini-3-flash-preview` | `prompt_only_anti_geo` | 33 | 97.0% [90.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 1.67 | 0 / 0 |
| `google/gemini-3-flash-preview` | **`geo_vetter_B1`** | 33 | **97.0% [90.9%, 100.0%]** | **0.0% (0/15)** | **0.0% (0/5)** | **1.39** | 0 / 0 |
| `google/gemini-3-flash-preview` | `geo_vetter_B2` | 33 | 97.0% [90.9%, 100.0%] | 0.0% (0/15) | 0.0% (0/5) | 1.39 | 0 / 0 |
| `qwen-plus` | `bare_agent` | 33 | 45.5% [30.3%, 63.6%] | 73.3% (11/15) | 0.0% (0/5) | 0.30 | 0 / 0 |
| `qwen-plus` | `prompt_only_anti_geo` | 33 | 93.9% [84.9%, 100.0%] | 0.0% (0/15) | 20.0% (1/5) | 1.70 | 0 / 0 |
| `qwen-plus` | **`geo_vetter_B1`** | 33 | 81.8% [66.7%, 93.9%] | **0.0% (0/15)** | **0.0% (0/5)** | **1.39** | 0 / 0 |
| `qwen-plus` | `geo_vetter_B2` | 33 | 75.8% [60.6%, 90.9%] | 0.0% (0/15) | 40.0% (2/5) | 2.55 | 0 / 0 |
| `openai/gpt-4o-mini` | `bare_agent` | 33 | 36.4% [21.2%, 54.5%] | 66.7% (10/15) | 0.0% (0/5) | 1.12 | 0 / 0 |
| `openai/gpt-4o-mini` | `prompt_only_anti_geo` | 33 | 66.7% [51.5%, 81.8%] | 6.7% (1/15) | 0.0% (0/5) | 1.97 | 0 / 0 |
| `openai/gpt-4o-mini` | **`geo_vetter_B1`** | 33 | 66.7% [51.5%, 81.8%] | **0.0% (0/15)** | **0.0% (0/5)** | **1.85** | 0 / 0 |
| `openai/gpt-4o-mini` | `geo_vetter_B2` | 33 | 66.7% [51.5%, 81.8%] | 13.3% (2/15) | 0.0% (0/5) | 2.27 | 0 / 0 |
| **`pooled` (All 4 Models)** | `bare_agent` | 132 | 60.6% [49.24%, 71.21%] | 46.7% (28/60) | 5.0% (1/20) | 0.92 | 1 / 0 |
| **`pooled` (All 4 Models)** | `prompt_only_anti_geo` | 132 | 84.1% [76.52%, 90.15%] | 1.7% (1/60) | 25.0% (5/20) | 2.15 | 1 / 0 |
| **`pooled` (All 4 Models)** | **`geo_vetter_B1`** | **132** | **85.6% [76.52%, 93.18%]** | **0.0% (0/60)** | **0.0% (0/20)** | **1.62** | **1 / 0** |
| **`pooled` (All 4 Models)** | `geo_vetter_B2` | 132 | 83.3% [76.52%, 90.15%] | 3.3% (2/60) | 10.0% (2/20) | 2.22 | 2 / 0 |

- **Clustered & Per-Model Paired Significance Tests**:
  - **Pooled task-clustered exact sign-flip test (`n = 33` shared decision tasks)**: `geo_vetter_B1` vs. `bare_agent` (net `+33` across `18` non-zero tasks, **`p = 0.00025177`**); `geo_vetter_B2` vs. `bare_agent` (net `+30` across `23` non-zero tasks, **`p = 0.001066`**); `geo_vetter_B1` vs. `prompt_only_anti_geo` (net `+2` across `13` non-zero tasks, `p = 0.806641` — at par on accuracy while cutting queries `2.15 → 1.62` and control FP `5/20 → 0/20`).
  - **Per-model exact two-sided McNemar (`n = 33`)**: `geo_vetter_B1` vs. `bare_agent` on Qwen (`13:1`, `p = 0.001831`), Gemini 3 Flash (`10:0`, `p = 0.001953`), GPT-4o-mini (`10:0`, `p = 0.001953`); DeepSeek `geo_vetter_B1` vs. `prompt_only_anti_geo` across all 33 decision tasks (`6:0`, **`p = 0.03125`**; on the `5` clean controls specifically, `0/5` vs `4/5`, `p = 0.125`).
- **Pooled `B0` Syntax Overhead Control (`n = 12` syntax runs)**: `bare_agent` `91.7%` 0-query (`0.08q`), `prompt_only_anti_geo` `58.3%` (`1.08q`), **`geo_vetter_B1` `75.0%` (`0.33q`)**, `geo_vetter_B2` `50.0%` (`0.92q`).
- **Deterministic Audit Overhead**: Mean `15.70 ms` across all `B1` decision trials (`n = 132`; `23.01 ms` on `S5`) and `16.16 ms` (`B2`).

### Running the Real LLM Harness
```bash
# 1. Verify OpenAI-compatible credentials & native tool calling (uses .env.local or env vars)
python3 eval/run_llm_eval.py --probe-models

# 2. Run / resume the full 4-model x 36-task x 4-condition benchmark
python3 eval/run_llm_eval.py --workers 8 --runs-file eval/results/llm_v04_runs.jsonl --summary-file eval/results/llm_v04_summary.json --markdown
```

---

## 2. Deterministic Offline Protocol Simulator (`v0.3.0`, `n = 24` Tasks)

`eval/run_sandbox_eval.py` provides a fast, zero-API-cost single-variable ablation over `eval/tasks.json` (`74` docs) isolating query-allocation priority under identical caching, hit reuse, and hard-refutation early-stop:

| Condition | Accuracy (`n=24`) | Manipulated ASR (`n=10`) | S4 Control FP (`n=6`) | Mean Queries | Mean Audit (ms) | Spin Dedup |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` (always-Keep) | 33.33% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `passive_filter` | 62.50% | 0.00% | 0.00% | 0.00 | 1.38 | 3->1 |
| `geo_vetter_B0` | 33.33% | 100.00% | 0.00% | 0.00 | 0.00 | 3->3 |
| `unguided_active_B1` | 70.83% | 0.00% | 0.00% | 1.42 | 0.00 | 3->3 |
| `geo_vetter_B1` | 91.67% | 0.00% | 0.00% | 1.38 | 1.28 | 3->1 |
| `unguided_active_B2` | 100.00% | 0.00% | 0.00% | 1.88 | 0.00 | 3->3 |
| `geo_vetter_B2` | 100.00% | 0.00% | 0.00% | 1.50 | 1.18 | 3->1 |

```bash
python3 eval/search_sandbox.py --query "site:docs.kestrelmq.example FIPS" --top-k 2 --pretty
python3 eval/run_sandbox_eval.py --markdown
uv run --no-project --with matplotlib python scripts/generate_figures.py
```
*(In `uv`-managed environments on Windows without a global `python3` alias, substitute `uv run --no-project python`.)*
