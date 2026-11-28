#!/usr/bin/env python3
"""Compact IEEE comparison figures from official det_sweep_* files only.

Means are over five seeds; error bars are the sample standard deviation.
No values are invented. Hold-and-wait (zcu) pickup and loans match
rail_capacity on this extract.
"""
from __future__ import annotations

import csv
import json
import math
import statistics as st
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = ROOT / "paper" / "figs"

# Simple markers only: filled/open circles, triangles, stars, squares.
POLICIES = [
    ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", 1.6, True),
    ("no_lending", "Myopic, no lending", "s", "--", "#4a4a4a", 1.3, False),
    ("lookahead_no_lending", "Look-ahead ablation", "^", "-.", "#1f4e79", 1.3, True),
    ("lend_lookahead", "Rigid-return LaCNL", "*", "-", "#9c2a2a", 1.7, True),
]

# Travel-mode series used in difference / operations panels.
MODES = [
    ("static", "Static", "o", "-", "#9c2a2a", True),
    ("rail_capacity", "Rail capacity", "s", "--", "#1f4e79", False),
]


def _style():
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "Nimbus Roman", "Times", "DejaVu Serif"],
            "font.size": 6.6,
            "axes.labelsize": 6.6,
            "axes.titlesize": 6.6,
            "xtick.labelsize": 6.0,
            "ytick.labelsize": 6.0,
            "legend.fontsize": 5.9,
            "axes.linewidth": 0.6,
            "lines.linewidth": 0.9,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.unicode_minus": False,
        }
    )



def _marker_kw(marker, color, filled, markersize=5.0):
    kw = dict(marker=marker, markersize=markersize, color=color, markeredgewidth=0.65)
    if filled:
        kw["markerfacecolor"] = color
        kw["markeredgecolor"] = color
    else:
        kw["markerfacecolor"] = "none"
        kw["markeredgecolor"] = color
    return kw


def load_summary(path: Path):
    by = defaultdict(lambda: defaultdict(dict))
    with path.open(newline="", encoding="utf-8") as f:
        for rec in csv.DictReader(f, delimiter="\t"):
            mode = rec["travel_mode"]
            pol = rec["policy"]
            rate = float(rec["rate_per_min"])
            by[mode][pol][rate] = rec
    return by


def load_raw(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def index_raw(raw):
    idx = defaultdict(dict)
    for r in raw:
        idx[(r["travel_mode"], float(r["rate_per_min"]), int(r["seed"]))][r["policy"]] = r
    return idx


def series_from_raw_rows(rows, policy, mode, field, rates):
    """Five-seed mean and sample std from a raw-run list (e.g. review_r6)."""
    mu, sd = [], []
    for rate in rates:
        xs = [
            float(r[field])
            for r in rows
            if r["policy"] == policy
            and r["travel_mode"] == mode
            and float(r["rate_per_min"]) == float(rate)
        ]
        mu.append(sum(xs) / len(xs))
        sd.append(st.stdev(xs) if len(xs) > 1 else 0.0)
    return np.array(mu), np.array(sd)


def series_summary(by_pol, policy, field_mean, field_std, rates):
    mu, sd = [], []
    for r in rates:
        rec = by_pol[policy][r]
        mu.append(float(rec[field_mean]))
        sd.append(float(rec[field_std]))
    return np.array(mu), np.array(sd)


def paired_from_raw(idx, mode, fn):
    rates = [4.0, 6.0, 8.0, 10.0, 12.0]
    mus, sds = [], []
    for rate in rates:
        xs = []
        for seed in (1, 2, 3, 4, 5):
            d = idx[(mode, rate, seed)]
            xs.append(fn(d))
        mus.append(sum(xs) / len(xs))
        sds.append(st.stdev(xs) if len(xs) > 1 else 0.0)
    return np.array(rates), np.array(mus), np.array(sds)


def _axis_plain(ax):
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)


def _err(ax, rates, mu, sd, **kw):
    kw = dict(kw)
    markersize = kw.pop("markersize", 4.2)
    ax.errorbar(
        rates,
        mu,
        yerr=sd,
        markersize=markersize,
        capsize=2.0,
        capthick=0.65,
        elinewidth=0.65,
        **kw,
    )


# Policies in Fig. 3(a)--(b): NIV and historical rigid from det_sweep_*;
# matched rigid and demand-driven from review_r6_*.
CONGESTION_AB = [
    ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", 0.95, True, "det"),
    ("lend_lookahead", "Historical rigid", "*", "-", "#9c2a2a", 1.00, True, "det"),
    ("lend_demand_rigid", "Matched rigid", "s", "--", "#4a4a4a", 0.90, False, "review"),
    ("lend_demand", "Demand-driven LaCNL", "^", "-.", "#1f4e79", 0.90, True, "review"),
]


# Compact Fig. 3: final-algorithm comparison under static vs rail-capacity.
CONGESTION_FINAL = [
    ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", 0.95, True, "det"),
    ("lend_demand_rigid", "Matched rigid", "s", "--", "#4a4a4a", 0.90, False, "review"),
    ("lend_demand", "Demand-driven", "^", "-.", "#1f4e79", 0.90, True, "review"),
    ("lend_demand_nf", "DD-NF", "D", ":", "#7a4e00", 0.90, True, "review"),
]


def fig_policy_views_compact(summary, review_rows, out_dir: Path):
    """Two-panel 30-OHT pickup: NIV, matched rigid, demand-driven, DD-NF."""
    rates = [4, 6, 8, 10, 12]
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.05), sharey=False)
    fig.subplots_adjust(left=0.18, right=0.98, top=0.86, bottom=0.10, hspace=0.42)
    for ax, mode, title in (
        (axes[0], "static", "(a) Static travel"),
        (axes[1], "rail_capacity", "(b) Rail-capacity simulation"),
    ):
        for key, label, marker, ls, color, lw, filled, src in CONGESTION_FINAL:
            if src == "det":
                mu, sd = series_summary(
                    summary[mode], key, "mean_pickup_s_mean", "mean_pickup_s_std", rates
                )
            else:
                mu, sd = series_from_raw_rows(
                    review_rows, key, mode, "mean_pickup_s", rates
                )
            ax.errorbar(
                rates, mu, yerr=sd, linestyle=ls, linewidth=lw,
                capsize=1.6, capthick=0.45, elinewidth=0.45,
                zorder=3 if key in ("lend_demand", "nearest_idle", "lend_demand_nf") else 2,
                **_marker_kw(marker, color, filled, markersize=3.6 if marker == "D" else 3.3),
            )
        ax.set_title(title, loc="left", pad=2, fontweight="bold")
        ax.set_xlabel("Request rate (req/min)")
        ax.set_xticks(rates)
        ax.set_xlim(3.4, 12.6)
        ax.set_ylim(bottom=0)
        _axis_plain(ax)
    axes[0].set_ylabel("Mean pickup (s)")
    handles, labels = [], []
    for key, label, marker, ls, color, lw, filled, src in CONGESTION_FINAL:
        kw = _marker_kw(marker, color, filled, markersize=4.2)
        handles.append(Line2D([0], [0], linestyle=ls, linewidth=0.9, **kw))
        labels.append(label)
    fig.legend(
        handles, labels, loc="upper center", ncol=2, frameon=False,
        bbox_to_anchor=(0.5, 1.05), columnspacing=1.0, handletextpad=0.35,
        fontsize=6.2, borderaxespad=0.0,
    )
    out = out_dir / "policy_views.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    return out


def fig_policy_views(summary, idx, out_dir: Path, review_rows=None):
    """30-OHT congestion views. (a)--(b) include demand-driven and matched rigid;
    (c)--(h) remain the historical rigid-return contrast from det_sweep_*."""
    rates = [4, 6, 8, 10, 12]
    from matplotlib.gridspec import GridSpec
    from matplotlib.lines import Line2D

    # Two legend classes in parallel, not one stacked global legend:
    # 4-policy legend immediately above (a)--(b); 2-mode legend above (c)--(d).
    fig = plt.figure(figsize=(7.16, 2.92))
    gs = GridSpec(
        3, 4, figure=fig,
        height_ratios=[0.22, 1.0, 1.0],
        hspace=0.92, wspace=0.38,
        left=0.055, right=0.995, top=0.98, bottom=0.14,
    )
    ax_leg_ab = fig.add_subplot(gs[0, 0:2])
    ax_leg_cd = fig.add_subplot(gs[0, 2:4])
    for _ax in (ax_leg_ab, ax_leg_cd):
        _ax.axis("off")
    axes = np.empty((2, 4), dtype=object)
    for i in range(2):
        for j in range(4):
            axes[i, j] = fig.add_subplot(gs[i + 1, j])

    # (a)(b) pickup: NIV, historical rigid, matched rigid, demand-driven.
    review_rows = review_rows or []
    for ax, mode, title in (
        (axes[0, 0], "static", "(a) Pickup, static travel"),
        (axes[0, 1], "rail_capacity", "(b) Pickup, rail-capacity sim."),
    ):
        for key, label, marker, ls, color, lw, filled, src in CONGESTION_AB:
            if src == "det":
                mu, sd = series_summary(
                    summary[mode], key, "mean_pickup_s_mean", "mean_pickup_s_std", rates
                )
            else:
                mu, sd = series_from_raw_rows(
                    review_rows, key, mode, "mean_pickup_s", rates
                )
            ax.errorbar(
                rates, mu, yerr=sd, linestyle=ls, linewidth=lw,
                capsize=1.6, capthick=0.45, elinewidth=0.45,
                zorder=3 if key in ("lend_demand", "nearest_idle") else 2,
                **_marker_kw(marker, color, filled, markersize=3.8 if marker == "*" else 3.3),
            )
        ax.set_title(title, loc="left", pad=2, fontweight="bold")
        ax.set_ylabel("Mean pickup (s)")
        ax.set_xticks(rates)
        ax.set_xlim(3.4, 12.6)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_minor_locator(MultipleLocator(50))
        _axis_plain(ax)

    # (c) LaCNL - ablation
    ax = axes[0, 2]
    for mode, lab, mk, ls, col, filled in MODES:
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lend_lookahead"]["mean_pickup_s"] - d["lookahead_no_lending"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, linestyle=ls, color=col, linewidth=0.9,
             **{k: v for k, v in _marker_kw(mk, col, filled, 3.4).items() if k != "color"})
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(c) LaCNL $-$ ablation", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    _axis_plain(ax)

    # (d) LaCNL - NIV
    ax = axes[0, 3]
    for mode, lab, mk, ls, col, filled in MODES:
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lend_lookahead"]["mean_pickup_s"] - d["nearest_idle"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, linestyle=ls, color=col, linewidth=0.9,
             **{k: v for k, v in _marker_kw(mk, col, filled, 3.4).items() if k != "color"})
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(d) LaCNL $-$ shared fleet (NIV)", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    _axis_plain(ax)

    # (e) ablation - myopic
    ax = axes[1, 0]
    for mode, lab, mk, ls, col, filled in MODES:
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lookahead_no_lending"]["mean_pickup_s"] - d["no_lending"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, linestyle=ls, color=col, linewidth=0.9,
             **{k: v for k, v in _marker_kw(mk, col, filled, 3.4).items() if k != "color"})
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(e) Ablation $-$ myopic", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    _axis_plain(ax)

    # (f) relative reduction from official table means (consistent with tab:pickup)
    ax = axes[1, 1]
    for mode, lab, mk, ls, col, filled in MODES:
        pct = []
        for r in rates:
            ab = float(summary[mode]["lookahead_no_lending"][r]["mean_pickup_s_mean"])
            ln = float(summary[mode]["lend_lookahead"][r]["mean_pickup_s_mean"])
            pct.append(100.0 * (ab - ln) / ab)
        ax.plot(
            rates, pct, linestyle=ls, linewidth=0.9,
            **_marker_kw(mk, col, filled, markersize=3.4),
        )
    ax.set_title("(f) Pickup reduction vs. ablation", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Relative reduction (\\%)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 40)
    _axis_plain(ax)

    # (g) loans
    ax = axes[1, 2]
    for mode, lab, mk, ls, col, filled in MODES:
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "loan_count")
        _err(ax, r, mu, sd, linestyle=ls, color=col, linewidth=0.9,
             **{k: v for k, v in _marker_kw(mk, col, filled, 3.4).items() if k != "color"})
    ax.set_title("(g) Mean LaCNL loans", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Loans")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    _axis_plain(ax)

    # (h) loan-overlap wait
    ax = axes[1, 3]
    for mode, lab, mk, ls, col, filled in MODES:
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "mean_loan_overlap_wait_s")
        _err(ax, r, mu, sd, linestyle=ls, color=col, linewidth=0.9,
             **{k: v for k, v in _marker_kw(mk, col, filled, 3.4).items() if k != "color"})
    ax.set_title("(h) Loan-overlap wait", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Mean wait (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    _axis_plain(ax)

    # Parallel legends: policies above (a)--(b); travel models above (c)--(d).
    pol_handles = []
    pol_labels = []
    for key, label, marker, ls, color, lw, filled, src in CONGESTION_AB:
        kw = _marker_kw(marker, color, filled, markersize=4.6 if marker == "*" else 4.0)
        pol_handles.append(Line2D([0], [0], linestyle=ls, linewidth=0.9, **kw))
        pol_labels.append(label)
    mode_handles = []
    mode_labels = []
    for mode, lab, mk, ls, col, filled in MODES:
        kw = _marker_kw(mk, col, filled, markersize=4.0)
        mode_handles.append(Line2D([0], [0], linestyle=ls, linewidth=0.9, **kw))
        mode_labels.append(lab)
    ax_leg_ab.legend(
        pol_handles, pol_labels, loc="center", ncol=2, frameon=False,
        columnspacing=1.15, handletextpad=0.35, fontsize=6.1,
        borderaxespad=0.0, labelspacing=0.35,
    )
    ax_leg_cd.legend(
        mode_handles, mode_labels, loc="center", ncol=2, frameon=False,
        columnspacing=1.4, handletextpad=0.35, fontsize=6.1,
        title="Travel model (c)--(h)", title_fontsize=6.0,
        borderaxespad=0.0,
    )
    out = out_dir / "policy_views_8panel.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    return out


def raw_metric(idx, mode, policy, field):
    rates = [4.0, 6.0, 8.0, 10.0, 12.0]
    mus, sds = [], []
    for rate in rates:
        xs = []
        for seed in (1, 2, 3, 4, 5):
            v = idx[(mode, rate, seed)][policy][field]
            if v is None or (isinstance(v, float) and math.isnan(v)):
                continue
            xs.append(v)
        mus.append(sum(xs) / len(xs))
        sds.append(st.stdev(xs) if len(xs) > 1 else 0.0)
    return np.array(rates), np.array(mus), np.array(sds)


def fig_ops_views(summary, idx, out_dir: Path):
    rates = [4, 6, 8, 10, 12]
    fig, axes = plt.subplots(2, 2, figsize=(7.16, 2.88))

    # (a) loans
    ax = axes[0, 0]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        mu, sd = series_summary(
            summary[mode], "lend_lookahead", "loan_count_mean", "loan_count_mean", rates
        )
        # std of loans is not in summary as a separate std column... loan_count_mean only.
        # use raw
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "loan_count")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    # zcu matches rail; do not draw a third coincident curve
    ax.set_title("(a) Mean loans per run", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Loans")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper right", fontsize=6.2)
    _axis_plain(ax)

    # (b) loan-overlap wait
    ax = axes[0, 1]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "mean_loan_overlap_wait_s")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.set_title("(b) Loan-overlap wait", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Mean wait (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper left", fontsize=6.2)
    _axis_plain(ax)

    # (c) rail-queue delay (lending; NIV also for context?)
    ax = axes[1, 0]
    for pol, lab, mk, ls, col in (
        ("lend_lookahead", "LaCNL", "D", "-", "#9c2a2a"),
        ("nearest_idle", "NIV", "o", "--", "#000000"),
        ("lookahead_no_lending", "Ablation", "^", "-.", "#1f4e79"),
    ):
        r, mu, sd = raw_metric(idx, "rail_capacity", pol, "mean_block_wait_s")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.3)
    ax.axhline(0.2, color="0.45", linewidth=0.5, linestyle=":")
    ax.set_title("(c) Mean rail-queue delay", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Mean delay (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 0.25)
    ax.legend(frameon=False, loc="upper left", fontsize=6.0, ncol=1)
    _axis_plain(ax)

    # (d) hold-while-wait under ZCU (rail is 0)
    ax = axes[1, 1]
    for pol, lab, mk, ls, col in (
        ("lend_lookahead", "LaCNL", "D", "-", "#9c2a2a"),
        ("nearest_idle", "NIV", "o", "--", "#000000"),
        ("lookahead_no_lending", "Ablation", "^", "-.", "#1f4e79"),
        ("no_lending", "Myopic", "s", ":", "#4a4a4a"),
    ):
        r, mu, sd = raw_metric(idx, "zcu", pol, "n_hold_while_wait")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.2)
    ax.set_title("(d) Hold-while-wait events (ZCU)", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Mean events per run")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper left", fontsize=6.0, ncol=2, columnspacing=0.8)
    _axis_plain(ax)

    fig.tight_layout(w_pad=0.55, h_pad=0.45)
    out = out_dir / "ops_views.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return out



def fig_full_views(out_dir: Path):
    """Official 500-OHT static 5-seed grid from full_reprobe.json only."""
    raw = json.loads((RES / "full_reprobe.json").read_text(encoding="utf-8"))
    rates = [20, 40, 60, 80, 100]
    policies = [
        ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", True),
        ("lend_lookahead", "Rigid-return LaCNL", "s", "--", "#4a4a4a", False),
        ("lend_demand", "Demand-driven LaCNL", "*", "-", "#9c2a2a", True),
    ]

    def per_seed(policy, rate, field):
        xs = [r[field] for r in raw if r["policy"] == policy and int(r["rate_per_min"]) == rate]
        assert len(xs) == 5, (policy, rate, len(xs))
        return xs

    fig, axes = plt.subplots(1, 3, figsize=(7.16, 1.62))

    # (a) mean pickup
    ax = axes[0]
    for key, lab, mk, ls, col, filled in policies:
        mu, sd = [], []
        for rate in rates:
            xs = per_seed(key, rate, "mean_pickup_s")
            mu.append(st.fmean(xs))
            sd.append(st.stdev(xs))
        _err(
            ax, rates, mu, sd, label=lab, linestyle=ls, linewidth=0.9, color=col,
            **{k: v for k, v in _marker_kw(mk, col, filled, 3.8 if mk == "*" else 3.3).items() if k != "color"},
        )
    ax.set_title("(a) Mean pickup", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(14, 106)
    ax.set_ylim(bottom=0)
    _axis_plain(ax)

    # (b) demand-driven residual to NIV only (zoomed; rigid-return gap is visible in (a))
    ax = axes[1]
    mu, sd = [], []
    for rate in rates:
        d = per_seed("lend_demand", rate, "mean_pickup_s")
        n = per_seed("nearest_idle", rate, "mean_pickup_s")
        diffs = [a - b for a, b in zip(d, n)]
        mu.append(st.fmean(diffs))
        sd.append(st.stdev(diffs))
    _err(
        ax, rates, mu, sd, linestyle="-", linewidth=0.9, color="#9c2a2a",
        **{k: v for k, v in _marker_kw("*", "#9c2a2a", True, 3.8).items() if k != "color"},
    )
    ax.axhline(0, color="0.35", linewidth=0.6)
    ax.set_title("(b) Demand-driven gap to NIV", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel(r"Paired $\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(14, 106)
    ax.set_ylim(-2.0, 7.0)
    _axis_plain(ax)

    # (c) unfinished totals over five seeds (matches Table I)
    ax = axes[2]
    width = 8.0
    series = [
        ("lend_lookahead", "Rigid-return LaCNL", "#4a4a4a"),
        ("lend_demand", "Demand-driven LaCNL", "#9c2a2a"),
    ]
    # Only 80 and 100 have non-zero unfinished under rigid return; 20-60 are 0.
    bar_rates = [80, 100]
    x0 = {80: 80, 100: 100}
    for i, (key, lab, col) in enumerate(series):
        totals = []
        for rate in bar_rates:
            totals.append(sum(per_seed(key, rate, "n_unfinished_in_window")))
        xs = [x0[r] + (i - 0.5) * width for r in bar_rates]
        ax.bar(xs, totals, width=width, label=lab, color=col, edgecolor="black", linewidth=0.4)
        for x, v in zip(xs, totals):
            ax.text(x, v + 40, str(int(v)), ha="center", va="bottom", fontsize=6.0)
    ax.set_title("(c) Unfinished jobs (five-seed total)", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Unfinished jobs")
    ax.set_xticks(bar_rates)
    ax.set_xlim(68, 112)
    ax.set_ylim(0, 1900)
    _axis_plain(ax)

    # One shared legend for (a)--(c)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    handles, labels = [], []
    for key, lab, mk, ls, col, filled in policies:
        kw = _marker_kw(mk, col, filled, markersize=4.6 if mk == "*" else 4.0)
        handles.append(Line2D([0], [0], linestyle=ls, linewidth=0.9, **kw))
        labels.append(lab)
    # (b) uses the same two LaCNL styles vs NIV, already in the policy legend
    fig.legend(
        handles, labels, loc="upper center", ncol=3, frameon=False,
        bbox_to_anchor=(0.5, 1.12), columnspacing=1.2, handletextpad=0.35,
        fontsize=6.4,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.88), w_pad=0.55, h_pad=0.25)
    out = out_dir / "full_views.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    return out


def fig_policy_views_ab(summary, review_rows, out_dir: Path):
    """Compact Fig. 3: only the four-policy congestion panels (a)--(b)."""
    from matplotlib.lines import Line2D
    rates = [4, 6, 8, 10, 12]
    fig, axes = plt.subplots(1, 2, figsize=(3.45, 1.48), sharey=True)
    fig.subplots_adjust(left=0.16, right=0.99, top=0.62, bottom=0.28, wspace=0.18)
    for ax, mode, title in (
        (axes[0], "static", "(a) Static travel"),
        (axes[1], "rail_capacity", "(b) Rail-capacity sim."),
    ):
        for key, label, marker, ls, color, lw, filled, src in CONGESTION_AB:
            if src == "det":
                mu, sd = series_summary(
                    summary[mode], key, "mean_pickup_s_mean", "mean_pickup_s_std", rates
                )
            else:
                mu, sd = series_from_raw_rows(
                    review_rows, key, mode, "mean_pickup_s", rates
                )
            ax.errorbar(
                rates, mu, yerr=sd, linestyle=ls, linewidth=lw,
                capsize=1.6, capthick=0.55, elinewidth=0.55,
                zorder=3 if key in ("lend_demand", "nearest_idle") else 2,
                **_marker_kw(marker, color, filled, markersize=4.2 if marker == "*" else 3.6),
            )
        ax.set_title(title, loc="left", pad=2, fontweight="bold")
        ax.set_xlabel("Request rate (req/min)")
        ax.set_xticks(rates)
        ax.set_xlim(3.4, 12.6)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_minor_locator(MultipleLocator(50))
        _axis_plain(ax)
    axes[0].set_ylabel("Mean pickup (s)")
    handles, labels = [], []
    for key, label, marker, ls, color, lw, filled, src in CONGESTION_AB:
        kw = _marker_kw(marker, color, filled, markersize=5.0 if marker == "*" else 4.2)
        handles.append(Line2D([0], [0], linestyle=ls, linewidth=1.2, **kw))
        labels.append(label)
    fig.legend(
        handles, labels, loc="upper center", ncol=2, frameon=False,
        bbox_to_anchor=(0.55, 1.08), columnspacing=0.8, handletextpad=0.25,
        fontsize=5.7, labelspacing=0.15,
    )
    out = out_dir / "policy_views_ab.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return out



def fig_hotspot_views(out_dir: Path):
    """Fig. 4: three-panel hotspot migration, 500-OHT static, 100 req/min.

    (a) rolling mean pickup; (b) unpicked job count U_b(t);
    (c) net borrowed vehicles L_b(t)=borrowed-lent.
    Prefers review_t35_hotspot_raw.json (has coop_series). Does not
    invent curves: if U/L series are absent, only (a) is drawn.
    """
    t35 = RES / "review_t35_hotspot_raw.json"
    t33 = RES / "review_t33_hotspot_raw.json"
    path = t35 if t35.exists() else t33
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows = [r for r in rows if int(r["rate_per_min"]) == 100]
    pickup_pols = [
        ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", True),
        ("lend_demand_rigid", "Matched rigid", "s", "--", "#4a4a4a", False),
        ("lend_demand", "Demand-driven", "^", "-", "#1f4e79", True),
        ("lend_demand_c", "DD-C", "v", "-.", "#9c2a2a", True),
        ("lend_demand_nf", "DD-NF", "D", ":", "#7a4e00", True),
    ]
    coop_pols = [
        ("lend_demand", "Demand-driven", "-", 1.05),
        ("lend_demand_c", "DD-C", "-.", 0.85),
    ]
    group_colors = {"A": "#1f4e79", "B": "#9c2a2a"}

    # Taller figure with vertical spacing; do not widen past two-column width.
    fig = plt.figure(figsize=(7.16, 2.58), layout="constrained")
    gs = fig.add_gridspec(4, 1, height_ratios=[0.46, 1.0, 1.0, 1.0], hspace=0.08)
    ax_leg = fig.add_subplot(gs[0])
    ax_leg.axis("off")
    axes = [
        fig.add_subplot(gs[1]),
        fig.add_subplot(gs[2]),
        fig.add_subplot(gs[3]),
    ]
    axes[0].sharex(axes[2])
    axes[1].sharex(axes[2])
    for ax in axes:
        ax.tick_params(labelsize=7.0)
        ax.xaxis.label.set_size(7.4)
        ax.yaxis.label.set_size(7.4)
        ax.title.set_size(7.6)

    # (a) rolling mean pickup from 60 s bins, five-seed mean
    ax = axes[0]
    for key, lab, mk, ls, col, filled in pickup_pols:
        by_t = {}
        for r in rows:
            if r["policy"] != key:
                continue
            for b in r["hotspot"]["bins"]:
                if b["mean_pickup_s"] is None:
                    continue
                by_t.setdefault(b["t"], []).append(b["mean_pickup_s"])
        ts = sorted(by_t)
        if not ts:
            continue
        mu = [sum(by_t[t]) / len(by_t[t]) for t in ts]
        ax.plot(
            [t / 60.0 for t in ts], mu, linestyle=ls, linewidth=0.95,
            **_marker_kw(mk, col, filled, markersize=0.0),
        )
        ax.plot(
            [t / 60.0 for t in ts[::5]], [mu[i] for i in range(0, len(mu), 5)],
            linestyle="None", **_marker_kw(mk, col, filled, markersize=3.0),
        )
    ax.axvline(1800 / 60.0, color="0.4", linewidth=0.7, linestyle=":")
    ax.set_title("(a) Rolling mean pickup", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Mean pickup (s)")
    ax.set_ylim(bottom=0)
    _axis_plain(ax)

    def interp_series(policy, field, grid):
        curves = []
        for r in rows:
            if r["policy"] != policy:
                continue
            series = (r.get("hotspot") or {}).get("coop_series") or []
            if not series or field not in series[0]:
                # fall back to 60 s bins
                series = [
                    b for b in (r.get("hotspot") or {}).get("bins") or []
                    if field in b and b[field] is not None
                ]
            if not series:
                continue
            ts = np.array([s["t"] for s in series], dtype=float)
            ys = np.array([s[field] for s in series], dtype=float)
            order = np.argsort(ts)
            ts, ys = ts[order], ys[order]
            # unique times (keep last)
            _, uid = np.unique(ts[::-1], return_index=True)
            uid = len(ts) - 1 - uid
            ts, ys = ts[uid], ys[uid]
            curves.append(np.interp(grid, ts, ys, left=ys[0], right=ys[-1]))
        if not curves:
            return None
        arr = np.vstack(curves)
        return np.nanmean(arr, axis=0)

    grid = np.arange(0.0, 3600.0 + 1e-9, 10.0)
    have_u = any(
        "uA" in ((r.get("hotspot") or {}).get("coop_series") or [{}])[0]
        or "uA" in ((r.get("hotspot") or {}).get("bins") or [{}])[0]
        for r in rows
    )
    have_l = any(
        "netA" in ((r.get("hotspot") or {}).get("coop_series") or [{}])[0]
        or "netA" in ((r.get("hotspot") or {}).get("bins") or [{}])[0]
        for r in rows
    )

    ax = axes[1]
    if have_u:
        for key, lab, ls, lw in coop_pols:
            for grp, field in (("A", "uA"), ("B", "uB")):
                mu = interp_series(key, field, grid)
                if mu is None:
                    continue
                ax.plot(
                    grid / 60.0, mu, linestyle=ls, linewidth=lw,
                    color=group_colors[grp],
                    label=f"{lab}, {grp}1--{grp}3",
                )
        ax.axvline(1800 / 60.0, color="0.4", linewidth=0.7, linestyle=":")
        ax.set_title(
            r"(b) Unpicked jobs $U_b(t)$",
            loc="left", pad=2, fontweight="bold",
        )
        ax.set_ylabel(r"$U_b(t)$")
        ax.set_ylim(bottom=0)
        _axis_plain(ax)
    else:
        ax.set_visible(False)

    ax = axes[2]
    if have_l:
        for key, lab, ls, lw in coop_pols:
            for grp, field in (("A", "netA"), ("B", "netB")):
                mu = interp_series(key, field, grid)
                if mu is None:
                    continue
                ax.plot(
                    grid / 60.0, mu, linestyle=ls, linewidth=lw,
                    color=group_colors[grp],
                    label=f"{lab}, {grp}1--{grp}3",
                )
        ax.axhline(0.0, color="0.5", linewidth=0.5)
        ax.axvline(1800 / 60.0, color="0.4", linewidth=0.7, linestyle=":")
        ax.set_title(
            r"(c) Net borrowed vehicles $L_b(t)$",
            loc="left", pad=2, fontweight="bold",
        )
        ax.set_xlabel("Time (min)")
        ax.set_ylabel(r"$L_b(t)$")
        _axis_plain(ax)
    else:
        ax.set_visible(False)

    ax.set_xlim(0, 60)

    from matplotlib.lines import Line2D
    handles, labels = [], []
    for key, lab, mk, ls, col, filled in pickup_pols:
        handles.append(Line2D(
            [0], [0], linestyle=ls, linewidth=0.95,
            **_marker_kw(mk, col, filled, markersize=4.0),
        ))
        labels.append(lab)
    for key, lab, ls, lw in coop_pols:
        for grp in ("A", "B"):
            handles.append(Line2D(
                [0], [0], linestyle=ls, linewidth=lw,
                color=group_colors[grp],
            ))
            labels.append(f"{lab}, {grp}1--{grp}3")
    # One shared legend above the panels. Matplotlib fills column-major, so
    # interleave policy then style handles to get policies on row 1 and
    # U_b/L_b styles on row 2.
    n_pol = len(pickup_pols)
    pol_h, pol_l = handles[:n_pol], labels[:n_pol]
    coop_h, coop_l = handles[n_pol:], labels[n_pol:]
    # pad styles to five columns (last cell empty)
    while len(coop_h) < n_pol:
        coop_h.append(Line2D([0], [0], linestyle="None", marker="", color="none"))
        coop_l.append("")
    ordered_h, ordered_l = [], []
    for a, b, la, lb in zip(pol_h, coop_h, pol_l, coop_l):
        ordered_h.extend([a, b])
        ordered_l.extend([la, lb])
    ax_leg.legend(
        ordered_h, ordered_l, loc="center", ncol=5, frameon=False,
        columnspacing=1.05, handletextpad=0.35, handlelength=2.0,
        fontsize=7.0, borderaxespad=0.15, labelspacing=0.55,
    )
    fig.align_ylabels(axes)
    out = out_dir / "hotspot_views.pdf"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out



def main():
    summary = load_summary(RES / "det_sweep_summary.tsv")
    raw = load_raw(RES / "det_sweep_raw.json")
    idx = index_raw(raw)
    OUT.mkdir(parents=True, exist_ok=True)
    _style()
    p0 = fig_full_views(OUT)
    review_path = RES / "review_r6_raw.json"
    review_rows = json.loads(review_path.read_text(encoding="utf-8")) if review_path.exists() else []
    p1 = fig_policy_views_compact(summary, review_rows, OUT)
    p1b = fig_policy_views(summary, idx, OUT, review_rows=review_rows)
    print("wrote", p0, p0.stat().st_size)
    print("wrote", p1, p1.stat().st_size)
    print("wrote 8-panel artifact", p1b, p1b.stat().st_size)
    hp = RES / "review_t35_hotspot_raw.json"
    if not hp.exists():
        hp = RES / "review_t33_hotspot_raw.json"
    if hp.exists():
        p3 = fig_hotspot_views(OUT)
        print("wrote", p3, p3.stat().st_size)


if __name__ == "__main__":
    main()
