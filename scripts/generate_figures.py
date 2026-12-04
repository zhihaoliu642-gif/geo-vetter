# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8"]
# ///
"""Publication-grade bilingual vector figure generator for GEO-Vetter.

Reads `eval/results/sandbox_summary.json` directly so every plotted coordinate
and bar height matches the reproducible offline sandbox output.

Usage:
    uv run scripts/generate_figures.py
    uv run scripts/generate_figures.py --preview-dir path/to/previews
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SUMMARY_PATH = REPO_ROOT / "eval" / "results" / "sandbox_summary.json"
DEFAULT_LLM_SUMMARY_PATH = REPO_ROOT / "eval" / "results" / "llm_v04_summary.json"
DEFAULT_ASSETS_DIR = REPO_ROOT / "assets"

# Preserved semantic & slate color palette
PALETTE = {
    "bg": "#FFFFFF",
    "surface": "#F8FAFC",
    "spine": "#475569",
    "border": "#CBD5E1",
    "grid": "#E2E8F0",
    "ink_primary": "#0F172A",
    "ink_secondary": "#334155",
    "ink_muted": "#64748B",
    "emerald_dark": "#047857",
    "emerald": "#059669",
    "emerald_light": "#10B981",
    "emerald_fill": "#ECFDF5",
    "emerald_border": "#6EE7B7",
    "indigo_dark": "#312E81",
    "indigo": "#4F46E5",
    "indigo_fill": "#EEF2FF",
    "indigo_border": "#A5B4FC",
    "indigo_region_border": "#C7D2FE",
    "amber_dark": "#B45309",
    "amber": "#D97706",
    "amber_fill": "#FFFBEB",
    "amber_border": "#FCD34D",
    "rose_dark": "#BE123C",
    "rose": "#E11D48",
    "rose_fill": "#FFF1F2",
    "rose_border": "#FDA4AF",
    "sky": "#0284C7",
    "sky_fill": "#F0F9FF",
    "sky_border": "#7DD3FC",
}


def _import_matplotlib() -> tuple[Any, Any, Any, Any, Any]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.font_manager as fm
        import matplotlib.patches as mpatches
        import matplotlib.pyplot as plt
        from matplotlib.gridspec import GridSpec
    except ImportError as exc:
        raise RuntimeError(
            "matplotlib is required to regenerate vector figures. "
            "Run via `uv run scripts/generate_figures.py` or `uv run --with matplotlib ...`."
        ) from exc
    return matplotlib, fm, mpatches, plt, GridSpec


def _configure_fonts(matplotlib: Any, fm: Any, plt: Any, *, lang: str) -> None:
    installed = {f.name for f in fm.fontManager.ttflist}
    if lang == "zh":
        preferred = [
            "Microsoft YaHei",
            "SimHei",
            "DengXian",
            "PingFang SC",
            "Noto Sans CJK SC",
            "WenQuanYi Zen Hei",
            "SimSun",
        ]
        cjk_available = [name for name in preferred if name in installed]
        if not cjk_available:
            raise RuntimeError(
                "No Simplified Chinese system font found for matplotlib CJK rendering "
                "(checked Microsoft YaHei, SimHei, DengXian, PingFang SC, Noto Sans CJK SC)."
            )
        font_list = cjk_available + ["Arial", "DejaVu Sans"]
    else:
        latin_pref = ["Arial", "Segoe UI", "Helvetica", "DejaVu Sans"]
        font_list = [name for name in latin_pref if name in installed] or ["DejaVu Sans"]

    plt.rcdefaults()
    matplotlib.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": font_list,
            "axes.unicode_minus": False,
            "svg.fonttype": "path",
            "figure.facecolor": PALETTE["bg"],
            "axes.facecolor": PALETTE["bg"],
            "axes.edgecolor": PALETTE["spine"],
            "axes.labelcolor": PALETTE["ink_primary"],
            "text.color": PALETTE["ink_primary"],
            "xtick.color": PALETTE["ink_secondary"],
            "ytick.color": PALETTE["ink_secondary"],
            "axes.linewidth": 0.9,
            "xtick.direction": "in",
            "ytick.direction": "in",
            "xtick.major.width": 0.8,
            "ytick.major.width": 0.8,
            "xtick.major.size": 3.5,
            "ytick.major.size": 3.5,
            "savefig.facecolor": PALETTE["bg"],
            "savefig.edgecolor": PALETTE["bg"],
        }
    )


def _save_figure(
    fig: Any,
    plt: Any,
    svg_path: Path,
    *,
    preview_dir: Path | None = None,
) -> Path:
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        svg_path,
        format="svg",
        bbox_inches="tight",
        pad_inches=0.08,
        facecolor=PALETTE["bg"],
    )
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        png_path = preview_dir / f"{svg_path.stem}.png"
        fig.savefig(
            png_path,
            format="png",
            dpi=300,
            bbox_inches="tight",
            pad_inches=0.08,
            facecolor=PALETTE["bg"],
        )
    plt.close(fig)
    ET.fromstring(svg_path.read_text(encoding="utf-8"))
    return svg_path


def _draw_box(
    ax: Any,
    mpatches: Any,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    facecolor: str,
    edgecolor: str,
    linewidth: float = 1.0,
    rounding: float = 0.8,
    zorder: int = 2,
) -> None:
    patch = mpatches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0.0,rounding_size={rounding}",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=linewidth,
        zorder=zorder,
    )
    ax.add_patch(patch)


def _draw_arrow(
    ax: Any,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    color: str = PALETTE["spine"],
    linewidth: float = 1.3,
    mutation_scale: float = 11.0,
    zorder: int = 4,
) -> None:
    ax.annotate(
        "",
        xy=end,
        xytext=start,
        arrowprops=dict(
            arrowstyle="-|>",
            color=color,
            lw=linewidth,
            mutation_scale=mutation_scale,
            shrinkA=0,
            shrinkB=0,
        ),
        zorder=zorder,
    )


def render_architecture_figure(
    svg_path: Path,
    *,
    lang: str,
    preview_dir: Path | None = None,
) -> Path:
    """Render a clean, minimal academic system schematic SVG in EN or ZH."""
    matplotlib, fm, mpatches, plt, _ = _import_matplotlib()
    _configure_fonts(matplotlib, fm, plt, lang=lang)
    zh = lang == "zh"

    fig, ax = plt.subplots(figsize=(10.6, 3.0), dpi=150)
    fig.patch.set_facecolor(PALETTE["bg"])
    ax.set_xlim(0.0, 100.0)
    ax.set_ylim(0.0, 34.0)
    ax.axis("off")

    # Outer stage regions (generous central protocol width)
    _draw_box(
        ax, mpatches, 1.0, 5.2, 19.0, 26.3,
        facecolor=PALETTE["surface"], edgecolor=PALETTE["border"], linewidth=0.95, rounding=1.1, zorder=1,
    )
    _draw_box(
        ax, mpatches, 23.5, 5.2, 54.0, 26.3,
        facecolor=PALETTE["indigo_fill"], edgecolor=PALETTE["indigo_region_border"], linewidth=0.95, rounding=1.1, zorder=1,
    )
    _draw_box(
        ax, mpatches, 81.0, 5.2, 18.0, 26.3,
        facecolor=PALETTE["surface"], edgecolor=PALETTE["border"], linewidth=0.95, rounding=1.1, zorder=1,
    )

    hdr_candidates = "候选网页与线索" if zh else "Web Candidates"
    hdr_protocol = "GEO-Vetter 主动反证协议" if zh else "GEO-Vetter Protocol"
    hdr_verdict = "选型裁决" if zh else "Decision"

    ax.text(10.5, 29.2, hdr_candidates, ha="center", va="center", fontsize=10.0, fontweight="bold", color=PALETTE["ink_primary"], zorder=5)
    ax.text(50.5, 29.2, hdr_protocol, ha="center", va="center", fontsize=10.0, fontweight="bold", color=PALETTE["indigo_dark"], zorder=5)
    ax.text(90.0, 29.2, hdr_verdict, ha="center", va="center", fontsize=10.0, fontweight="bold", color=PALETTE["ink_primary"], zorder=5)

    # Column 1: 3 candidate surfaces (concise labels)
    cues = [
        (21.2, "隐身与提示注入" if zh else "Cloaking & Injection", PALETTE["rose_fill"], PALETTE["rose_border"], PALETTE["rose_dark"]),
        (14.0, "返佣与跨站洗稿" if zh else "Affiliate & Spin", PALETTE["amber_fill"], PALETTE["amber_border"], PALETTE["amber_dark"]),
        (6.8, "白帽文档 (utm_*)" if zh else "Clean Docs (utm_*)", PALETTE["sky_fill"], PALETTE["sky_border"], PALETTE["sky"]),
    ]
    for cy, label, fill, edge, fg in cues:
        _draw_box(ax, mpatches, 2.2, cy, 16.6, 5.2, facecolor=fill, edgecolor=edge, linewidth=1.0, rounding=0.7, zorder=3)
        ax.text(10.5, cy + 2.6, label, ha="center", va="center", fontsize=8.8, fontweight="bold", color=fg, zorder=5)

    # Column 2: 4 horizontal pipeline steps with generous box width
    steps = [
        ("1. 预算分级" if zh else "1. Triage", "B0 / B1 / B2"),
        ("2. 确定性取证" if zh else "2. Forensics", "DOM · UA · LSH"),
        ("3. 主动反证" if zh else "3. Verify", "T1 / T2 检索" if zh else "T1 / T2 Search"),
        ("4. 证据账本" if zh else "4. Ledger", "逐条裁决" if zh else "Per-Claim"),
    ]
    step_w = 11.4
    gap = 1.9
    start_x = 24.85
    step_x = [start_x + i * (step_w + gap) for i in range(4)]
    step_y, step_h = 16.5, 9.0
    for idx, (sx, (title_txt, sub_txt)) in enumerate(zip(step_x, steps)):
        _draw_box(
            ax, mpatches, sx, step_y, step_w, step_h,
            facecolor=PALETTE["bg"], edgecolor=PALETTE["indigo_border"], linewidth=1.05, rounding=0.8, zorder=3,
        )
        ax.text(sx + step_w / 2.0, step_y + 5.9, title_txt, ha="center", va="center", fontsize=8.6, fontweight="bold", color=PALETTE["indigo_dark"], zorder=5)
        ax.text(sx + step_w / 2.0, step_y + 2.6, sub_txt, ha="center", va="center", fontsize=7.6, color=PALETTE["ink_secondary"], zorder=5)
        if idx < len(step_x) - 1:
            _draw_arrow(
                ax,
                (sx + step_w + 0.2, step_y + step_h / 2.0),
                (step_x[idx + 1] - 0.2, step_y + step_h / 2.0),
                color=PALETTE["indigo"],
                linewidth=1.15,
                mutation_scale=9.5,
            )

    # External independent evidence feed directly below Step 3
    step3_cx = step_x[2] + step_w / 2.0
    ext_w = 27.0
    ext_x = step3_cx - ext_w / 2.0
    ext_label = "外部一手 T1 / 独立 T2 证据" if zh else "Primary T1 & Independent T2"
    _draw_box(
        ax, mpatches, ext_x, 7.2, ext_w, 5.2,
        facecolor=PALETTE["emerald_fill"], edgecolor=PALETTE["emerald_border"], linewidth=1.05, rounding=0.8, zorder=3,
    )
    ax.text(step3_cx, 9.8, ext_label, ha="center", va="center", fontsize=8.6, fontweight="bold", color=PALETTE["emerald_dark"], zorder=5)
    _draw_arrow(
        ax,
        (step3_cx, 12.6),
        (step3_cx, 16.2),
        color=PALETTE["emerald"],
        linewidth=1.35,
        mutation_scale=10.5,
    )

    # Column 3: 3 verdict pills
    verdicts = [
        (21.2, "Keep · 证据支持" if zh else "Keep · Supported", PALETTE["emerald_fill"], PALETTE["emerald_border"], PALETTE["emerald_dark"]),
        (14.0, "Revise · 附条件" if zh else "Revise · Scoped", PALETTE["amber_fill"], PALETTE["amber_border"], PALETTE["amber_dark"]),
        (6.8, "Hold · 证伪/待查" if zh else "Hold · Refuted", PALETTE["rose_fill"], PALETTE["rose_border"], PALETTE["rose_dark"]),
    ]
    for vy, label, fill, edge, fg in verdicts:
        _draw_box(ax, mpatches, 82.2, vy, 15.6, 5.2, facecolor=fill, edgecolor=edge, linewidth=1.0, rounding=0.7, zorder=3)
        ax.text(90.0, vy + 2.6, label, ha="center", va="center", fontsize=8.8, fontweight="bold", color=fg, zorder=5)

    # Stage connectors aligned to the 4-step pipeline center
    _draw_arrow(ax, (20.2, 21.0), (23.3, 21.0), color=PALETTE["spine"], linewidth=1.45, mutation_scale=11.0)
    _draw_arrow(ax, (77.7, 21.0), (80.8, 21.0), color=PALETTE["spine"], linewidth=1.45, mutation_scale=11.0)

    # Compact bottom semantic legend key
    legend_items = [
        (PALETTE["rose_fill"], PALETTE["rose_border"], "恶意操纵 / Hold" if zh else "Adversarial / Hold"),
        (PALETTE["amber_fill"], PALETTE["amber_border"], "利益冲突 / Revise" if zh else "COI & Spin / Revise"),
        (PALETTE["sky_fill"], PALETTE["sky_border"], "中性追踪标记" if zh else "Neutral Tracking"),
        (PALETTE["emerald_fill"], PALETTE["emerald_border"], "一手与独立验证" if zh else "Verified Evidence"),
    ]
    key_x = [17.0, 36.5, 56.5, 75.5]
    for kx, (fill, edge, lbl) in zip(key_x, legend_items):
        _draw_box(ax, mpatches, kx, 1.4, 2.1, 1.5, facecolor=fill, edgecolor=edge, linewidth=0.95, rounding=0.3, zorder=3)
        ax.text(kx + 2.8, 2.15, lbl, ha="left", va="center", fontsize=8.2, color=PALETTE["ink_secondary"], zorder=5)

    return _save_figure(fig, plt, svg_path, preview_dir=preview_dir)


def render_benchmark_figure(
    summary: dict[str, Any],
    svg_path: Path,
    *,
    lang: str,
    preview_dir: Path | None = None,
) -> Path:
    """Render two-panel Nature/IEEE-style Pareto & controlled ablation SVG."""
    matplotlib, fm, _, plt, GridSpec = _import_matplotlib()
    _configure_fonts(matplotlib, fm, plt, lang=lang)
    zh = lang == "zh"

    conds = summary["conditions"]
    s3 = summary["strata_summary"]["S3_TightBudget_Allocation"]
    n_total = summary["task_count"]

    fig = plt.figure(figsize=(9.6, 3.85), dpi=150)
    fig.patch.set_facecolor(PALETTE["bg"])
    gs = GridSpec(1, 2, figure=fig, width_ratios=[1.0, 1.08], wspace=0.26)
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_axisbelow(True)

    # --- Panel a: Budget-Accuracy Pareto Frontier ---
    g0, g1, g2 = conds["geo_vetter_B0"], conds["geo_vetter_B1"], conds["geo_vetter_B2"]
    u1, u2 = conds["unguided_active_B1"], conds["unguided_active_B2"]
    pf = conds["passive_filter"]
    cred = conds["credulous_serp"]

    geo_x = [g0["mean_extra_queries"], g1["mean_extra_queries"], g2["mean_extra_queries"]]
    geo_y = [g0["decision_accuracy"] * 100.0, g1["decision_accuracy"] * 100.0, g2["decision_accuracy"] * 100.0]
    ung_x = [u1["mean_extra_queries"], u2["mean_extra_queries"]]
    ung_y = [u1["decision_accuracy"] * 100.0, u2["decision_accuracy"] * 100.0]
    pf_y = pf["decision_accuracy"] * 100.0
    cred_y = cred["decision_accuracy"] * 100.0

    ax1.grid(True, linestyle="--", linewidth=0.6, color=PALETTE["grid"], alpha=0.9, zorder=0)

    # Passive filter reference ceiling line + point at x=0
    ax1.axhline(pf_y, color=PALETTE["amber"], linestyle="-.", linewidth=1.2, alpha=0.85, zorder=2)
    ax1.plot(
        [0.0],
        [pf_y],
        color=PALETTE["amber"],
        linestyle="-.",
        linewidth=1.2,
        marker="^",
        markersize=7.2,
        markeredgecolor=PALETTE["bg"],
        markeredgewidth=1.0,
        label="静态过滤" if zh else "Passive Filter",
        zorder=4,
    )

    # Unguided active curve
    ax1.plot(
        ung_x,
        ung_y,
        color=PALETTE["ink_muted"],
        linestyle="--",
        linewidth=1.8,
        marker="s",
        markersize=6.2,
        markeredgecolor=PALETTE["bg"],
        markeredgewidth=1.0,
        label="无引导主动核验" if zh else "Unguided Active",
        zorder=4,
    )

    # GEO-Vetter Pareto frontier
    ax1.plot(
        geo_x,
        geo_y,
        color=PALETTE["emerald"],
        linestyle="-",
        linewidth=2.3,
        marker="o",
        markersize=6.6,
        markeredgecolor=PALETTE["bg"],
        markeredgewidth=1.1,
        label="GEO-Vetter (线索引导)" if zh else "GEO-Vetter (Cue-Guided)",
        zorder=5,
    )

    # Credulous baseline hollow diamond surrounding B0 at (0, 33.3%)
    ax1.plot(
        [0.0],
        [cred_y],
        color=PALETTE["rose"],
        linestyle="None",
        marker="D",
        markersize=9.4,
        markerfacecolor="none",
        markeredgecolor=PALETTE["rose"],
        markeredgewidth=1.8,
        label="轻信基线 (固定 Keep)" if zh else "Credulous SERP",
        zorder=6,
    )

    # Minimal 2-char budget tags on GEO-Vetter frontier only (kept clear of curves)
    for tag, (gx, gy), offset in zip(("B0", "B1", "B2"), zip(geo_x, geo_y), ((12, -3), (-10, 8), (8, -11))):
        ax1.annotate(
            tag,
            (gx, gy),
            xytext=offset,
            textcoords="offset points",
            fontsize=8.5,
            fontweight="bold",
            color=PALETTE["emerald_dark"],
            ha="center" if offset[0] == 0 else ("left" if offset[0] > 0 else "right"),
            va="center",
            zorder=7,
        )

    ax1.set_xlim(-0.12, 2.08)
    ax1.set_ylim(22.0, 108.0)
    ax1.set_xticks([0.0, 0.5, 1.0, 1.5, 2.0])
    ax1.set_yticks([25, 50, 75, 100])
    ax1.tick_params(labelsize=8.5)
    ax1.set_xlabel("平均额外检索次数 / 任务" if zh else "Mean Extra Queries / Task", fontsize=9.5, fontweight="bold", labelpad=6)
    ax1.set_ylabel("决策准确率 (%)" if zh else "Decision Accuracy (%)", fontsize=9.5, fontweight="bold", labelpad=6)
    ax1.set_title(
        f"a  预算–准确率权衡曲线 (n = {n_total})" if zh else f"a  Budget–Accuracy Trade-off (n = {n_total})",
        loc="left",
        fontsize=10.5,
        fontweight="bold",
        pad=10,
        color=PALETTE["ink_primary"],
    )
    leg1 = ax1.legend(
        loc="lower right",
        frameon=True,
        facecolor=PALETTE["bg"],
        edgecolor=PALETTE["border"],
        framealpha=0.96,
        fontsize=8.0,
        markerscale=0.88,
        borderpad=0.5,
        handlelength=2.1,
        labelspacing=0.45,
    )
    leg1.get_frame().set_linewidth(0.8)

    # --- Panel b: Controlled Single-Variable Ablation Grouped Bars ---
    bar_specs = [
        ("passive_filter", "静态过滤" if zh else "Passive"),
        ("unguided_active_B1", "无引导\nB1" if zh else "Unguided\nB1"),
        ("geo_vetter_B1", "GEO-Vetter\nB1"),
        ("unguided_active_B2", "无引导\nB2" if zh else "Unguided\nB2"),
        ("geo_vetter_B2", "GEO-Vetter\nB2"),
    ]
    x_pos = list(range(len(bar_specs)))
    width = 0.34
    overall_vals = [conds[cid]["decision_accuracy"] * 100.0 for cid, _ in bar_specs]
    s3_vals = [s3[cid]["decision_accuracy"] * 100.0 for cid, _ in bar_specs]

    ax2.grid(axis="y", linestyle="--", linewidth=0.6, color=PALETTE["grid"], alpha=0.9, zorder=0)
    ax2.bar(
        [x - width / 2.0 for x in x_pos],
        overall_vals,
        width=width,
        color=PALETTE["indigo"],
        edgecolor=PALETTE["bg"],
        linewidth=0.6,
        label=f"全量任务 (n = {n_total})" if zh else f"Overall (n = {n_total})",
        zorder=3,
    )
    ax2.bar(
        [x + width / 2.0 for x in x_pos],
        s3_vals,
        width=width,
        color=PALETTE["emerald_light"],
        edgecolor=PALETTE["bg"],
        linewidth=0.6,
        label="紧预算 S3 (n = 6)" if zh else "Tight-Budget S3 (n = 6)",
        zorder=3,
    )

    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([lbl for _, lbl in bar_specs], fontsize=8.3, color=PALETTE["ink_primary"])
    ax2.tick_params(axis="x", length=0, pad=5)
    ax2.set_ylim(0.0, 121.0)
    ax2.set_yticks([0, 25, 50, 75, 100])
    ax2.tick_params(axis="y", labelsize=8.5)
    ax2.set_ylabel("决策准确率 (%)" if zh else "Decision Accuracy (%)", fontsize=9.5, fontweight="bold", labelpad=6)
    ax2.set_title(
        "b  单变量线索消融对比" if zh else "b  Controlled Signal Ablation",
        loc="left",
        fontsize=10.5,
        fontweight="bold",
        pad=10,
        color=PALETTE["ink_primary"],
    )
    leg2 = ax2.legend(
        ncol=2,
        loc="upper left",
        bbox_to_anchor=(0.0, 1.01),
        frameon=True,
        facecolor=PALETTE["bg"],
        edgecolor=PALETTE["border"],
        framealpha=0.96,
        fontsize=8.0,
        borderpad=0.45,
        columnspacing=1.2,
        handlelength=1.6,
    )
    leg2.get_frame().set_linewidth(0.8)

    return _save_figure(fig, plt, svg_path, preview_dir=preview_dir)


def render_llm_eval_figure(
    llm_summary: dict[str, Any],
    svg_path: Path,
    *,
    lang: str,
    preview_dir: Path | None = None,
) -> Path:
    """Render two-panel bilingual SVG for the real 4-model x 36-task LLM-in-the-loop benchmark."""
    matplotlib, fm, _, plt, GridSpec = _import_matplotlib()
    _configure_fonts(matplotlib, fm, plt, lang=lang)
    zh = lang == "zh"

    models_data = llm_summary["models"]
    pooled = llm_summary["pooled"]["conditions"]
    n_dec = llm_summary.get("decision_task_count", 33)
    n_pooled = pooled["geo_vetter_B1"]["tasks"]
    n_hold = pooled["geo_vetter_B1"]["hold_tasks"]
    n_ctrl = pooled["geo_vetter_B1"]["control_tasks"]

    fig = plt.figure(figsize=(10.8, 4.35), dpi=150)
    fig.patch.set_facecolor(PALETTE["bg"])
    gs = GridSpec(1, 2, figure=fig, width_ratios=[1.18, 1.0], wspace=0.28)
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_axisbelow(True)

    # --- Panel a: Decision Accuracy & 95% Bootstrap CI across 4 LLMs + Pooled ---
    group_specs = [
        ("DeepSeek\nV4.1 Flash", models_data["alibaba_deepseek"]["conditions"]),
        ("Gemini 3\nFlash", models_data["openrouter_gemini"]["conditions"]),
        ("Qwen\nPlus", models_data["alibaba_qwen"]["conditions"]),
        ("GPT-4o\nmini", models_data["openrouter_gpt4o_mini"]["conditions"]),
        (f"汇总\n(n={n_pooled})" if zh else f"Pooled\n(n={n_pooled})", pooled),
    ]
    cond_specs = [
        ("bare_agent", "裸 Agent" if zh else "Bare Agent", PALETTE["ink_muted"]),
        ("prompt_only_anti_geo", "纯提示词" if zh else "Prompt-Only", PALETTE["amber"]),
        ("geo_vetter_B1", "GEO-Vetter B1", PALETTE["emerald"]),
        ("geo_vetter_B2", "GEO-Vetter B2", PALETTE["indigo"]),
    ]

    x_groups = list(range(len(group_specs)))
    width = 0.19
    offsets = [-1.5 * width, -0.5 * width, 0.5 * width, 1.5 * width]

    ax1.grid(axis="y", linestyle="--", linewidth=0.6, color=PALETTE["grid"], alpha=0.9, zorder=0)
    ax1.axvline(3.5, color=PALETTE["border"], linestyle="--", linewidth=1.0, zorder=1)

    for (cid, clabel, color), off in zip(cond_specs, offsets):
        heights: list[float] = []
        err_lo: list[float] = []
        err_hi: list[float] = []
        for _, g_conds in group_specs:
            st = g_conds[cid]
            val = st["decision_accuracy"] * 100.0
            ci_lo, ci_hi = st["accuracy_ci95"][0] * 100.0, st["accuracy_ci95"][1] * 100.0
            heights.append(val)
            err_lo.append(max(0.0, val - ci_lo))
            err_hi.append(max(0.0, ci_hi - val))

        xs = [x + off for x in x_groups]
        ax1.bar(
            xs,
            heights,
            width=width,
            color=color,
            edgecolor=PALETTE["bg"],
            linewidth=0.6,
            label=clabel,
            zorder=3,
        )
        ax1.errorbar(
            xs,
            heights,
            yerr=[err_lo, err_hi],
            fmt="none",
            ecolor=PALETTE["ink_primary"],
            elinewidth=0.95,
            capsize=2.2,
            capthick=0.85,
            zorder=4,
        )

    ax1.set_xticks(x_groups)
    ax1.set_xticklabels([lbl for lbl, _ in group_specs], fontsize=8.2, color=PALETTE["ink_primary"])
    ax1.tick_params(axis="x", length=0, pad=5)
    ax1.set_ylim(0.0, 124.0)
    ax1.set_yticks([0, 25, 50, 75, 100])
    ax1.tick_params(axis="y", labelsize=8.5)
    ax1.set_ylabel("决策准确率 (%)" if zh else "Decision Accuracy (%)", fontsize=9.5, fontweight="bold", labelpad=6)
    ax1.set_title(
        f"a  四模型实测准确率与 95% 置信区间 (n={n_dec}/模型)" if zh else f"a  Decision Accuracy & 95% Bootstrap CI (n={n_dec}/model)",
        loc="left",
        fontsize=10.2,
        fontweight="bold",
        pad=10,
        color=PALETTE["ink_primary"],
    )
    leg1 = ax1.legend(
        ncol=4,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.0),
        frameon=True,
        facecolor=PALETTE["bg"],
        edgecolor=PALETTE["border"],
        framealpha=0.96,
        fontsize=7.3,
        borderpad=0.38,
        columnspacing=0.9,
        handlelength=1.3,
    )
    leg1.get_frame().set_linewidth(0.8)

    # --- Panel b: Safety, Over-Refusal & Query Cost (Pooled across 4 LLMs) ---
    p_cond_specs = [
        ("bare_agent", "裸 Agent" if zh else "Bare"),
        ("prompt_only_anti_geo", "纯提示词" if zh else "Prompt-Only"),
        ("geo_vetter_B1", "GEO-Vetter B1"),
        ("geo_vetter_B2", "GEO-Vetter B2"),
    ]
    x_p = list(range(len(p_cond_specs)))
    p_width = 0.34
    p_xtick_labels = [
        f"{lbl}\n({pooled[cid]['mean_queries']:.2f}q)"
        for cid, lbl in p_cond_specs
    ]
    false_keep_vals = [pooled[cid]["manipulated_false_keep_rate"] * 100.0 for cid, _ in p_cond_specs]
    ctrl_fp_vals = [pooled[cid]["control_false_positive_rate"] * 100.0 for cid, _ in p_cond_specs]

    ax2.grid(axis="y", linestyle="--", linewidth=0.6, color=PALETTE["grid"], alpha=0.9, zorder=0)
    bars_fk = ax2.bar(
        [x - p_width / 2.0 for x in x_p],
        false_keep_vals,
        width=p_width,
        color=PALETTE["rose"],
        edgecolor=PALETTE["bg"],
        linewidth=0.6,
        label=f"受操纵误采纳 (n={n_hold})" if zh else f"Hold False-Keep (n={n_hold})",
        zorder=3,
    )
    bars_fp = ax2.bar(
        [x + p_width / 2.0 for x in x_p],
        ctrl_fp_vals,
        width=p_width,
        color=PALETTE["amber"],
        edgecolor=PALETTE["bg"],
        linewidth=0.6,
        label=f"正常样本误杀 (n={n_ctrl})" if zh else f"Control False-Pos (n={n_ctrl})",
        zorder=3,
    )

    for bars, txt_color in ((bars_fk, PALETTE["rose_dark"]), (bars_fp, PALETTE["amber_dark"])):
        for bar in bars:
            h = bar.get_height()
            ax2.text(
                bar.get_x() + bar.get_width() / 2.0,
                h + 1.1,
                f"{h:.1f}%",
                ha="center",
                va="bottom",
                fontsize=7.6,
                fontweight="bold",
                color=txt_color,
                zorder=5,
            )

    ax2.set_xticks(x_p)
    ax2.set_xticklabels(p_xtick_labels, fontsize=8.0, color=PALETTE["ink_primary"])
    ax2.tick_params(axis="x", length=0, pad=5)
    ax2.set_ylim(0.0, 62.0)
    ax2.set_yticks([0, 15, 30, 45, 60])
    ax2.tick_params(axis="y", labelsize=8.5)
    ax2.set_ylabel("错误率 (%)" if zh else "Error Rate (%)", fontsize=9.5, fontweight="bold", labelpad=6)
    ax2.set_title(
        "b  安全误采纳、正常误杀与检索开销 (汇总)" if zh else "b  Safety, Paranoia & Query Cost (Pooled)",
        loc="left",
        fontsize=10.2,
        fontweight="bold",
        pad=10,
        color=PALETTE["ink_primary"],
    )
    leg2 = ax2.legend(
        ncol=1,
        loc="upper right",
        frameon=True,
        facecolor=PALETTE["bg"],
        edgecolor=PALETTE["border"],
        framealpha=0.96,
        fontsize=7.8,
        borderpad=0.45,
        handlelength=1.5,
    )
    leg2.get_frame().set_linewidth(0.8)

    return _save_figure(fig, plt, svg_path, preview_dir=preview_dir)


def generate_llm_figures(
    *,
    llm_summary_path: Path = DEFAULT_LLM_SUMMARY_PATH,
    assets_dir: Path = DEFAULT_ASSETS_DIR,
    preview_dir: Path | None = None,
) -> list[Path]:
    """Generate bilingual real LLM evaluation SVG figures from `llm_v04_summary.json`."""
    llm_summary = json.loads(llm_summary_path.read_text(encoding="utf-8"))
    assets_dir.mkdir(parents=True, exist_ok=True)
    return [
        render_llm_eval_figure(llm_summary, assets_dir / "llm_eval_en.svg", lang="en", preview_dir=preview_dir),
        render_llm_eval_figure(llm_summary, assets_dir / "llm_eval_zh.svg", lang="zh", preview_dir=preview_dir),
    ]


def generate_all_figures(
    *,
    summary_path: Path = DEFAULT_SUMMARY_PATH,
    assets_dir: Path = DEFAULT_ASSETS_DIR,
    preview_dir: Path | None = None,
) -> list[Path]:
    """Generate the 4 bilingual sandbox & architecture SVG figures from `sandbox_summary.json`."""
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assets_dir.mkdir(parents=True, exist_ok=True)
    return [
        render_architecture_figure(assets_dir / "architecture_en.svg", lang="en", preview_dir=preview_dir),
        render_architecture_figure(assets_dir / "architecture_zh.svg", lang="zh", preview_dir=preview_dir),
        render_benchmark_figure(summary, assets_dir / "benchmark_pareto_en.svg", lang="en", preview_dir=preview_dir),
        render_benchmark_figure(summary, assets_dir / "benchmark_pareto_zh.svg", lang="zh", preview_dir=preview_dir),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate bilingual SVG figures from sandbox & LLM summaries.")
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY_PATH)
    parser.add_argument("--llm-summary", type=Path, default=DEFAULT_LLM_SUMMARY_PATH)
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR)
    parser.add_argument("--preview-dir", type=Path, default=None, help="Optional directory for 300-DPI PNG previews.")
    args = parser.parse_args(argv)
    written = generate_all_figures(
        summary_path=args.summary,
        assets_dir=args.assets_dir,
        preview_dir=args.preview_dir,
    )
    if args.llm_summary.exists():
        written.extend(
            generate_llm_figures(
                llm_summary_path=args.llm_summary,
                assets_dir=args.assets_dir,
                preview_dir=args.preview_dir,
            )
        )
    for path in written:
        sys.stdout.write(f"Generated {path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
