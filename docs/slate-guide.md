# Slate guide: exports in, scorecard out

For the Slate admin. Covers what to export, how to keep it privacy-safe, and how to rebuild the
scorecard inside Slate. Field and object names vary by Slate instance, so treat names below as
descriptions, not exact Slate labels.

## 1. Exports

Pull once for Fall 2024, 2025 and 2026 (finished cycles) and once for Fall 2027 (in progress).
Traditional first-year only. Include everyone who inquired, not just applicants.

### A. People export: one row per student per entry term

| Column | What it is |
|---|---|
| Study ID | Random ID (see section 2). Not the Slate ID or student ID |
| Entry Term | e.g. "Fall 2025" |
| Student Type | First-year / transfer, so the filter can keep first-years |
| Inquiry Date | Usually the record's created date |
| First Source | Origin source |
| Application Submitted Date | |
| Application Status | Including denied / withdrawn / incomplete-closed |
| Admit Date | Admit decision release date |
| Deposit Date | |
| Enrolled at Census | Y/N. Usually comes back from the registrar; needed for past cohorts |
| First Campus Visit Date, Campus Visits | Attended, not just registered |
| HS GPA, Test Score (SAT equiv) | Blank test score is fine (test-optional) |
| Intended Major, Religious Affiliation | |
| Athletic Interest, Legacy | Y/N |
| State, Distance (mi) or Zip | Distance from campus if you can calculate it; otherwise 5-digit zip |
| FAFSA Received Date | Optional. Skip if Slate doesn't have it |
| Sex, Race/Ethnicity, First Generation | Optional. Used only to check accuracy across groups, never as inputs |

**Not needed:** aid amounts, names, emails, phones, addresses, dates of birth.

### B. Activity export: one row per engagement activity

Three columns: `Study ID`, `Activity Type`, `Activity Date`. Most likely this is several Slate
queries (one per source), each with a literal column for the type, stacked together or saved as
separate files:

| Activity Type value | Source |
|---|---|
| Email Click | Deliver message link clicks |
| Email Open | Deliver opens (used by the Python models only; not in the scorecard) |
| Web Visit | Pings / tracked web visits |
| Event Attended | Event or form registrations marked attended (excluding the campus visit if it's already in A) |
| Counselor Interaction | Interactions: calls, texts answered, meetings |
| Portal Login | Applicant status portal logins |

Dates are the whole point here: the model rebuilds what each student had done by a given day.
If a source can't give per-activity dates, leave it out rather than sending lifetime counts.
To rename or add types, edit `data.activity.types` in `config/config.yaml`.

### Ongoing: monthly snapshot

Schedule the people export for the live cycle monthly, saved somewhere MVNU-controlled. Fields
that get overwritten (GPA, major, status) are captured as they were, and next year's model gets
true point-in-time history.

## 2. Privacy setup

1. In Slate, generate a random Study ID per person (or have someone outside admissions do it)
   and keep the Study ID ↔ Slate ID key **inside Slate or a restricted MVNU location only**.
2. Export with Study ID only. Drop every direct identifier.
3. Run the pipeline on an MVNU-managed computer. Data stays in `data/raw/`, which git ignores.
4. Scores come back keyed by Study ID; the admin maps them back using the key.
5. Clear the project with the registrar (FERPA) and IT/data governance before the first pull.

## 3. Building the scorecard in Slate

`python -m scoring train` writes `outputs/slate_scorecard.csv`: one row per stage, feature, band
and points. There are three scorecards because the question changes by stage:

| Use this scorecard | For records that are | Answers |
|---|---|---|
| Inquiry to Application | inquiries with no application | how likely to apply |
| Application to Admit | submitted, not yet admitted, not closed | how likely to complete and be admitted |
| Admit to Enroll | admitted, not deposited | how likely to enroll |

For each feature:

1. **Calculate the value as of today.** Counts like "email clicks in the last 90 days" are a
   subquery count with a date filter. "Days from admit to term start" is a date difference.
   "Days since last activity" is today minus the latest activity date.
2. **Map the value to its band and points.** Bands are written as "2–3" (inclusive) or
   "50 to under 100" (lower bound included, upper excluded). "Missing" / "No score" /
   "No activity yet" are the blank-value bands. Categories not listed get the "Other" row,
   or 0 if there's no Other row.
3. **Add up the points** for the scorecard matching the record's stage, and store the total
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
