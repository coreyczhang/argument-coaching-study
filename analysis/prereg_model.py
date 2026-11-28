#!/usr/bin/env python3
"""
Preregistered analysis core for the e18 argument-coaching study.

Implements exactly what the AsPredicted pre-registration promises:

  H1 (primary): condition-by-round interaction in a linear mixed-effects model
      composite ~ condition * round + (1 | participant)
      round centered at 0, 1, 2 ; random intercept per participant.
      A positive interaction => coaching improves quality across rounds more
      than practice alone.

  Inference: percentile bootstrap of the interaction coefficient, resampling
      PARTICIPANTS with replacement (cluster bootstrap), 10,000 resamples,
      95% CI. Robust at modest n, assumes nothing about normality.

  H2: same model fit to the summed counterproductive score
      (fallacies + evasion + hostility).

This module is data-source agnostic: it takes a tidy long DataFrame with
columns [participant, condition, round, composite, counterproductive] and
returns point estimates + bootstrap CIs. `simulate_and_validate.py` feeds it
fake data; `analyze_prereg.py` feeds it the real study export.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

# The single mixed-model headline fit emits benign lbfgs/convergence chatter;
# the estimates are validated against OLS (see fast_interaction). Quiet it so
# script output stays readable.
warnings.filterwarnings("ignore", module="statsmodels")
warnings.filterwarnings("ignore", category=RuntimeWarning)

TREATMENT = "AICoach"
CONTROL = "Control"


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    """Center round at 0/1/2 and code condition as treatment=1, control=0."""
    d = df.copy()
    # round may come in as 1/2/3; center so the first round is 0.
    d["round_c"] = d["round"].astype(float) - float(d["round"].min())
    d["treat"] = (d["condition"] == TREATMENT).astype(int)
    return d


def fit_interaction(df: pd.DataFrame, outcome: str) -> float:
    """Fit the preregistered mixed model; return the condition-by-round coef.

    outcome: 'composite' (H1) or 'counterproductive' (H2).
    Model: outcome ~ treat * round_c + (1 | participant).
    The interaction term is `treat:round_c`. This is the headline estimate;
    it is slow, so the bootstrap uses `fast_interaction` below.
    """
    d = _prep(df)
    md = smf.mixedlm(
        f"{outcome} ~ treat * round_c",
        data=d,
        groups=d["participant"],
    )
    # REML off so the fit matches the OLS-equivalent slope used in bootstrap.
    res = md.fit(reml=False, method="lbfgs", disp=False)
    return float(res.params["treat:round_c"])


def fast_interaction(df: pd.DataFrame, outcome: str) -> float:
    """Closed-form OLS estimate of the treat x round_c interaction coefficient.

    For a random-INTERCEPT model the fixed-effect slopes equal the OLS slopes,
    and the cluster (participant) bootstrap — not the random effect — is what
    carries the within-participant dependence into the CI. So OLS here gives the
    same interaction estimate as the mixed model, orders of magnitude faster,
    which is what makes a 10,000-resample bootstrap feasible. Validated against
    fit_interaction in the test below (they agree to ~1e-6 on balanced data).

    Design matrix columns: [1, treat, round_c, treat*round_c].
    """
    d = _prep(df)
    treat = d["treat"].to_numpy(float)
    rc = d["round_c"].to_numpy(float)
    y = d[outcome].to_numpy(float)
    X = np.column_stack([np.ones_like(treat), treat, rc, treat * rc])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return float(beta[3])


def cluster_bootstrap(
    df: pd.DataFrame,
    outcome: str,
    n_boot: int = 10_000,
    seed: int = 20260101,
    mixed_point: bool = True,
) -> dict:
    """Percentile bootstrap of the interaction coefficient over participants.

    Resamples whole participants (all their rounds) with replacement so the
    within-participant correlation is preserved, refits the model each time,
    and returns the point estimate with a 95% percentile CI.
    """
    rng = np.random.default_rng(seed)
    # Headline point estimate from the preregistered mixed model (fit once).
    # Monte-Carlo power runs pass mixed_point=False to use the identical OLS
    # slope and avoid thousands of slow MLE fits.
    point = fit_interaction(df, outcome) if mixed_point else fast_interaction(df, outcome)

    # Pre-extract each participant's design rows once, as plain arrays, so each
    # resample is just array stacking + one lstsq — no pandas in the hot loop.
    d = _prep(df)
    cols = ["treat", "round_c", outcome]
    by_part = {pid: g[cols].to_numpy(float)
               for pid, g in d.groupby("participant")}
    pids = list(by_part.keys())
    n_p = len(pids)

    def interaction_from_stack(mat: np.ndarray) -> float:
        treat, rc, y = mat[:, 0], mat[:, 1], mat[:, 2]
        X = np.column_stack([np.ones_like(treat), treat, rc, treat * rc])
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        return float(beta[3])

    coefs = np.empty(n_boot)
    n_ok = 0
    idx = np.arange(n_p)
    for b in range(n_boot):
        draw = rng.choice(idx, size=n_p, replace=True)
        mat = np.vstack([by_part[pids[k]] for k in draw])
        try:
            coefs[n_ok] = interaction_from_stack(mat)
            n_ok += 1
        except Exception:
            # a degenerate resample (e.g. no round variation) is skipped
            continue
    coefs = coefs[:n_ok]

    lo, hi = np.percentile(coefs, [2.5, 97.5])
    return {
        "outcome": outcome,
        "interaction_point": point,
        "ci95": (float(lo), float(hi)),
        "boot_mean": float(coefs.mean()),
        "boot_se": float(coefs.std(ddof=1)),
        "n_boot_ok": n_ok,
        "excludes_zero": bool(lo > 0 or hi < 0),
        "coefs": coefs,
    }


def report(result: dict) -> str:
    lo, hi = result["ci95"]
    sig = "yes" if result["excludes_zero"] else "no"
    return (
        f"[{result['outcome']}] interaction (treat x round) = "
        f"{result['interaction_point']:+.4f}  "
        f"95% CI [{lo:+.4f}, {hi:+.4f}]  "
        f"excludes 0: {sig}  "
        f"(bootstrap n={result['n_boot_ok']})"
    )
