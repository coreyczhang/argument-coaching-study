# e18 analysis

Preregistered analysis pipeline for the argument-coaching study. Built and
validated on simulated data before launch, so analysis is push-button once the
real export exists.

## Files

- **`prereg_model.py`** — the core. Fits the preregistered mixed model
  `composite ~ condition*round + (1|participant)` and gets a 95% CI on the
  condition-by-round interaction by a participant (cluster) bootstrap,
  10,000 resamples. The bootstrap uses the OLS-equivalent slope (validated to
  machine precision against the mixed model) so 10k resamples are feasible.
- **`simulate_and_validate.py`** — generates data with a known effect and
  confirms the pipeline recovers it; `--power` runs a Monte-Carlo power and
  false-positive sweep.
- **`judge_validation.py`** — Krippendorff's alpha (interval) of the LLM judge
  vs. human coders, benchmarked against human-vs-human agreement. Self-contained
  alpha implementation (matches the canonical interval value 0.811).
- **`analyze_prereg.py`** — runs H1 + H2 on the real study export (push-button).
- `analyze_e18.py` — older descriptive DiD + trajectory plot (kept).

## Quick start

```bash
# prove the stats work and recover a known effect
python simulate_and_validate.py --n-boot 10000

# power at the planned sample size (30/condition)
python simulate_and_validate.py --power --n-per 30 --effect 0.30 --reps 200

# judge-vs-human agreement (demo data; swap --demo for --csv ratings.csv)
python judge_validation.py --demo

# on launch day, against the real export:
python analyze_prereg.py --file e18_export.json --n-boot 10000 --out results.txt
```

## Validation results (simulated)

- Recovery: a true per-round effect of +0.30 is recovered (point +0.168 on the
  composite 1–5 scale, 95% CI excludes 0).
- **Power: ~92%** to detect a +0.30 per-round effect at 30 participants/condition.
- False-positive rate under the null: ~4.5% (well-calibrated vs. nominal 5%).
- Judge-validation alpha matches the canonical interval reference (0.811).

This supports keeping N = 30/condition (60 total, 180 round-observations) in
AsPredicted Q7.

## Ratings CSV format (for `judge_validation.py --csv`)

Long format, one row per rater × item × dimension:

```
item_id,dimension,rater,rater_type,score
p12_r2,reasoning_quality,judge,llm,4
p12_r2,reasoning_quality,coderA,human,4
p12_r2,reasoning_quality,coderB,human,3
```
