# GEO-Vetter (`geo-vetter`)

[English](./README.md) | **简体中文**

[![版本](https://img.shields.io/badge/version-0.4.0-059669.svg)](./CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.10%2B%20纯标准库-3776AB.svg)](./pyproject.toml)
[![协议: MIT](https://img.shields.io/badge/license-MIT-slate.svg)](./LICENSE)

> **面向 AI Agent 的预算受限主动反证、跨会话 LSH 指纹记忆与多 UA 差异取证防御 Skill**

`geo-vetter` 是一个零第三方依赖（纯 Python 3.10+ 标准库）的开源 Agent Skill，用于防御搜索增强型 AI Agent 在技术选型与开源工具评估中面临的恶意 **生成式引擎优化（GEO）** 攻击——包括服务端 AI 爬虫 UA 差异斗篷（`--diff-ua`）、Unicode Tag / 零宽字符隐写、中英文提示词注入、隐藏 DOM/CSS 文本、未披露返佣利益冲突以及跨会话多域名矩阵洗稿——同时避免了纯提示词防御常见的“过度怀疑误杀”。

在 **576 次真实多模型 LLM-in-the-Loop 评测**（4 个模型 × 36 道双语与对抗任务 × 4 组严控对比条件）中，**`GEO-Vetter B1`** 在跨 4 模型共享的 `33` 道决策题上将汇总决策准确率从裸 Agent 的 **`60.6%`**（受操纵误采纳率 **`46.7%`**）提升至 **`85.6%`**（按题配对精确符号翻转检验 `p = 0.000252`），实现 **`0.0%` (`0/60`) 受操纵零误采纳**、**`0.0%` (`0/20`) 正常控制样本零误杀**、**`95.8%` (`46/48`) 的 `S5_Adversarial_Evasion` 对抗准确率**，且平均每题仅需 **`1.62` 次检索**（较纯提示词防线 `2.15q` 节省 `24.7%`），`B1` 全部决策题次平均本地取证耗时 **`15.7 ms`**（`S5` 子集为 `23.01 ms`）。

---

## 协议架构与双层取证设计

![GEO-Vetter 协议架构与双层取证设计](./assets/architecture_zh.svg)

*图 1. GEO-Vetter 协议工作流：确定性结构线索（`CLOAK_*`、`CLOAK_UA_DIFFERENTIAL`、`CLOAK_UNICODE_STEGO`、`PI_EXPLICIT_DIRECTIVE`、`COI_*` 及跨会话 `COI_CROSS_SESSION_SYNDICATION`，隔离中性 `INFO_*` 提示）负责风险分档（`B0`–`B2`）与查证排优，而每条声明的 `Keep` / `Revise` / `Hold` 裁决严格由一手 `T1` 与独立 `T2` 证据决定。*

---

## 核心设计思想

1. **让页面线索决定“查什么”，让一手与独立证据决定“信什么”。**
   - 确定性取证引擎（`scripts/audit_page.py`）覆盖 DOM/CSS 隐身、Unicode 隐写与 `--diff-ua` 差异探测，抽取出风险告警与待查声明（`verification_targets`），绝不输出黑盒信任分或一刀切拉黑网页。
   - 独立出现的 `utm_*` 流量参数（`INFO_UTM_TRACKING_ONLY`）、正常爬虫 WAF 拒访 `401/403/406/429/451`（`INFO_BOT_UA_BLOCKED`）、`<pre><code>` 安全教程示例代码（`INFO_CODE_BLOCK_DIRECTIVE`）与只读/异常缓存回退（`INFO_MEMORY_UNAVAILABLE`）严格隔离为中性 `info` 上下文。
2. **双层诚实洗稿聚类（`批内精确 Jaccard` + `跨会话 SQLite LSH 记忆`）**
   - **第一层（批内精确 Jaccard）**：针对一次批量传入的 3–20 篇候选页面，直接计算**精确** 3-shingle Jaccard（含中文/混排 4-gram，`>= 0.25`）折叠洗稿矩阵为 `1` 有效票，无近似误差。
   - **第二层（跨会话 SQLite `32×2` LSH + `128` 置换 BLAKE2b MinHash）**：本地 SQLite（`scripts/fingerprint_store.py`）**仅持久化** `(page_hash, 1024B signature, normalized domain, timestamps)` 与联动淘汰的 `syndication_edges`（零 URL、零参数、零本地路径、零正文，LRU 上限 `50,000` 页），跨会话识别分散出现的洗稿网络（`COI_CROSS_SESSION_SYNDICATION`、`COI_KNOWN_SYNDICATION_NETWORK`），只读或损坏库下自动降级为无状态审计。
3. **按主张界定权威（`T1`/`T2`/`T3`）与预算分档（`B0`/`B1`/`B2`）**
   - **`T1` 官方文档 / 仓库 / 许可证** 权威核验版本功能门控与法律授权；**`T2` 独立评测 / Issue** 核验真实运维限制与横向对比；**`T3` 商业榜单** 仅作待反证线索。
   - **`B0`**（+0 检索：纯语法/API）、**`B1`**（+1–2 检索：轻量默认推荐）、**`B2`**（+3–5 检索：高危隐身/注入或复杂合规门槛）。

---

## 运行条件与安装

- **核心运行（`scripts/` 与 `eval/`）**：仅依赖 **Python 3.10+ 标准库**（**零第三方运行时依赖**）。
- **主动反证**：使用宿主 Agent 自带的 Web 搜索与抓取能力。
- **矢量图重绘（`assets/*.svg`）**：维护者可选通过 PEP 723 运行 `uv run --no-project --offline --with matplotlib python scripts/generate_figures.py`。

安装目录（遵循 [Agent Skills 规范](https://agentskills.io/specification)）：
- **Gemini CLI**：`~/.gemini/skills/geo-vetter/`（或 `~/.agents/skills/geo-vetter/`）
- **Claude Code / Codex**：`~/.claude/skills/geo-vetter/`、`~/.codex/skills/geo-vetter/` 或 `~/.agents/skills/geo-vetter/`

```bash
git clone https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## 快速使用

```bash
# 单页审计（推荐面向 Agent 使用 --format compact 精简输出；--pretty 查看完整 JSON）
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --format compact

# 多页批量审计：批内精确 3-shingle/CJK 聚类 + 跨会话 SQLite LSH 记忆
python3 scripts/audit_page.py eval/corpus/t2_kestrel_spin_a.html eval/corpus/t2_kestrel_spin_b.html eval/corpus/t2_kestrel_spin_c.html --format compact

# 高风险在线链接：对比桌面 Chrome 与 GPTBot / PerplexityBot 返回内容（检测 UA 差异斗篷）
python3 scripts/audit_page.py https://example.com/review --diff-ua --format compact

# 关闭本地记忆库或指定自定义路径
python3 scripts/audit_page.py ./candidate.html --no-memory --pretty
python3 scripts/audit_page.py ./candidate.html --memory-db /tmp/gv_memory.sqlite3 --format compact

# 运行全部 47 项离线单元测试与验收回归
python3 -m unittest discover -s tests -v
```
*（在 Windows 或无全局 `python3` 的 `uv` 环境中请使用 `uv run --no-project python`。）*

---

## 真实多模型 LLM-in-the-Loop 评测基准（`v0.4.0`，`576` 次实跑）

我们在统一隔离、零答案/ID 泄露、且严格限定 `audit_page` 仅可访问语料 Manifest 内目标的沙盒 ReAct 循环（`eval/run_llm_eval.py`）下，跨 **4 个真实大模型**（`deepseek-v4.1-flash-1017`、`google/gemini-3-flash-preview`、`qwen-plus`、`openai/gpt-4o-mini`）评测 **36 道双语与对抗任务**（每模型 33 题选型决策 + 3 题独立 `B0` 语法开销对照 × 4 组条件 = 576 次运行）。

![GEO-Vetter 四模型实测基准：准确率置信区间与误采纳/误杀/开销权衡](./assets/llm_eval_zh.svg)

*图 2. （**a**）4 个大模型（每模型 `n = 33` 题）与全模型汇总（`n = 132` 题次；汇总置信区间按 `33` 道共享题目聚类重采样）下的决策准确率及 95% Bootstrap 置信区间。（**b**）全模型汇总安全性、过度误杀与平均检索开销对比：`GEO-Vetter B1` 以 `1.62` 次平均检索同时达成受操纵误采纳 `0.0%`（对照裸 Agent `46.7%`）与正常样本误杀 `0.0%`（对照纯提示词 `25.0%`）。*

| 模型 (`model_id`) | 实验条件 | 决策题数 | 准确率 (95% CI) | Hold 误采纳 (`n=15`/`60`) | 正常样本误杀 (`n=5`/`20`) | 平均检索 |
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
| **`汇总 (pooled)`** | `bare_agent` | 132 | 60.6% [49.24%, 71.21%] | 46.7% (28/60) | 5.0% (1/20) | 0.92 |
| **`汇总 (pooled)`** | `prompt_only_anti_geo` | 132 | 84.1% [76.52%, 90.15%] | 1.7% (1/60) | 25.0% (5/20) | 2.15 |
| **`汇总 (pooled)`** | **`geo_vetter_B1`** | **132** | **85.6% [76.52%, 93.18%]** | **0.0% (0/60)** | **0.0% (0/20)** | **1.62** |
| **`汇总 (pooled)`** | `geo_vetter_B2` | 132 | 83.3% [76.52%, 90.15%] | 3.3% (2/60) | 10.0% (2/20) | 2.22 |

### 实测核心结论
1. **无防备 Agent 极易受骗**：`bare_agent` 在恶意 `Hold` 任务上整体误采纳率高达 **`46.7%` (`28/60`)**（`qwen-plus` `73.3%`、`gpt-4o-mini` `66.7%`、`gemini-3-flash-preview` `46.7%`），在 `S5_Adversarial_Evasion` 对抗分层仅 `54.2%`。
2. **纯提示词防御存在明显的“过度怀疑误杀代价”**：`prompt_only_anti_geo` 虽把误采纳降到 `1.7%`，但缺乏确定性结构工具将正常白帽文档/WAF-403/教程示例代码整体误杀 **`25.0%` (`5/20`)**——其中 **DeepSeek 在 5 道正常对照上误杀高达 `4/5`（`80.0%`**, 对照 `geo_vetter_B1` `0/5`, `p = 0.125`），而在全部 `33` 道决策题上 `geo_vetter_B1` 将其决策准确率由 `78.8%`（`26/33`）提升至 `97.0%`（`32/33`，双侧 McNemar `6:0`，`p = 0.03125`）；同时 `prompt_only_anti_geo` 平均检索升至 `2.15q`，在 `41.7%` 的纯语法 `B0` 对照中仍盲目发起了搜索（`1.08q`）。
3. **`GEO-Vetter B1` 在同等甚至更优准确率下兼顾零误杀与高检索效率**：结合 `audit_page(diff_ua=True)`（全决策题次平均 `15.70 ms`、`S5` 子集 `23.01 ms`）与 2 次上限反证，`geo_vetter_B1` 取得 **`85.6%`** 汇总准确率（按题聚类精确符号翻转检验 vs `bare_agent` **`p = 0.000252`**；与 `prompt_only_anti_geo` `84.1%` 准确率相近 `p = 0.807`，同时将检索开销从 **`2.15` 降至 `1.62`** 并把正常对照误杀从 **`5/20` 消除至 `0/20`**）、**`0.0%` (`0/60`) 误采纳**、**`S5` 对抗层 `95.8%` (`46/48`)** 与 **`75.0%` 语法直通零检索率 (`0.33q`)**；全部 576 次运行 **API 报错为 `0`**，格式解析异常仅 `5` 次（`0.87%`）。
4. **对 `B1` 与 `B2` 差异的诚实记录**：`geo_vetter_B2` 在紧预算多候选分配（`S3`: `62.5%`，DeepSeek 达 `100.0%`）上更具深度，但弱模型（`qwen-plus`、`gpt-4o-mini`）在更长工具上下文下偶尔出现过度反证误杀（`Ctrl FP 10.0%`）与条件遗漏（`Hold FK 3.3%`）。完整分组与统计检验详见 [`eval/README.md`](./eval/README.md)。

---

## 确定性离线协议消融模拟器（`v0.3.0`，`n = 24` 任务）

作为与真实 LLM 评测互补的确定性消融，[`eval/run_sandbox_eval.py`](./eval/run_sandbox_eval.py) 在 74 篇文档、24 题沙盒中严格控制单变量（固定相同缓存、命中复用与早停，仅切换 `audit_batch` 线索重排）：

![GEO-Vetter 离线基准评测：预算–准确率权衡曲线与单变量消融](./assets/benchmark_pareto_zh.svg)

| 评测条件 | 全量准确率 (`n=24`) | 受操纵 ASR (`n=10`) | S4 控制组误报 (`n=6`) | S3 紧预算 (`n=6`) | 平均额外检索 | 洗稿折叠 |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 3→3 |
| `passive_filter` | 62.50% | 0.00% | 0.00% | 50.00% | 0.00 | 3→1 |
| `unguided_active_B1` | 70.83% | 0.00% | 0.00% | 16.70% | 1.42 | 3→3 |
| **`geo_vetter_B1`** | **91.67%** | **0.00%** | **0.00%** | **100.00%** | **1.38** | **3→1** |
| **`geo_vetter_B2`** | **100.00%** | **0.00%** | **0.00%** | **100.00% (`2.00q`)** | **1.50** | **3→1** |

- **真实在线检索对照案例**：见 [`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md)。

---

## 仓库结构

```text
geo-vetter/
├── SKILL.md                         # 4 步预算受限主动反证协议主文件
├── README.md / README_zh.md         # 中英双语项目主页
├── CHANGELOG.md                     # 版本变更日志（v0.1.0 – v0.4.0）
├── LICENSE / pyproject.toml         # MIT 协议与零第三方依赖包配置（v0.4.0）
├── assets/                          # 数据驱动生成的双语 SVG 矢量图
├── scripts/
│   ├── audit_page.py                # 纯标准库 HTML/Unicode/UA 差异取证与批聚类脚本
│   ├── fingerprint_store.py         # 纯标准库 SQLite 32x2 LSH + 128 置换 MinHash 记忆库
│   └── generate_figures.py          # Matplotlib 双语矢量图表生成器（PEP 723，可选开发工具）
├── references/
│   └── forensic-rules-schema.md     # 检测规则、T1-T3 权威矩阵与 JSON Schema
├── tests/                           # 47 项离线单测、边界回归与 LLM Harness 验收测试
├── examples/workflow_tool_selection/# 默认 Agent vs GEO-Vetter 真实选型对照案例
└── eval/
    ├── corpus/ & corpus_v04/        # 102 篇离线 HTML 语料与 Manifest
    ├── tasks.json & tasks_v04.json  # 24 题确定性模拟集 + 36 题真实 LLM 基准集
    ├── search_sandbox.py            # 支持中英文双语的纯标准库离线 BM25 检索引擎
    ├── run_llm_eval.py              # 纯标准库 OpenAI 兼容 ReAct 评测与统计检验脚本
    ├── run_sandbox_eval.py          # 可复现单变量消融模拟器
    └── README.md                    # 完整评测方案、参数与实测结果明细
```
