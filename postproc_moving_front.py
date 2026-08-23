#!/usr/bin/env python3
"""
Plot the Gen-3 moving-sinter-front wicking results.

Reads the CSVs written by wicking_g3_post.inp and produces:

  g3_<id>_fig1_front_vs_time.png    penetration depth vs time, per line,
                                    at the trailing / mid / leading heights,
                                    with the laser schedule shaded underneath
  g3_<id>_fig2_asymmetry.png        trailing-minus-leading penetration -
                                    the concurrent-sintering effect, isolated
  g3_<id>_fig3_ink_depletion.png    ink saturation beside the line block vs time
  g3_<id>_fig4_fields.png           saturation contour panels at the snapshots
  g3_<id>_summary.csv               per-line end-state numbers
  g3_<id>_scaling_check.csv         measured front growth exponent vs the
                                    Brooks-Corey prediction L ~ (D0*t)^(1/(m+2))

Usage
-----
    python postproc_moving_front.py                # run_id = 1, cwd
    python postproc_moving_front.py --id 2
    python postproc_moving_front.py --dir /path/to/results --id 1

Requires numpy, pandas, matplotlib.
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import Normalize  # noqa: E402

MM = 1.0e3  # metres -> millimetres


# ----------------------------------------------------------------------
# loading
# ----------------------------------------------------------------------
def _read_csv(path: str) -> pd.DataFrame:
    """APDL *VWRITE output: comma separated, but fields are space padded."""
    df = pd.read_csv(path, skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    for c in df.columns:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.dropna(how="all")


def load(base: str, run_id: int) -> dict:
    def p(name):
        return os.path.join(base, f"g3_{run_id}_{name}.csv")

    out = {}
    required = {"front": p("front")}
    for key, path in required.items():
        if not os.path.isfile(path):
            sys.exit(
                f"ERROR: {path} not found.\n"
                f"Run wicking_g3_post.inp with run_id = {run_id} first, "
                f"or point --dir at the ANSYS working directory."
            )
        out[key] = _read_csv(path)

    for key, name in (("ink", "ink"), ("sched", "laser_schedule"),
                      ("snaps", "snaptimes")):
        path = p(name)
        out[key] = _read_csv(path) if os.path.isfile(path) else None

    out["mon"] = {}
    for path in sorted(glob.glob(p("mon_L*").replace(".csv", "") + ".csv")):
        line = int(os.path.basename(path).split("_mon_L")[1].split(".")[0])
        out["mon"][line] = _read_csv(path)

    out["fields"] = {}
    for tag in ("fldZ", "fldW"):
        found = {}
        for path in glob.glob(p(f"{tag}_*").replace(".csv", "") + ".csv"):
            k = int(os.path.basename(path).rsplit("_", 1)[1].split(".")[0])
            found[k] = path
        out["fields"][tag] = dict(sorted(found.items()))
    return out


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def height_labels(front: pd.DataFrame) -> dict:
    """Map the three y probe values to trailing / mid / leading."""
    ys = np.sort(front["y_m"].unique())
    names = {}
    if len(ys) == 3:
        names[ys[0]] = "trailing (written first)"
        names[ys[1]] = "mid-length"
        names[ys[2]] = "leading (written last)"
    else:
        for y in ys:
            names[y] = f"y = {y * MM:.1f} mm"
    return names


def shade_schedule(ax, sched: pd.DataFrame | None, lines) -> None:
    """Shade the interval during which each line was being written."""
    if sched is None or sched.empty:
        return
    colors = plt.cm.tab10.colors
    for i, ln in enumerate(sorted(lines)):
        sub = sched[sched["line"] == ln]
        if sub.empty:
            continue
        ax.axvspan(
            sub["t_beg_s"].min(),
            sub["t_end_s"].max(),
            color=colors[i % 10],
            alpha=0.10,
            lw=0,
            zorder=0,
        )
        ax.annotate(
            f"L{int(ln)}",
            xy=(0.5 * (sub["t_beg_s"].min() + sub["t_end_s"].max()), 0.97),
            xycoords=("data", "axes fraction"),
            ha="center",
            va="top",
            fontsize=8,
            color="0.35",
        )


def birth_times(front: pd.DataFrame, sched: pd.DataFrame | None) -> dict:
    """When was each (line, y) probe actually sintered?

    Read straight out of the laser schedule: the station whose footprint
    [y_lo, y_hi] first covers y, taken at the moment the beam leaves it.
    Wicking at that probe cannot begin before this time, so it is the correct
    origin for any front-growth fit - using absolute time instead gives
    meaningless exponents for lines 2, 3, 4.
    """
    out = {}
    ys = np.sort(front["y_m"].unique())
    for ln in sorted(front["line"].unique()):
        for y in ys:
            t0 = np.nan
            if sched is not None and not sched.empty:
                sub = sched[(sched["line"] == ln)
                            & (sched["y_lo_m"] <= y)
                            & (sched["y_hi_m"] >= y)]
                if not sub.empty:
                    t0 = float(sub["t_end_s"].min())
            out[(ln, y)] = t0
    return out


def cap_of(front: pd.DataFrame) -> float:
    """Strip width, recovered from the penetration cap in the data."""
    return float(max(front["penL_m"].max(), front["penR_m"].max()))


def grid_from_xyz(df: pd.DataFrame):
    x = np.sort(df["x_m"].unique())
    y = np.sort(df["y_m"].unique())
    piv = df.pivot_table(index="y_m", columns="x_m", values="S")
    return x, y, piv.reindex(index=y, columns=x).values


# ----------------------------------------------------------------------
# figures
# ----------------------------------------------------------------------
def fig_front(front, sched, base, run_id):
    lines = sorted(front["line"].unique())
    names = height_labels(front)
    ys = np.sort(front["y_m"].unique())

    n = len(lines)
    fig, axes = plt.subplots(n, 1, figsize=(9, 2.7 * n + 1.0),
                             sharex=True, squeeze=False)
    axes = axes[:, 0]
    styles = ["-", "--", ":"]

    for ax, ln in zip(axes, lines):
        shade_schedule(ax, sched, lines)
        sub = front[front["line"] == ln]
        for k, y in enumerate(ys):
            s = sub[sub["y_m"] == y].sort_values("time_s")
            # total wetted depth = feed from both lateral faces
            depth = (s["penL_m"] + s["penR_m"]) * MM
            ax.plot(s["time_s"], depth, styles[k % 3], lw=1.6,
                    label=names[y])
        ax.set_ylabel("wicked depth\n(penL+penR) [mm]")
        ax.set_title(f"Line {int(ln)}", loc="left", fontsize=10)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, loc="lower right")

    axes[-1].set_xlabel("time [s]")
    fig.suptitle(
        "Capillary wicking into the sintered line while the laser is still scanning\n"
        "shaded bands = the interval during which each line was being written",
        fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = os.path.join(base, f"g3_{run_id}_fig1_front_vs_time.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def fig_asymmetry(front, sched, base, run_id):
    """Trailing minus leading penetration: the concurrent-sintering signature."""
    ys = np.sort(front["y_m"].unique())
    if len(ys) < 3:
        return None
    y_tr, y_ld = ys[0], ys[-1]
    lines = sorted(front["line"].unique())

    fig, ax = plt.subplots(figsize=(9, 4.6))
    shade_schedule(ax, sched, lines)
    for ln in lines:
        sub = front[front["line"] == ln]
        a = sub[sub["y_m"] == y_tr].sort_values("time_s")
        b = sub[sub["y_m"] == y_ld].sort_values("time_s")
        m = min(len(a), len(b))
        if m == 0:
            continue
        da = (a["penL_m"].values[:m] + a["penR_m"].values[:m])
        db = (b["penL_m"].values[:m] + b["penR_m"].values[:m])
        ax.plot(a["time_s"].values[:m], (da - db) * MM, lw=1.7,
                label=f"line {int(ln)}")

    ax.axhline(0.0, color="k", lw=0.8)
    ax.set_xlabel("time [s]")
    ax.set_ylabel("trailing minus leading\nwicked depth [mm]")
    ax.set_title(
        "Concurrent-sintering asymmetry along a single line\n"
        "positive = the end written first has wicked further. "
        "Gen-1/Gen-2 predict exactly zero here.",
        fontsize=10, loc="left",
    )
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    fig.tight_layout()
    out = os.path.join(base, f"g3_{run_id}_fig2_asymmetry.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def fig_ink(ink, sched, front, base, run_id):
    if ink is None or ink.empty:
        return None
    lines = sorted(front["line"].unique())
    fig, ax = plt.subplots(figsize=(9, 4.4))
    shade_schedule(ax, sched, lines)
    pretty = {
        "L_02mm": "left flank, 0.2 mm out",
        "L_10mm": "left flank, 1.0 mm out",
        "L_30mm": "left flank, 3.0 mm out",
        "R_02mm": "right flank, 0.2 mm out",
        "R_10mm": "right flank, 1.0 mm out",
        "R_30mm": "right flank, 3.0 mm out",
    }
    for col, lab in pretty.items():
        if col in ink.columns:
            ls = "-" if col.startswith("L") else "--"
            ax.plot(ink["time_s"], ink[col], ls, lw=1.5, label=lab)
    ax.set_xlabel("time [s]")
    ax.set_ylabel("ink saturation S [-]")
    ax.set_title(
        "Ink depletion halo beside the sintered block\n"
        "S below 1 means liquid was actually drawn out of the film "
        "(Gen-1 could not show this at all)",
        fontsize=10, loc="left",
    )
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, ncol=2)
    fig.tight_layout()
    out = os.path.join(base, f"g3_{run_id}_fig3_ink_depletion.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def fig_fields(data, base, run_id, tag="fldZ"):
    paths = data["fields"].get(tag, {})
    if not paths:
        return None
    snaps = data["snaps"]
    times = {}
    if snaps is not None and "snap" in snaps.columns:
        times = dict(zip(snaps["snap"].astype(int), snaps["time_s"]))

    ks = list(paths.keys())
    ncol = min(4, len(ks))
    nrow = int(np.ceil(len(ks) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.4 * ncol, 3.1 * nrow),
                             squeeze=False)
    norm = Normalize(vmin=0.0, vmax=1.0)
    im = None
    for ax, k in zip(axes.ravel(), ks):
        x, y, Z = grid_from_xyz(_read_csv(paths[k]))
        im = ax.pcolormesh(x * MM, y * MM, Z, cmap="viridis", norm=norm,
                           shading="auto")
        t = times.get(k)
        ax.set_title(f"t = {t:.1f} s" if t is not None else f"snap {k}",
                     fontsize=9)
        ax.set_aspect("equal")
        ax.set_xlabel("x [mm]", fontsize=8)
        ax.set_ylabel("y [mm]", fontsize=8)
        ax.tick_params(labelsize=7)
    for ax in axes.ravel()[len(ks):]:
        ax.axis("off")
    if im is not None:
        cb = fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.8)
        cb.set_label("saturation S [-]")
    fig.suptitle(
        "Saturation field - " +
        ("zoom on the line block" if tag == "fldZ" else "whole ink patch"),
        fontsize=11,
    )
    out = os.path.join(base, f"g3_{run_id}_fig4_fields_{tag}.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out


# ----------------------------------------------------------------------
# tables
# ----------------------------------------------------------------------
def write_summary(front, base, run_id):
    t_end = front["time_s"].max()
    last = front[np.isclose(front["time_s"], t_end)]
    rows = []
    for _, r in last.iterrows():
        rows.append(
            dict(
                line=int(r["line"]),
                y_mm=r["y_m"] * MM,
                penL_mm=r["penL_m"] * MM,
                penR_mm=r["penR_m"] * MM,
                depth_mm=(r["penL_m"] + r["penR_m"]) * MM,
                S_avg=r["S_avg"],
                S_min=r["S_min"],
                wetfrac=r["wetfrac"],
            )
        )
    df = pd.DataFrame(rows).sort_values(["line", "y_mm"])
    out = os.path.join(base, f"g3_{run_id}_summary.csv")
    df.to_csv(out, index=False, float_format="%.5f")
    return out, df, t_end


def write_scaling(front, sched, base, run_id):
    """Fit depth ~ age^p and compare with the Brooks-Corey prediction 1/(m+2).

    age = time since THAT probe was sintered, not absolute time - the whole
    point of this model is that different points on the line are born at
    different times.

    Points where the front has merged across the strip (depth at the cap) are
    excluded: once the two fronts meet, growth stops for geometric reasons and
    the fit would be meaningless.  lambda = 2 gives m = 2.5, hence p = 0.222.
    """
    born = birth_times(front, sched)
    cap = cap_of(front)
    rows = []
    ys = np.sort(front["y_m"].unique())
    for ln in sorted(front["line"].unique()):
        for y in ys:
            s = front[(front["line"] == ln) & (front["y_m"] == y)]
            s = s.sort_values("time_s")
            t0 = born.get((ln, y), np.nan)
            d = (s["penL_m"] + s["penR_m"]).values
            age = s["time_s"].values - (0.0 if np.isnan(t0) else t0)
            merged = (s["penL_m"].values >= 0.999 * cap) | \
                     (s["penR_m"].values >= 0.999 * cap)
            ok = (age > 0) & (d > 0) & (~merged)
            rec = dict(line=int(ln), y_mm=y * MM,
                       t_sintered_s=t0, n_pts=int(ok.sum()))
            if ok.sum() < 5:
                rec["p_fit"] = np.nan
                rec["note"] = "too few unmerged points - front merged early"
            else:
                rec["p_fit"] = np.polyfit(np.log(age[ok]), np.log(d[ok]), 1)[0]
                rec["note"] = ""
            rows.append(rec)
    df = pd.DataFrame(rows)
    df["p_theory_lambda2"] = 1.0 / (2.5 + 2.0)
    df = df[["line", "y_mm", "t_sintered_s", "p_fit", "p_theory_lambda2",
             "n_pts", "note"]]
    out = os.path.join(base, f"g3_{run_id}_scaling_check.csv")
    df.to_csv(out, index=False, float_format="%.5f")
    return out, df


# ----------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".", help="directory holding the CSVs")
    ap.add_argument("--id", type=int, default=1, help="run_id from the decks")
    args = ap.parse_args()

    base = os.path.abspath(args.dir)
    data = load(base, args.id)
    front = data["front"]

    made = [
        fig_front(front, data["sched"], base, args.id),
        fig_asymmetry(front, data["sched"], base, args.id),
        fig_ink(data["ink"], data["sched"], front, base, args.id),
        fig_fields(data, base, args.id, "fldZ"),
        fig_fields(data, base, args.id, "fldW"),
    ]
    sum_path, sum_df, t_end = write_summary(front, base, args.id)
    scal_path, scal_df = write_scaling(front, data["sched"], base, args.id)
    made += [sum_path, scal_path]

    print(f"\nrun_id {args.id}   final time {t_end:.1f} s")
    print("\nEND STATE (mm):")
    print(sum_df.to_string(index=False, float_format=lambda v: f"{v:8.4f}"))

    ys = np.sort(front["y_m"].unique())
    if len(ys) >= 3:
        cap = cap_of(front)
        print("\nCONCURRENT-SINTERING CHECK (trailing minus leading depth, mm)")
        print("  reported at the time of PEAK asymmetry, because once both")
        print("  ends saturate the strip the difference necessarily returns")
        print("  to zero. Gen-1 and Gen-2 predict 0.0000 at every instant.")
        for ln in sorted(front["line"].unique()):
            sub = front[front["line"] == ln]
            a = sub[sub["y_m"] == ys[0]].sort_values("time_s")
            b = sub[sub["y_m"] == ys[-1]].sort_values("time_s")
            m = min(len(a), len(b))
            if m == 0:
                continue
            da = (a["penL_m"].values[:m] + a["penR_m"].values[:m])
            db = (b["penL_m"].values[:m] + b["penR_m"].values[:m])
            diff = da - db
            i = int(np.argmax(diff))
            tpk = float(a["time_s"].values[i])
            sat = "  [both ends saturated at end of run]" if (
                da[-1] >= 1.99 * cap and db[-1] >= 1.99 * cap) else ""
            print(f"  line {int(ln)}: peak {diff[i] * MM:+8.4f} at "
                  f"t = {tpk:7.1f} s ; end {diff[-1] * MM:+8.4f}{sat}")

    print("\nFRONT GROWTH EXPONENT (depth ~ age^p, theory 0.2222 for lambda=2):")
    print(scal_df.to_string(index=False, float_format=lambda v: f"{v:8.4f}"))

    print("\nwritten:")
    for f in made:
        if f:
            print("  " + os.path.relpath(f, base))


if __name__ == "__main__":
    main()
