#!/usr/bin/env python3
"""
Run the PREREGISTERED analysis on the real study export.

This is the push-button analysis for launch day. It reuses the export loader
from analyze_e18.py, reshapes into the tidy long format prereg_model expects,
and runs exactly what the AsPredicted pre-registration specifies:

  H1: composite ~ condition*round + (1|participant), interaction coef,
      95% CI by participant (cluster) bootstrap, 10,000 resamples.
  H2: same model on the summed counterproductive score.

Usage:
  python analyze_prereg.py --file e18_export.json
  python analyze_prereg.py --url https://<host> --token $E18_EXPORT_TOKEN
  python analyze_prereg.py --file e18_export.json --n-boot 10000 --out results.txt
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from analyze_e18 import load_export, build_participants, parse_json_field
from prereg_model import cluster_bootstrap, report


def to_long(data: dict) -> pd.DataFrame:
    """Reshape the export into [participant, condition, round, composite,
    counterproductive] with one row per completed round."""
    parts = build_participants(data)
    # counterproductive isn't surfaced by build_participants, so pull it from
    # the raw round_scores rationale (fallacies+evasion+hostility).
    cp = {}
    for s in data.get("round_scores", []):
        rat = parse_json_field(s.get("rationale"))
        vals = [rat.get(k) for k in ("fallacies", "evasion", "hostility")]
        vals = [v for v in vals if v is not None]
        if vals:
            cp[(s["user_id"], int(s["round_number"]))] = sum(vals)

    rows = []
    for uid, p in parts.items():
        cond = p["condition"]
        if cond not in ("AICoach", "Control"):
            continue
        for rn, vals in p["rounds"].items():
            comp = vals.get("composite")
            if comp is None:
                continue
            rows.append({
                "participant": uid,
                "condition": cond,
                "round": rn,
                "composite": comp,
                "counterproductive": cp.get((uid, rn)),
            })
    df = pd.DataFrame(rows)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--token")
    ap.add_argument("--file")
    ap.add_argument("--n-boot", type=int, default=10000)
    ap.add_argument("--out")
    args = ap.parse_args()

    data = load_export(args)
    df = to_long(data)
    if df.empty:
        raise SystemExit("No completed, scored rounds in the export yet.")

    n_part = df.participant.nunique()
    by_cond = df.groupby("condition").participant.nunique().to_dict()
    lines = [
        f"Preregistered analysis — {n_part} participants "
        f"({by_cond}), {len(df)} round-observations, bootstrap={args.n_boot}",
        "",
    ]

    # H1: composite (primary)
    r1 = cluster_bootstrap(df, "composite", n_boot=args.n_boot)
    lines.append("H1 (primary): " + report(r1))

    # H2: counterproductive, only if we have those scores
    if df["counterproductive"].notna().any():
        dfh2 = df.dropna(subset=["counterproductive"])
        r2 = cluster_bootstrap(dfh2, "counterproductive", n_boot=args.n_boot)
        lines.append("H2         : " + report(r2))
    else:
        lines.append("H2         : (no counterproductive scores in export; skipped)")

    lines += [
        "",
        "H1 reading: a positive interaction whose 95% CI excludes 0 supports "
        "coaching improving argument quality across rounds more than practice alone.",
        "H2 reading: a negative interaction means coaching cuts counterproductive "
        "moves faster than practice alone.",
    ]
    out = "\n".join(lines)
    print(out)
    if args.out:
        with open(args.out, "w") as f:
            f.write(out + "\n")
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
