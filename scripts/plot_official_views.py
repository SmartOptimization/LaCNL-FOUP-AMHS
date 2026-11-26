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

POLICIES = [
    ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", 1.6),
    ("no_lending", "Myopic, no lending", "s", "--", "#4a4a4a", 1.3),
    ("lookahead_no_lending", "Look-ahead ablation", "^", "-.", "#1f4e79", 1.3),
    ("lend_lookahead", "LaCNL", "D", "-", "#9c2a2a", 1.7),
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
            "lines.linewidth": 1.15,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.unicode_minus": False,
        }
    )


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
    ax.errorbar(
        rates,
        mu,
        yerr=sd,
        markersize=4.2,
        capsize=2.0,
        capthick=0.65,
        elinewidth=0.65,
        **kw,
    )


def fig_policy_views(summary, idx, out_dir: Path):
    rates = [4, 6, 8, 10, 12]
    fig, axes = plt.subplots(2, 4, figsize=(7.16, 2.92))

    # (a)(b) pickup
    for ax, mode, title in (
        (axes[0, 0], "static", "(a) Pickup, static travel"),
        (axes[0, 1], "rail_capacity", "(b) Pickup, rail-capacity"),
    ):
        for key, label, marker, ls, color, lw in POLICIES:
            mu, sd = series_summary(
                summary[mode], key, "mean_pickup_s_mean", "mean_pickup_s_std", rates
            )
            ax.errorbar(
                rates, mu, yerr=sd, label=label, marker=marker, markersize=4.0,
                linestyle=ls, color=color, linewidth=lw, capsize=2.0,
                capthick=0.65, elinewidth=0.65,
                zorder=3 if key in ("lend_lookahead", "nearest_idle") else 2,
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
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lend_lookahead"]["mean_pickup_s"] - d["lookahead_no_lending"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(c) LaCNL $-$ ablation", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.legend(frameon=False, loc="lower left", fontsize=6.2)
    _axis_plain(ax)

    # (d) LaCNL - NIV
    ax = axes[0, 3]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lend_lookahead"]["mean_pickup_s"] - d["nearest_idle"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(d) LaCNL $-$ shared fleet (NIV)", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.legend(frameon=False, loc="upper right", fontsize=6.2)
    _axis_plain(ax)

    # (e) ablation - myopic
    ax = axes[1, 0]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = paired_from_raw(
            idx, mode,
            lambda d: d["lookahead_no_lending"]["mean_pickup_s"] - d["no_lending"]["mean_pickup_s"],
        )
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.axhline(0, color="0.4", linewidth=0.5)
    ax.set_title("(e) Ablation $-$ myopic", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Paired $\\Delta$ pickup (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.legend(frameon=False, loc="upper left", fontsize=6.2)
    _axis_plain(ax)

    # (f) relative reduction from official table means (consistent with Table I)
    ax = axes[1, 1]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        pct = []
        for r in rates:
            ab = float(summary[mode]["lookahead_no_lending"][r]["mean_pickup_s_mean"])
            ln = float(summary[mode]["lend_lookahead"][r]["mean_pickup_s_mean"])
            pct.append(100.0 * (ab - ln) / ab)
        ax.plot(rates, pct, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4, markersize=4.2)
    ax.set_title("(f) Pickup reduction vs. ablation", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Relative reduction (\\%)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 40)
    ax.legend(frameon=False, loc="upper right", fontsize=6.2)
    _axis_plain(ax)

    # (g) loans
    ax = axes[1, 2]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "loan_count")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.set_title("(g) Mean LaCNL loans", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Loans")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper right", fontsize=5.8)
    _axis_plain(ax)

    # (h) loan-overlap wait
    ax = axes[1, 3]
    for mode, lab, mk, ls, col in (
        ("static", "Static", "o", "-", "#9c2a2a"),
        ("rail_capacity", "Rail-capacity", "s", "--", "#1f4e79"),
    ):
        r, mu, sd = raw_metric(idx, mode, "lend_lookahead", "mean_loan_overlap_wait_s")
        _err(ax, r, mu, sd, label=lab, marker=mk, linestyle=ls, color=col, linewidth=1.4)
    ax.set_title("(h) Loan-overlap wait", loc="left", pad=2, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Mean wait (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper left", fontsize=5.8)
    _axis_plain(ax)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles, labels, loc="upper center", ncol=4, frameon=False,
        bbox_to_anchor=(0.5, 1.01), columnspacing=1.0, handletextpad=0.35,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.90), w_pad=0.35, h_pad=0.35)
    out = out_dir / "policy_views.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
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


def main():
    summary = load_summary(RES / "det_sweep_summary.tsv")
    raw = load_raw(RES / "det_sweep_raw.json")
    idx = index_raw(raw)
    OUT.mkdir(parents=True, exist_ok=True)
    _style()
    p1 = fig_policy_views(summary, idx, OUT)
    p2 = fig_ops_views(summary, idx, OUT)
    print("wrote", p1, p1.stat().st_size)
    print("wrote", p2, p2.stat().st_size)


if __name__ == "__main__":
    main()
