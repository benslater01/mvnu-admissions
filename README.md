# MVNU enrollment prediction

Predictive scores for traditional first-year recruitment, built from past cohorts.
Three stage models, each answering one question:

| Stage | Who gets scored | Predicts |
|---|---|---|
| Inquiry → Application | open inquiries | will they apply? |
| Application → Admit | pending applicants | will they be admitted (complete the file)? |
| Admit → Enroll (yield) | admits who haven't deposited | will they enroll at census? |

Each person gets a 0–100 stage score, an A–E tier (quintiles), a probability of enrolling, and plain-English reasons ("Visited campus; Distance: 24 mi" helping, "Net price: $31,000" hurting). Adding up everyone's probability gives a projected class, broken out by stage.

## How it avoids the usual traps

**Snapshot training.** A December score has to be learned from December, not from end-of-season data. For each past cohort the pipeline rebuilds the funnel as it stood the same number of days before term start: who had inquired, applied, been admitted or deposited by then, and whether they had visited or filed the FAFSA yet. Anything after that day is hidden from the model. Retrain whenever you score at a different point in the cycle (monthly is plenty; it takes seconds).

**Honest validation.** Models train on the older cohorts and get tested on the newest one they never saw. The report also backtests the whole class projection: "standing in December 2025, what would we have projected for Fall 2026?" against what actually happened.

**No leakage, no demographics.** Deposit, housing and orientation can't be inputs (config `never_features`). Sex, race/ethnicity and first-gen status are never inputs either; they're only used to check the model works equally well across groups.

**Simple when the data is thin.** Logistic regression and gradient boosting are both tried and the better one on the holdout cohort wins. If a stage has too few people on the snapshot day (e.g. pending apps in December), it falls back to the historical rate instead of fitting noise.

## Using your real data

1. Export one row per prospect per entry term from Slate/your CRM for the last 3 fall cohorts (completed cycles), plus a second export of the current cycle. Columns it can use are listed in `config/config.yaml` under `column_map`. Only `id` and `entry_term` are required, but dates matter most: inquiry, application, admit, deposit, first visit and FAFSA received dates make snapshot training work.
2. Save the files in `data/raw/`. **This folder is gitignored. Never commit real student records.**
3. In `config/config.yaml`, point `data.files` at them and edit `column_map` so each name on the left points at your export's header. Delete lines for columns you don't have.
4. Run:

```bash
pip install -r requirements.txt
```

```bash
python -m scoring run --as-of 2026-12-03 --input data/raw/current_cycle.csv
```

Outputs land in `outputs/` (also gitignored):

- `model_report.html`: validation, backtest, lift and calibration charts, drivers, fairness check
- `scored_current_cycle.csv`: one row per person with stage score, tier, `p_enroll`, and reasons
- `class_projection.csv`: projected enrollees by current stage
- `model_bundle.joblib`: the trained models

`train` and `score` also run separately. `--as-of` defaults to today.

## Trying it on sample data

`data/sample/` holds synthetic records (not real students) shaped like a CRM export, so you can see everything working:

```bash
python scripts/make_sample_data.py
```

```bash
python -m scoring run --as-of 2026-12-03 --input data/sample/current_fall2027.csv
```

```bash
python -m pytest -q
```

## Things worth adding once real data is in

- **Zip code → distance.** If the export has zip but not distance, add latitude/longitude per zip (free Census ZCTA centroid file) and the pipeline computes miles from campus.
- **Engagement with dates.** Email opens, event RSVPs and portal logins are strong signals but only usable if each has a timestamp, so the snapshot can hide future activity.
- **More cohorts.** Three years is a workable minimum. Each added year makes the holdout test and the small early-cycle stages more reliable. COVID-era cohorts (Fall 2020–21) are probably worth leaving out.
- **Net price detail.** Yield models at small private schools usually lean heavily on aid. If packaging dates are available, gate them like visits.

## Layout

```
config/config.yaml        column mapping, stage definitions, feature lists
scoring/data.py           loading, column mapping, snapshot feature engineering
scoring/modeling.py       training, holdout validation, backtest, drivers, reason codes
scoring/score.py          scoring a live cycle and projecting the class
scoring/report.py         HTML report
scripts/make_sample_data.py  synthetic data generator
tests/                    leakage, mapping, and end-to-end tests
```
