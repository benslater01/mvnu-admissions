# Slate guide: exports in, scorecard out

For the Slate admin. Covers what to export, how to keep it privacy-safe, and how to rebuild the
scorecard inside Slate. Field and object names vary by Slate instance, so treat names below as
descriptions, not exact Slate labels.

## 1. Exports

The exact queries and column names are in [slate-query-spec.md](slate-query-spec.md): one people
query (one row per student) and one query per engagement activity type (one row per activity).
Pull once now for Fall 2024–2027.

**Ongoing:** schedule the people query for the live cycle monthly, saved somewhere MVNU-controlled.
Fields that get overwritten (GPA, major, status) are captured as they were, and next year's model
gets true point-in-time history.

## 2. Privacy setup

1. Export with the Slate ID; `scripts/prepare_exports.py` replaces it with a random Study ID on an
   MVNU machine and writes the Study ID ↔ Slate ID key to a restricted location you choose,
   outside the project folder.
2. Don't export names, contact details, addresses, birth dates or aid (the spec lists them). The
   prep script also drops anything that looks like an identifier, converts zip to miles and drops zip.
3. Run the pipeline on an MVNU-managed computer. Data stays in `data/raw/`, which git ignores.
4. Scores come back keyed by Study ID; the admin maps them back using the key.
5. Clear the project with the registrar (FERPA) and IT/data governance before the first pull.

## 3. Building the scorecard in Slate

`python -m scoring train` writes `outputs/slate_scorecard.csv`: one row per stage, feature, band
and points. There are three scorecards because the question changes by stage:

| Use this scorecard | For records that are | Answers |
|---|---|---|
| Inquiry to Application | inquiries with no application | how likely to apply |
| Application to Enrollment | submitted, not deposited, not closed (admitted or not) | how likely to enroll |
| Deposit to Enrollment (melt) | deposited, not withdrawn | how likely to show up; low scores are melt risk |

For each feature:

1. **Calculate the value as of today.** Counts like "email clicks in the last 90 days" are a
   subquery count with a date filter. "Days from deposit to term start" is a date difference.
   "Days since last activity" is today minus the latest activity date.
2. **Map the value to its band and points.** Bands are written as "2–3" (inclusive) or
   "50 to under 100" (lower bound included, upper excluded). "Missing" / "No score" /
   "No activity yet" are the blank-value bands. Categories not listed get the "Other" row,
   or 0 if there's no Other row.
3. **Feeder school index** needs one lookup: `outputs/slate_feeder_schools.csv` gives each HS CEEB
   code's index (1.0 = a school whose applicants enroll at the average applicant rate). Load it into Slate
   (a lookup table or a field on the school record), and give blank or unlisted codes 1.0.
   **Source group** works the same way: `outputs/slate_source_groups.csv` maps every Trad Origin
   Source to its group. New sources that aren't listed get the "Other" row.
   **Other Christian denomination** is yes when Denomination is filled, isn't Nazarene, and isn't
   one of `denomination_not_christian` in `config/config.yaml` (Other, No Preference, non-Christian
   faiths). Blank is no.
4. **Add up the points** for the scorecard matching the record's stage, and store the total
   (0–100) and tier in a field counselors can see, filter on and put in queries.

Whether that's done as rules, query formula exports feeding a scheduled upload, or something
else is your call; the scorecard is the same either way. A nightly refresh is plenty.

**Tiers** are listed in the model report for each scorecard (e.g. A: 51+, B: 44+ ...). They're
quintiles of past students, so roughly 20% of a typical pool lands in each.

### Check the build before anyone uses it

`python -m scoring score` also writes `outputs/slate_scorecard_check_<stage>.csv`: every scored student's
band and points per feature, plus total and tier, as Python calculates them. Pick ~50 Study IDs
across stages, compare with what Slate shows, and fix any row that doesn't match exactly.
Mismatches are almost always band edges (≥ vs >) or date windows.

## 4. Refresh

- **Retrain once a year** after fall census adds a new finished cohort. Update the points in Slate
  from the new `slate_scorecard.csv` and rerun the check.
- The Python pipeline (`python -m scoring run`) is still the tool for the **class projection**:
  calibrated to a specific point in the cycle and adding up to a headcount. The Slate score is
  for **ranking and prioritizing** students; don't sum Slate points into a forecast.

## Loading scores by SFTP

`python -m scoring slate-upload --key KEY.csv` writes `application_predictor_YYYY-MM-DD.csv`,
`enrollment_predictor_YYYY-MM-DD.csv` and `melt_predictor_YYYY-MM-DD.csv`. In the melt file a low
score means high melt risk (Probability is the chance the student shows at census). Set up one
source format per file:

- **Match on Slate ID** (the person GUID). Turn off record creation so a bad row can't make a new person.
- **Fields:** Score and Probability as numbers, Tier as a prompt (A-E), Helping, Hurting and Score Date
  as text/date, Score Change as a number. Use separate fields per file (for example
  `Application Predictor Score`, `Enrollment Predictor Score` and `Melt Predictor Score`) so one load doesn't overwrite another.
- **Overwrite** existing values, and use a filename pattern (`application_predictor_*.csv` and so on) so the
  dated files pick up automatically.
- A student who moves stages drops out of one file and lands in the other; their old field keeps its
  last value. Filter views on Score Date, or clear the field in a rule when the stage changes.
