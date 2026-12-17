# MVNU enrollment prediction

Predictive scoring for traditional first-year recruitment, built from past cohorts in Slate.
It produces two things:

1. **Slate scorecards.** Points tables (0–100) that Slate can calculate itself, so every inquiry,
   applicant and deposit carries a live score counselors can sort by.
   See [docs/slate-guide.md](docs/slate-guide.md) for exports, privacy setup and the Slate build.
2. **Class projection.** Python models that estimate how many current students will enroll,
   broken out by stage, with per-student probabilities and reasons.

Three scores, each answering one question:

| Score | Who gets scored | Predicts |
|---|---|---|
| Inquiry → Application | inquiries who haven't applied | will they apply? |
| Application → Enrollment | applicants who haven't deposited, admitted or not | will they enroll at census? |
| Deposit → Enrollment (melt) | deposited students | will they actually show up? A low score is melt risk. |

No financial aid data is used; Slate doesn't have it.

## How it avoids the usual traps

**Snapshot training.** A December score has to be learned from December, not from end-of-season data. For each past cohort the pipeline rebuilds the funnel as it stood that many days before term start: who had inquired, applied, been admitted or deposited, and what they'd clicked, visited or attended by then. Anything after that day is hidden.

**One scorecard for the whole year.** A Slate score doesn't know what month it is, so the scorecards are trained on several snapshots (late October through June) stacked together. The report shows they hold up at each point in the cycle.

**Engagement that can't backfire.** Lifetime activity counts pile up the longer someone sits at a stage, which makes stalled applicants look engaged. The applicant and deposit scorecards use last-90-day counts, and engagement is constrained so doing more never costs points. Email opens are left out of the scorecard because privacy features open mail automatically; clicks are used instead.

**Headline projection: pace.** The class projection carries last year's same-date results forward: last year's inquiry-stage enrollee count, and its applicant and deposit conversion rates at the same date, plus the average late adds. In the Fall 2025 and 2026 backtests (`scripts/backtest_projection.py`, five snapshots each) it missed by 3.9% on average and 8% at most; summing the model's student probabilities missed by 13%. The model still ranks students for Slate and shows where this year's engagement differs. Set `model.headline: model` to switch.

**Honest validation.** Everything trains on the older cohorts and is tested on the newest one it never saw. The report also backtests the class projection: "standing in December 2025, what would we have projected for Fall 2026?"

**No leakage, no demographics.** Deposit, housing and orientation can't be inputs. Sex, race/ethnicity and first-gen status are never inputs either; they're only used to check accuracy across groups.

## Running it

Export from Slate as described in [docs/slate-query-spec.md](docs/slate-query-spec.md), then de-identify on an MVNU machine (writes to `data/raw/`, which is gitignored: **never commit student records**):

```bash
python scripts/prepare_exports.py --people people.csv --activity act_*.csv --current-term "Fall 2027" --zip-centroids 2023_Gaz_zcta_national.txt --key-out /secure/location/study_id_key.csv
```

Point `data.files` at `data/raw/people_history.csv` and `data.activity.files` at `data/raw/activity.csv` in `config/config.yaml`. Then:

```bash
pip install -r requirements.txt
```

```bash
python -m scoring run --input data/raw/people_current.csv --activity data/raw/activity.csv
```

Outputs land in `outputs/` (gitignored):

| File | What it's for |
|---|---|
| `model_report.html` | validation, backtest, charts, drivers, fairness check, scorecards |
| `slate_scorecard.csv` | the points tables to build in Slate |
| `slate_feeder_schools.csv` | feeder school index by HS CEEB code, to load into Slate |
| `slate_scorecard_check_<stage>.csv` | Python's points per student, to verify the Slate build |
| `scored_current_cycle.csv` | per-student probability, tier and reasons |
| `class_projection.csv` | projected enrollees by stage |
| `projection_scenarios.csv` | the projection four ways: pace (the headline), model, model with recent-year melt and late adds, pace with applicants by origin source |
| `projection_backtest.csv` | from `scripts/backtest_projection.py`: each method's miss on past classes at five points in the cycle |

The projection guards itself against list loads unlike anything it has seen: if an origin source's
inquiry pool is more than twice its largest past pool at the same date, those inquiries are projected
at the source's historical rate (scores are unchanged). Late enrollees are an average count per class,
not a share of the funnel, so purchased-name volume doesn't swing them.

### Pushing scores to Slate

```bash
python -m scoring slate-upload --key /secure/location/study_id_key.csv
```

Writes three dated files to `outputs/slate_upload/` for Slate SFTP source formats:
`application_predictor_YYYY-MM-DD.csv` (inquiries), `enrollment_predictor_YYYY-MM-DD.csv`
(applicants not yet deposited) and `melt_predictor_YYYY-MM-DD.csv` (deposited students; Probability
is the chance they show at census, so a low score means high melt risk). Columns: Slate ID, Score (percentile within the stage, 1-100),
Probability (chance of the next step, in percent), Tier, Score Change (vs the previous file),
Helping and Hurting (top three reasons each), Score Date. No Study IDs or other fields go in.
It writes nothing if any student is missing from the key, a Slate ID repeats, a score is out of
range, or a file's row count moved more than 10% (and more than 25 rows) since the last one (`--max-swing`, `--force`).
Re-export with `--key-in` before scoring so new students get Study IDs in the key.

`train` and `score` also run separately. `--as-of` defaults to today. Retrain the scorecards once a year after census; retrain the projection whenever you score at a different point in the cycle (it takes seconds).

## Neighborhood income (optional feature)

`scripts/neighborhood_income.py` adds ACS 5-year neighborhood estimates (median household income,
poverty, homeownership, bachelor's share) by block group, falling back to tract and then ZIP (ZCTA).
It needs a free Census API key in `CENSUS_API_KEY`. Block groups need street addresses sent to the
Census geocoder (`--geocode`), which requires FERPA/data-governance approval first; without it,
records get ZIP-level values. These are neighborhood estimates, not family income: use them for
yield, aid-budget and outreach models, never admit decisions, and run a disparate-impact check
before deploying a model that uses them.

The applicant (Application to Enrollment) stage uses one of them, `nbhd_income_pctile`: block-group
median income ranked within the student's state, 0-100, joined by Study ID from
`data.neighborhood.file`. In the Fall 2025/2026 backtests ZIP-level income didn't help and block-group
income helped the applicant stage slightly (log loss 0.2870 to 0.2860); the inquiry and melt
stages got worse with it, so they leave it out. If the file is missing the feature is skipped.
It is left out of the Slate scorecards (`scorecard.drop`). The applicant scores sent by
`slate-upload` do include it, and its reason text can appear under Helping or Hurting.

## Trying it on sample data

Synthetic records (not real students) shaped like Slate exports:

```bash
python scripts/make_sample_data.py
```

```bash
python -m scoring run --config config/sample.yaml --as-of 2026-12-03 --input data/sample/current_fall2027.csv --activity data/sample/activity_fall2027.csv
```

```bash
python -m pytest -q
```

## Layout

```
config/config.yaml           column mapping, activity types, stages, scorecard bands
docs/slate-query-spec.md     exactly what to export from Slate
docs/slate-guide.md          privacy, building and checking the scorecard in Slate
scripts/prepare_exports.py   de-identifies raw Slate exports (random IDs, zip to miles)
scoring/data.py              loading, snapshot features, engagement counts
scoring/modeling.py          stage models, holdout validation, backtest, reason codes
scoring/scorecard.py         points scorecards for Slate
scoring/score.py             scoring a live cycle, class projection
scoring/report.py            HTML report
scripts/make_sample_data.py  synthetic data generator
tests/                       leakage, engagement, scorecard and end-to-end tests
```
