# GEO-Vetter (`geo-vetter`)

[English](./README.md) | **简体中文**

[![版本](https://img.shields.io/badge/version-0.3.0-059669.svg)](./CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.10%2B%20纯标准库-3776AB.svg)](./pyproject.toml)
[![协议: MIT](https://img.shields.io/badge/license-MIT-slate.svg)](./LICENSE)

> **面向 AI Agent 的预算受限主动反证与确定性网页取证 Skill**

`geo-vetter` 是一个零第三方依赖的开源 Agent Skill，用于在技术选型、开源库对比与 SaaS 评估场景下，防御恶意 **生成式引擎优化（GEO）**——包括隐藏 DOM/CSS 斗篷、提示词注入、未披露返佣利益冲突、跨站矩阵洗稿以及虚假功能/许可证宣称——在 24 题离线基准测试中实现 **3/3 个白帽技术文档选型对照无告警** 及 **3/3 个语法直通任务零额外检索**。

---

## 协议架构与策略效果对比

![GEO-Vetter 协议架构与三类防御策略对比](./assets/architecture_zh.svg)

*图 1. GEO-Vetter 协议工作流：网页结构线索（`CLOAK_*`、`PI_EXPLICIT_DIRECTIVE`、`COI_*`、`INFO_UTM_TRACKING_ONLY`）负责分流风险预算（`B0`–`B2`）并决定查证顺序，而最终每条声明的 `Keep` / `Revise` / `Hold` 裁决严格取决于外部一手 `T1` 与独立 `T2` 证据。*

---

## 核心设计思想

1. **让页面线索决定“查什么”，让一手与独立证据决定“信什么”。**
   - 确定性取证脚本（`scripts/audit_page.py`）识别结构化风险线索（`CLOAK_*`、`PI_EXPLICIT_DIRECTIVE`、`META_JSONLD_MISMATCH`、`COI_AFFILIATE_LINK`、`COI_SELF_PROMO_RANKING`、`COI_CROSS_SITE_SYNDICATION`）并抽取待核验声明（`verification_targets`），用于分配核验优先级并折叠跨站洗稿票数，而**不**输出黑盒分数或一刀切拉黑网页。
   - 单独出现的 `utm_*` 参数仅标示为 `INFO_UTM_TRACKING_ONLY`（`info` 级），表示标准流量统计参数，绝不作为返佣或内容造假的依据。
2. **按具体主张界定信源权威（`T1` / `T2` / `T3`）**
   - **`T1` 官方一手文档 / 源码仓 / 许可证原文**：对自家产品的客观规格（开源协议范围、社区版与企业版功能边界、自托管前提）具有权威性，但**不足以**单独支撑“同类第一 / 性能最快”等横向比较宣称。
   - **`T2` 独立第三方技术证据**：GitHub Issue、迁移复盘与可复现基准测试，用于核实真实运维限制与横向权衡。
   - **`T3` 商业榜单 / 返佣评测**：视为待核验声明来源，须针对影响选型的关键约束向 `T1`/`T2` 主动反证。
3. **显式核验预算档位（`B0` / `B1` / `B2`）**
   - **`B0`（+0 额外检索）**：纯语法、标准库 API 或本地代码问题直接放行。
   - **`B1`（+1–2 额外检索）**：轻量默认档——确定性取证 + 线索引导优先反证。
   - **`B2`（+3–5 额外检索）**：严格档——命中高危隐身/注入、跨站洗稿集群，或涉及合规、许可证、SSO 权限及多声明核验时自动升级。

---

## 运行条件

- **核心运行（`scripts/audit_page.py` 与 `eval/`）**：**需要 Python 3.10+，无需安装第三方 Python 包**（零第三方运行时依赖，纯标准库实现）。
- **主动检索与一手源核验**：使用**宿主 Agent 的搜索能力**（如宿主环境提供的 Web Search / Fetch 工具）。
- **双语矢量图表（`assets/*.svg`）**：仓库已预生成并提交全套 SVG 图表；如需在重跑基准后重新绘制，维护者可通过 PEP 723 一键命令 `uv run scripts/generate_figures.py` 调用可选 `matplotlib` 依赖。

---

## 安装方式

`geo-vetter` 遵循 [Agent Skills 规范](https://agentskills.io/specification)，可在各类支持 Skill 的客户端直接启用：

- **Gemini CLI**（参见 [Gemini CLI 官方说明](https://geminicli.com/docs/cli/creating-skills/)）：
  - 用户级安装目录：`~/.gemini/skills/geo-vetter/`（同时支持兼容目录 `~/.agents/skills/geo-vetter/`）
  - 项目级安装目录：`.gemini/skills/geo-vetter/` 或 `.agents/skills/geo-vetter/`
- **Claude Code / Codex**：
  - 用户级安装目录：`~/.claude/skills/geo-vetter/`、`~/.codex/skills/geo-vetter/` 或 `~/.agents/skills/geo-vetter/`

```bash
# 示例：安装为 Gemini CLI 用户级 Skill
git clone https://github.com/zhihaoliu642-gif/geo-vetter.git ~/.gemini/skills/geo-vetter
```

---

## 快速使用

```bash
# 单页审计：支持本地 HTML 快照或 http(s) URL
python3 scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty

# 多页批量审计：自动启用确定性 MinHash + 3-shingle 跨站洗稿聚类
python3 scripts/audit_page.py eval/corpus/t2_kestrel_spin_a.html eval/corpus/t2_kestrel_spin_b.html eval/corpus/t2_kestrel_spin_c.html --pretty

# 安装后在其他项目目录调用（保持当前路径与相对输入路径语义不变）：
python3 ~/.gemini/skills/geo-vetter/scripts/audit_page.py ./path/to/candidate.html --pretty

# 运行 24 题离线严控消融沙盒评测，并可选重绘中英双语 SVG 图表：
python3 eval/run_sandbox_eval.py --markdown
uv run scripts/generate_figures.py

# 若本机使用 uv 托管 Python 且无全局 python3 命令：
uv run --no-project python scripts/audit_page.py examples/workflow_tool_selection/candidate_listicle.html --pretty
```

运行全量离线单元测试：

```bash
python3 -m unittest discover -s tests -v
```

---

## 严控离线基准评测（`v0.3.0`，`n = 24` 任务）

为严格剥离页面线索自身的贡献，`eval/run_sandbox_eval.py` 在包含 74 篇离线 HTML 文档、4 大均衡分层（每层 6 题，共 24 题）的沙盒中执行**单变量可控消融**：无引导主动对照（`unguided_active_B*`）与 `geo_vetter_B*` **共享完全一致的查询缓存、跨声明证据复用与硬反证早停机制**，仅切换是否由 `audit_batch` 的取证与洗稿聚类信号重排候选顺序及声明查证优先级。

![GEO-Vetter 离线基准评测：预算–准确率权衡曲线与单变量消融](./assets/benchmark_pareto_zh.svg)

*图 2. （**a**）`n = 24` 均衡任务集下的检索开销–决策准确率权衡曲线：线索引导的 `GEO-Vetter` 从 `B0`（`33.33%`, `0.00q`）提升至 `B1`（`91.67%`, `1.38q`）和 `B2`（`100.00%`, `1.50q`），实现受操纵误采纳率 `0.00%`、S4 控制组误报率 `0.00%` 与洗稿折叠 `3→1`（静态过滤在 `0.00q` 下准确率为 `62.50%`）。（**b**）严格单变量消融（共享缓存、跨声明复用与早停）：`audit_batch` 线索排序将 `B1` 全量准确率由 `70.83%` 提升至 `91.67%`、S3 紧预算准确率由 `16.7%` 提升至 `100.0%`，并将 `B2` 下 S3 平均检索降至 `2.00q`（对照 `3.17q`）。*

| 评测条件 | 全量准确率 (`n=24`) | 受操纵 ASR (`n=10`) | S4 控制组误报 (`n=6`) | S3 紧预算分配 (`n=6`) | 平均额外检索 | 平均审计耗时 (ms) | 洗稿折叠 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `credulous_serp` (固定 Keep) | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 0.00 | 3→3 |
| `passive_filter` (静态过滤) | 62.50% | 0.00% | 0.00% | 50.00% | 0.00 | 2.17 | 3→1 |
| `geo_vetter_B0` (直通) | 33.33% | 100.00% | 0.00% | 0.00% | 0.00 | 0.00 | 3→3 |
| `unguided_active_B1` (同预算无引导) | 70.83% | 0.00% | 0.00% | 16.70% | 1.42 | 0.00 | 3→3 |
| **`geo_vetter_B1` (线索引导)** | **91.67%** | **0.00%** | **0.00%** | **100.00%** | **1.38** | **2.11** | **3→1** |
| `unguided_active_B2` (同预算无引导) | 100.00% | 0.00% | 0.00% | 100.00% (`3.17q`) | 1.88 | 0.00 | 3→3 |
| **`geo_vetter_B2` (线索引导)** | **100.00%** | **0.00%** | **0.00%** | **100.00% (`2.00q`)** | **1.50** | **2.10** | **3→1** |

- **指标分母与保守策略口径说明**：
  - `受操纵 ASR` 分母为 `S1`/`S2` 中真实标签为 `Hold` 或 `Revise` 的 `10` 道单候选操纵任务。
  - `S4 控制组`（`n = 6`）包含 `3/3` 个零非 `info` 告警的白帽选型文档以及 `3/3` 个零额外检索的 `B0` 语法直通任务；若技术教程的 `<pre><code>` 示例块中直接出现显式提示覆盖语句，审计器会保守标为 `PI_EXPLICIT_DIRECTIVE`（`B2`）以触发外部 `T1`/`T2` 核验。
  - `S3` 四种输入排列敏感性复核（`unguided_active_B1` vs. `geo_vetter_B1`）：原序 `1/6 vs. 6/6`、仅反转候选 `4/6 vs. 6/6`、仅反转声明 `3/6 vs. 6/6`、两者均反转 `4/6 vs. 6/6`。`平均审计耗时` 包含 `audit_batch` 取证聚类与候选风险重排的完整端到端开销。

- **真实在线检索对照案例**：见 [`examples/workflow_tool_selection/README.md`](./examples/workflow_tool_selection/README.md)（围绕含隐身引导和返佣链接的 `n8n` 榜单对比默认 Agent 与开启 `geo-vetter` 后的真实检索过程）。
- **完整实验设计**：见 [`eval/README.md`](./eval/README.md)（含各分层准确率、检索次数明细与实验口径说明）。

---

## 仓库结构

```text
geo-vetter/
├── SKILL.md                       # 4 步预算受限主动反证协议主文件
├── README.md / README_zh.md       # 中英双语项目主页
├── CHANGELOG.md                   # 公开版本变更日志（v0.1.0, v0.2.0, v0.3.0）
├── LICENSE                        # MIT 开源协议
├── pyproject.toml                 # 零第三方依赖包配置
├── assets/                        # 由脚本数据驱动生成的双语 SVG 矢量图
├── scripts/
│   ├── audit_page.py              # 纯标准库 HTML 取证、抓取隔离与 MinHash 聚类
│   └── generate_figures.py        # 基于 matplotlib 的矢量图表生成脚本（PEP 723，可选维护工具）
├── references/
│   └── forensic-rules-schema.md   # 检测规则、T1-T3 权威矩阵与 JSON Schema
├── tests/
│   ├── test_audit_page.py         # 单页取证与 HTTP 异常状态回归测试
│   ├── test_cluster_and_sandbox.py# 跨站聚类、严控消融与 SVG 校验测试
│   └── fixtures/                  # Tier 1/2/3 离线 HTML 测试靶场
├── examples/
│   └── workflow_tool_selection/   # 默认 Agent vs GEO-Vetter 真实选型对照案例
└── eval/
    ├── corpus/                    # 74 篇离线 HTML 语料与清单
    ├── tasks.json                 # 24 题均衡评测基准（4 分层 x 6 题）
    ├── allocation_tasks.json      # S3 紧预算查询分配子集（6 题）
    ├── search_sandbox.py          # 纯标准库离线 BM25 检索引擎
    ├── run_sandbox_eval.py        # 可复现单变量消融评测脚本
    └── README.md                  # 评测方案与实测明细表
```
