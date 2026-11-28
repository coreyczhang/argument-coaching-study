#!/usr/bin/env python3
"""
Validate the preregistered pipeline on SIMULATED data, before any real data
exists. Two things this proves:

  1. Recovery: when we simulate a true coaching effect, the mixed model +
     bootstrap CI should detect it (CI excludes 0 most of the time).
  2. Calibration: when there is NO effect (null), the CI should exclude 0 only
     ~5% of the time (the nominal false-positive rate).

It also gives a rough power estimate at the planned sample size, so we know
whether 30/condition is enough to catch a plausible effect.

Usage:
  python simulate_and_validate.py                 # quick single demo fit
  python simulate_and_validate.py --power         # power + false-positive sweep
  python simulate_and_validate.py --n-per 30 --effect 0.30 --reps 200 --power

Data-generating model (per round r in {0,1,2}, participant i in condition):
  composite_ir = baseline + practice_gain*r + effect*treat_i*r
                 + u_i (participant intercept) + e_ir (noise), clipped to [1,5]
Counterproductive moves fall with round, and faster under coaching.
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from prereg_model import cluster_bootstrap, fit_interaction, report, TREATMENT, CONTROL


def simulate(
    n_per: int = 30,
    n_rounds: int = 3,
    effect: float = 0.30,        # extra per-round gain from coaching (H1 effect size)
    practice_gain: float = 0.20,  # per-round gain everyone gets from practice
    baseline: float = 3.0,
    sd_participant: float = 0.60,  # between-person variation
    sd_noise: float = 0.50,        # within-person round noise
    seed: int | None = None,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    pid = 0
    for cond in (CONTROL, TREATMENT):
        treat = 1 if cond == TREATMENT else 0
        for _ in range(n_per):
            u = rng.normal(0, sd_participant)
            cp_u = rng.normal(0, sd_participant)
            for r in range(n_rounds):
                comp = (baseline + practice_gain * r + effect * treat * r
                        + u + rng.normal(0, sd_noise))
                comp = float(np.clip(comp, 1, 5))
                # counterproductive: starts ~6, falls with practice, faster if coached
                cp = (6.0 - 0.4 * r - 0.5 * treat * r + cp_u
                      + rng.normal(0, sd_noise))
                cp = float(np.clip(cp, 0, 15))
                rows.append({
                    "participant": f"p{pid}",
                    "condition": cond,
                    "round": r + 1,
                    "composite": comp,
                    "counterproductive": cp,
                })
            pid += 1
    return pd.DataFrame(rows)


def demo(args):
    df = simulate(n_per=args.n_per, effect=args.effect, seed=1)
    print(f"Simulated {df.participant.nunique()} participants, "
          f"{len(df)} round-observations, true per-round effect = {args.effect:+.2f}\n")
    for outcome in ("composite", "counterproductive"):
        res = cluster_bootstrap(df, outcome, n_boot=args.n_boot, seed=7)
        print("  " + report(res))
    print("\n(composite: expect positive, CI excludes 0 for a real effect.\n"
          " counterproductive: expect negative interaction — coaching cuts bad moves faster.)")


def power_sweep(args):
    """Monte-Carlo power + false-positive rate using the FAST point estimate.

    For each rep we refit on a fresh sample and, instead of a full 10k bootstrap
    per rep (too slow), approximate detection with a lighter bootstrap. Use
    --reps to trade speed for precision.
    """
    print(f"Power sweep: n={args.n_per}/condition, reps={args.reps}, "
          f"bootstrap={args.n_boot}/rep\n")
    for label, eff in (("TRUE EFFECT", args.effect), ("NULL (no effect)", 0.0)):
        detect = 0
        points = []
        for rep in range(args.reps):
            df = simulate(n_per=args.n_per, effect=eff, seed=1000 + rep)
            res = cluster_bootstrap(df, "composite", n_boot=args.n_boot,
                                    seed=2000 + rep, mixed_point=False)
            points.append(res["interaction_point"])
            if res["excludes_zero"]:
                detect += 1
        rate = detect / args.reps
        kind = "power" if eff != 0 else "false-positive rate"
        print(f"  {label:18s} mean interaction = {np.mean(points):+.3f}  "
              f"{kind} = {rate:.1%}")
    print("\nTarget: power >= 80% at the planned effect; false-positive ~5%.\n"
          "If power is low at 30/condition, that's the evidence to raise N in Q7.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--power", action="store_true", help="run power/false-positive sweep")
    ap.add_argument("--n-per", type=int, default=30)
    ap.add_argument("--effect", type=float, default=0.30)
    ap.add_argument("--reps", type=int, default=100, help="Monte-Carlo reps for --power")
    ap.add_argument("--n-boot", type=int, default=2000,
                    help="bootstrap resamples (use 10000 for the final reported CI)")
    args = ap.parse_args()
    if args.power:
        power_sweep(args)
    else:
        demo(args)


if __name__ == "__main__":
    main()
