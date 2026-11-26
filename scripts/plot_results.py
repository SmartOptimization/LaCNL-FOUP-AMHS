#!/usr/bin/env python3
"""IEEE figures from the official deterministic sweep tables.

Points are means over five seeds; error bars are the sample standard deviation.
No values are invented: they are read from results/<prefix>_summary.tsv and
results/<prefix>_paired_summary.tsv. Default prefix is det_sweep.

Hold-and-wait (zcu) pickup coincides with rail_capacity on this extract and
is not drawn as a separate curve.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = ROOT / "paper" / "figs"

POLICIES = [
    ("nearest_idle", "Shared fleet (NIV)", "o", "-", "#000000", 1.6),
    ("no_lending", "No lending (myopic)", "s", "--", "#4a4a4a", 1.3),
    ("lookahead_no_lending", "Look-ahead, no lending", "^", "-.", "#1f4e79", 1.3),
    ("lend_lookahead", "Look-ahead + lending", "D", "-", "#9c2a2a", 1.7),
]


def _load_summary(path: Path, travel_mode: str):
    rows = []
    with path.open(newline="", encoding="utf-8") as f:
        for rec in csv.DictReader(f, delimiter="\t"):
            if rec.get("travel_mode", travel_mode) != travel_mode:
                continue
            rows.append(rec)
    by = {}
    for rec in rows:
        pol = rec["policy"]
        rate = float(rec["rate_per_min"])
        by.setdefault(pol, {})[rate] = (
            float(rec["mean_pickup_s_mean"]),
            float(rec["mean_pickup_s_std"]),
        )
    if not by:
        raise SystemExit(f"no rows for travel_mode={travel_mode!r} in {path}")
    return by


def _load_paired(path: Path, travel_mode: str):
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = [rec for rec in data if rec.get("travel_mode", travel_mode) == travel_mode]
    else:
        rows = [
            rec
            for rec in csv.DictReader(path.open(newline="", encoding="utf-8"), delimiter="\t")
            if rec.get("travel_mode", travel_mode) == travel_mode
        ]
    if not rows:
        raise SystemExit(f"no paired rows for travel_mode={travel_mode!r} in {path}")
    rows = sorted(rows, key=lambda r: float(r["rate_per_min"]))
    rates = np.array([float(r["rate_per_min"]) for r in rows])
    ab_mu = np.array([float(r["pickup_lend_minus_ablation_s_mean"]) for r in rows])
    ab_sd = np.array([float(r["pickup_lend_minus_ablation_s_std"]) for r in rows])
    niv_mu = np.array([float(r["pickup_lend_minus_niv_s_mean"]) for r in rows])
    niv_sd = np.array([float(r["pickup_lend_minus_niv_s_std"]) for r in rows])
    return rates, ab_mu, ab_sd, niv_mu, niv_sd


def _rates(by):
    return sorted({r for pol in by.values() for r in pol})


def _series(by, policy, rates):
    mu, sd = [], []
    for r in rates:
        m, s = by[policy][r]
        mu.append(m)
        sd.append(s)
    return np.array(mu), np.array(sd)


def _style():
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["DejaVu Serif", "Times", "Times New Roman", "STIX"],
            "font.size": 8,
            "axes.labelsize": 8,
            "axes.titlesize": 8,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 7.5,
            "legend.fontsize": 6.7,
            "axes.linewidth": 0.6,
            "lines.linewidth": 1.2,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.unicode_minus": False,
        }
    )


def _plot_pickup(ax, by, title):
    rates = _rates(by)
    for key, label, marker, ls, color, lw in POLICIES:
        mu, sd = _series(by, key, rates)
        ax.errorbar(
            rates,
            mu,
            yerr=sd,
            label=label,
            marker=marker,
            markersize=4.5,
            linestyle=ls,
            color=color,
            linewidth=lw,
            capsize=2.2,
            capthick=0.7,
            elinewidth=0.7,
            zorder=3 if "lend" in key or key == "nearest_idle" else 2,
        )
    ax.set_title(title, loc="left", pad=3, fontweight="bold")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_ylabel("Mean pickup time (s)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.yaxis.set_minor_locator(MultipleLocator(50))
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)


def fig_pickup(summary_path: Path, out_dir: Path):
    static = _load_summary(summary_path, "static")
    cong = _load_summary(summary_path, "rail_capacity")
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.52), sharey=True)
    _plot_pickup(axes[0], static, "(a) Static shortest path")
    _plot_pickup(axes[1], cong, "(b) Rail-capacity queueing")
    axes[0].set_ylim(bottom=0)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, 1.02),
        columnspacing=1.1,
        handletextpad=0.4,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.88), w_pad=1.0)
    out = out_dir / "pickup_vs_rate.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return out


def _err(ax, rates, mu, sd, **kw):
    ax.errorbar(
        rates,
        mu,
        yerr=sd,
        markersize=4.5,
        capsize=2.2,
        capthick=0.7,
        elinewidth=0.7,
        **kw,
    )


def fig_paired(paired_path: Path, out_dir: Path):
    s_rates, s_ab, s_ab_sd, s_niv, s_niv_sd = _load_paired(paired_path, "static")
    c_rates, c_ab, c_ab_sd, c_niv, c_niv_sd = _load_paired(paired_path, "rail_capacity")
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.52), sharex=True, layout="constrained")
    ax = axes[0]
    _err(ax, s_rates, s_ab, s_ab_sd, label="Static travel", marker="o", linestyle="-", color="#9c2a2a", linewidth=1.6)
    _err(ax, c_rates, c_ab, c_ab_sd, label="Rail-capacity", marker="s", linestyle="--", color="#1f4e79", linewidth=1.3)
    ax.axhline(0.0, color="0.4", linewidth=0.6, linestyle=":")
    ax.set_title("(a) Lending $-$ look-ahead ablation", loc="left", pad=4, fontweight="bold", fontsize=8)
    ax.set_ylabel("Paired pickup difference (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks([4, 6, 8, 10, 12])
    ax.set_xlim(3.4, 12.6)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, loc="lower left")
    ax = axes[1]
    _err(ax, s_rates, s_niv, s_niv_sd, label="Static travel", marker="o", linestyle="-", color="#9c2a2a", linewidth=1.6)
    _err(ax, c_rates, c_niv, c_niv_sd, label="Rail-capacity", marker="s", linestyle="--", color="#1f4e79", linewidth=1.3)
    ax.axhline(0.0, color="0.4", linewidth=0.6, linestyle=":")
    ax.set_title("(b) Lending $-$ shared fleet (NIV)", loc="left", pad=4, fontweight="bold", fontsize=8)
    ax.set_ylabel("Paired pickup difference (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks([4, 6, 8, 10, 12])
    ax.set_xlim(3.4, 12.6)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    fig.set_constrained_layout_pads(w_pad=0.12, h_pad=0.04, wspace=0.12)
    out = out_dir / "paired_deltas.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    return out


def _mean_sd(xs):
    xs = np.asarray(xs, dtype=float)
    mu = float(np.mean(xs))
    sd = float(np.std(xs, ddof=1)) if xs.size > 1 else 0.0
    return mu, sd


def _load_ops(summary_path: Path, raw_path: Path):
    """Official lending-policy loans, overlap wait, and rail-queue delay from det_sweep_raw.json.

    summary_path is accepted for a uniform call signature; loan/wait moments are
    aggregated from the raw official runs (the summary TSV has no loan_count_std).
    """
    del summary_path
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    loans = {"static": {}, "rail_capacity": {}}
    block = {}
    overlap = {}
    buckets = {}
    for rec in raw:
        if rec["policy"] != "lend_lookahead":
            continue
        key = (rec["travel_mode"], float(rec["rate_per_min"]))
        buckets.setdefault(key, {"loan": [], "block": [], "overlap": []})
        buckets[key]["loan"].append(float(rec["loan_count"]))
        buckets[key]["block"].append(float(rec["mean_block_wait_s"]))
        buckets[key]["overlap"].append(float(rec["mean_loan_overlap_wait_s"]))
    for (mode, rate), d in buckets.items():
        if mode in loans:
            loans[mode][rate] = _mean_sd(d["loan"])
        if mode == "rail_capacity":
            block[rate] = _mean_sd(d["block"])
        if mode == "static":
            overlap[rate] = _mean_sd(d["overlap"])
    return loans, block, overlap


def fig_contrast_row(summary_path: Path, paired_path: Path, out_dir: Path):
    """One compact row of four official-contrast panels (replaces two sparse figure*s)."""
    static = _load_summary(summary_path, "static")
    cong = _load_summary(summary_path, "rail_capacity")
    s_rates, s_ab, s_ab_sd, s_niv, s_niv_sd = _load_paired(paired_path, "static")
    c_rates, c_ab, c_ab_sd, c_niv, c_niv_sd = _load_paired(paired_path, "rail_capacity")

    fig, axes = plt.subplots(1, 4, figsize=(7.16, 1.72))
    _plot_pickup(axes[0], static, "(a) Static pickup")
    _plot_pickup(axes[1], cong, "(b) Rail-capacity pickup")
    axes[0].set_ylabel("Mean pickup time (s)")
    axes[1].set_ylabel("Mean pickup time (s)")
    axes[0].set_ylim(0, 640)
    axes[1].set_ylim(0, 640)

    ax = axes[2]
    _err(ax, s_rates, s_ab, s_ab_sd, label="Static", marker="o", linestyle="-", color="#9c2a2a", linewidth=1.5)
    _err(ax, c_rates, c_ab, c_ab_sd, label="Rail-capacity", marker="s", linestyle="--", color="#1f4e79", linewidth=1.2)
    ax.axhline(0.0, color="0.35", linewidth=0.55, linestyle=":")
    ax.set_title("(c) Lend $-$ look-ahead ablation", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel(r"Paired $\Delta$ pickup (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks([4, 6, 8, 10, 12])
    ax.set_xlim(3.4, 12.6)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, loc="lower left", fontsize=5.8, handlelength=1.6, borderpad=0.1)

    ax = axes[3]
    _err(ax, s_rates, s_niv, s_niv_sd, label="Static", marker="o", linestyle="-", color="#9c2a2a", linewidth=1.5)
    _err(ax, c_rates, c_niv, c_niv_sd, label="Rail-capacity", marker="s", linestyle="--", color="#1f4e79", linewidth=1.2)
    ax.axhline(0.0, color="0.35", linewidth=0.55, linestyle=":")
    ax.set_title("(d) Lend $-$ shared fleet (NIV)", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel(r"Paired $\Delta$ pickup (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks([4, 6, 8, 10, 12])
    ax.set_xlim(3.4, 12.6)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, loc="upper right", fontsize=5.8, handlelength=1.6, borderpad=0.1)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, 1.03),
        columnspacing=0.9,
        handletextpad=0.3,
        fontsize=6.4,
        handlelength=1.8,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.86), w_pad=0.35)
    out = out_dir / "policy_contrast_row.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return out


def fig_lending_ops(summary_path: Path, raw_path: Path, out_dir: Path):
    """Loans, lender overlap wait, and rail-queue delay for the lending policy."""
    loans, block, overlap = _load_ops(summary_path, raw_path)
    rates = [4.0, 6.0, 8.0, 10.0, 12.0]
    fig, axes = plt.subplots(1, 3, figsize=(7.16, 1.62))

    ax = axes[0]
    s_mu, s_sd = zip(*(loans["static"][r] for r in rates))
    c_mu, c_sd = zip(*(loans["rail_capacity"][r] for r in rates))
    _err(ax, rates, s_mu, s_sd, label="Static", marker="o", linestyle="-", color="#9c2a2a", linewidth=1.5)
    _err(ax, rates, c_mu, c_sd, label="Rail-capacity", marker="s", linestyle="--", color="#1f4e79", linewidth=1.2)
    ax.set_title("(a) Mean loans per run", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Loan count")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 60)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, loc="upper right", fontsize=5.8, handlelength=1.6, borderpad=0.1)

    ax = axes[1]
    o_mu, o_sd = zip(*(overlap[r] for r in rates))
    _err(ax, rates, o_mu, o_sd, label="Static travel", marker="D", linestyle="-", color="#9c2a2a", linewidth=1.5)
    ax.set_title("(b) Loan-overlap wait", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Mean overlap wait (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 4.0)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)

    ax = axes[2]
    b_mu, b_sd = zip(*(block[r] for r in rates))
    _err(ax, rates, b_mu, b_sd, label="Rail-capacity", marker="s", linestyle="-", color="#1f4e79", linewidth=1.5)
    ax.set_title("(c) Mean rail-queue delay", loc="left", pad=2, fontweight="bold")
    ax.set_ylabel("Mean block wait (s)")
    ax.set_xlabel("Request rate (req/min)")
    ax.set_xticks(rates)
    ax.set_xlim(3.4, 12.6)
    ax.set_ylim(0, 0.25)
    ax.axhline(0.2, color="0.45", linewidth=0.5, linestyle=":")
    ax.grid(True, axis="y", linestyle=":", linewidth=0.4, color="0.7")
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)

    fig.tight_layout(w_pad=0.45)
    out = out_dir / "lending_ops.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prefix", default="det_sweep", help="results/<prefix>_summary.tsv and _paired_summary.tsv")
    ap.add_argument("--out-dir", default=str(OUT))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = RES / f"{args.prefix}_summary.tsv"
    paired = RES / f"{args.prefix}_paired_summary.tsv"
    raw = RES / f"{args.prefix}_raw.json"
    if not summary.is_file() or not paired.is_file():
        raise SystemExit(f"missing {summary} or {paired}")
    _style()
    # Slightly tighter typography for the four-panel row
    plt.rcParams.update({"font.size": 7.2, "axes.labelsize": 7.2, "axes.titlesize": 7.2,
                         "xtick.labelsize": 6.6, "ytick.labelsize": 6.6})
    p1 = fig_pickup(summary, out_dir)
    p2 = fig_paired(paired, out_dir)
    p3 = fig_contrast_row(summary, paired, out_dir)
    p4 = fig_lending_ops(summary, raw, out_dir)
    for pth in (p1, p2, p3, p4):
        print("wrote", pth, pth.stat().st_size)


if __name__ == "__main__":
    main()
