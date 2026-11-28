#!/usr/bin/env python3
"""
Validate the LLM judge against human coding, as the pre-registration promises.

The pre-reg says: "the AI judge is validated against human coding before the
full run. Agreement is measured with Krippendorff's alpha and benchmarked
against agreement between two human coders."

This harness takes a tidy CSV of per-round, per-dimension ratings from any
number of raters (the LLM judge plus >=1 human coder) and reports:

  - Krippendorff's alpha (interval) per dimension, overall
  - Judge-vs-human alpha  AND  human-vs-human alpha (the benchmark ceiling)
  - Mean absolute error and exact/within-1 agreement, for an intuitive read

A self-contained interval-alpha implementation (no external dependency), which
handles missing ratings (not every item needs every rater).

Input CSV columns (long format):
  item_id,dimension,rater,rater_type,score
    item_id   : unique round id (e.g. "p12_r2")
    dimension : reasoning_quality | engagement | constructive_stance | ...
    rater     : rater name (e.g. "judge", "coderA", "coderB")
    rater_type: "llm" or "human"
    score     : numeric rating

Usage:
  python judge_validation.py --csv ratings.csv
  python judge_validation.py --demo        # synthesize ratings and run, as a smoke test
"""
from __future__ import annotations

import argparse
import itertools

import numpy as np
import pandas as pd


def krippendorff_alpha_interval(matrix: np.ndarray) -> float | None:
    """Interval Krippendorff's alpha.

    matrix: rows = raters, cols = items; np.nan for missing ratings.
    Returns None if there is not enough overlap to compute agreement.
    """
    m = np.asarray(matrix, dtype=float)
    n_raters, n_items = m.shape

    # Observed disagreement via the coincidence construction (Krippendorff 2011):
    # each unit u with m_u ratings weights its ordered value-pairs by 1/(m_u-1),
    # and n = total pairable values = sum of m_u over units with m_u >= 2.
    s_obs = 0.0   # sum over units of (1/(m_u-1)) * sum of squared diffs (ordered pairs)
    n = 0         # total pairable values
    all_vals = []
    for j in range(n_items):
        col = m[:, j]
        vals = col[~np.isnan(col)]
        mu = vals.size
        if mu < 2:
            continue
        all_vals.extend(vals.tolist())
        n += mu
        ssq = 0.0
        for a, b in itertools.combinations(vals, 2):
            ssq += (a - b) ** 2
        s_obs += (2.0 * ssq) / (mu - 1)   # x2 to count ordered pairs
    if n == 0 or len(all_vals) < 2:
        return None
    Do = s_obs / n

    # expected disagreement: mean squared diff over all value pairs in the pool.
    vals = np.array(all_vals)
    n = vals.size
    # sum of squared pairwise diffs = 2*n*sum(x^2) - 2*(sum x)^2  ... use variance
    De = np.sum((vals[:, None] - vals[None, :]) ** 2) / (n * (n - 1))
    if De == 0:
        return 1.0
    return float(1.0 - Do / De)


def pivot(df: pd.DataFrame, raters: list[str]) -> np.ndarray:
    """rows=raters, cols=items matrix of scores for the given rater subset."""
    sub = df[df["rater"].isin(raters)]
    wide = sub.pivot_table(index="rater", columns="item_id",
                           values="score", aggfunc="mean")
    wide = wide.reindex(raters)
    return wide.to_numpy()


def pair_stats(df: pd.DataFrame, r1: str, r2: str) -> dict:
    """MAE and agreement between two raters on items they both scored."""
    a = df[df.rater == r1].set_index("item_id")["score"]
    b = df[df.rater == r2].set_index("item_id")["score"]
    common = a.index.intersection(b.index)
    if len(common) == 0:
        return {"n": 0}
    da, db = a.loc[common].to_numpy(), b.loc[common].to_numpy()
    diff = np.abs(da - db)
    return {
        "n": int(len(common)),
        "mae": float(diff.mean()),
        "exact": float((diff == 0).mean()),
        "within1": float((diff <= 1).mean()),
    }


def analyze(df: pd.DataFrame):
    raters = sorted(df.rater.unique())
    types = df.drop_duplicates("rater").set_index("rater")["rater_type"].to_dict()
    llm = [r for r in raters if types.get(r) == "llm"]
    humans = [r for r in raters if types.get(r) == "human"]
    dims = sorted(df.dimension.unique())

    print(f"Raters: {raters}  (LLM: {llm}, human: {humans})")
    print(f"Dimensions: {dims}\n")

    def alpha_for(subdf, raters_subset):
        if len(raters_subset) < 2:
            return None
        return krippendorff_alpha_interval(pivot(subdf, raters_subset))

    print("=== Krippendorff's alpha (interval), per dimension ===")
    header = f"{'dimension':24s} {'judge-vs-human':>15s} {'human-vs-human':>15s}"
    print(header)
    for dim in dims + ["ALL"]:
        d = df if dim == "ALL" else df[df.dimension == dim]
        jh = alpha_for(d, llm + humans) if (llm and humans) else None
        hh = alpha_for(d, humans) if len(humans) >= 2 else None
        fmt = lambda x: "  n/a" if x is None else f"{x:+.3f}"
        print(f"{dim:24s} {fmt(jh):>15s} {fmt(hh):>15s}")

    if llm and humans:
        print("\n=== Judge vs each human: error + agreement (ALL dims pooled) ===")
        for j in llm:
            for h in humans:
                s = pair_stats(df, j, h)
                if s["n"]:
                    print(f"  {j} vs {h}: n={s['n']}  MAE={s['mae']:.2f}  "
                          f"exact={s['exact']:.0%}  within1={s['within1']:.0%}")

    print("\nRead: judge-vs-human alpha at or above human-vs-human means the judge "
          "is as consistent as a second human coder. Alpha >= .80 is strong, "
          ".67-.80 tentative. If it's low, add human-scored few-shot exemplars "
          "to the judge prompt and re-run.")


def make_demo() -> pd.DataFrame:
    """Synthesize plausible ratings: a judge, two humans, modest noise."""
    rng = np.random.default_rng(0)
    dims = ["reasoning_quality", "engagement", "constructive_stance"]
    rows = []
    for i in range(40):
        item = f"p{i//3}_r{i%3+1}"
        for dim in dims:
            truth = rng.integers(1, 6)
            rows.append(dict(item_id=item, dimension=dim, rater="judge",
                             rater_type="llm",
                             score=int(np.clip(truth + rng.integers(-1, 2), 1, 5))))
            for h in ("coderA", "coderB"):
                rows.append(dict(item_id=item, dimension=dim, rater=h,
                                 rater_type="human",
                                 score=int(np.clip(truth + rng.integers(-1, 2), 1, 5))))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="long-format ratings CSV")
    ap.add_argument("--demo", action="store_true", help="run on synthesized ratings")
    args = ap.parse_args()
    if args.demo:
        df = make_demo()
        print("(demo mode: synthesized judge + 2 human coders)\n")
    elif args.csv:
        df = pd.read_csv(args.csv)
    else:
        ap.error("provide --csv or --demo")
    analyze(df)


if __name__ == "__main__":
    main()
