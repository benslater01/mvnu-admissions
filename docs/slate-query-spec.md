# Slate query spec

Exactly what to export. **Name each export column exactly as written in the "Column name" lists
below** (Slate uses the export name as the CSV header); then no config changes are needed. Slate
field names differ by instance, so the "Where it usually lives" notes are pointers, not labels.

Everything is CSV, one header row. Dates in any normal format (MM/DD/YYYY is fine). Yes/no
fields as Y/N.

## Query 1: People (one row per student)

- **Base:** Person (records). Not Applications: inquiries who never applied have to be in it.
- **Filters:** entry term is Fall 2024, Fall 2025, Fall 2026 or Fall 2027; student type is
  first-year. No other filters: keep never-applied, denied, withdrawn and melted students.
- **One row per person.** Where a person has several applications or decisions, take the one for
  that entry term and the earliest date of each kind.

| Column name | What to put in it | Where it usually lives |
|---|---|---|
| Slate ID | Person reference ID or GUID | Person. Replaced with a random ID before anything leaves your machine |
| Entry Term | e.g. "Fall 2025" | Person or application entry term |
| Student Type | e.g. "First-Year" | Person or application |
| Inquiry Date | Date the record was created | Person created date |
| First Source | Earliest source | Sources (first by date) |
| Application Submitted Date | Blank if never applied | Application submitted date |
| Application Status | Text, e.g. Admitted / Denied / Withdrawn / Pending | Application status |
| Admit Date | Release date of the earliest admit decision | Decisions (admit codes) |
| Deposit Date | Earliest deposit or confirm date | Decisions (deposit/confirm) or payments |
| Enrolled at Census | Y/N. Blank for Fall 2027 | Matriculation field, or from the registrar |
| First Campus Visit Date | Earliest *attended* campus visit | Event/form registrations, status attended |
| Campus Visits | Count of attended visits | Same |
| HS GPA | Unweighted 4.0 scale if you have both | School / academic fields |
| Test Score (SAT equiv) | Blank if test-optional | Tests (best/superscore) |
| Intended Major | | Person or application |
| Religious Affiliation | | Person |
| Athletic Interest | Y/N | Person / sport interest |
| Legacy | Y/N | Relationships or legacy field |
| State | Two-letter home state | Address (state only) |
| Zip | 5-digit home zip | Address (zip only). Converted to miles, then dropped |
| FAFSA Received Date | Optional; leave the column out if Slate doesn't have it | FA import / ISIR |
| Sex | Optional, fairness check only | Person |
| Race/Ethnicity | Optional, fairness check only | Person (IPEDS race) |
| First Generation | Optional, fairness check only, Y/N | Person |

## Queries 2–7: Activity (one row per activity)

One query per activity type, all with the **same three columns**:

| Column name | What to put in it |
|---|---|
| Slate ID | Same ID as Query 1 |
| Activity Type | A literal (constant) value, exactly as in the table below |
| Activity Date | Date it happened |

- **Base:** the activity itself (one row per click, visit, interaction...), joined to the person.
- **Filter:** the joined person matches Query 1's filters (same terms, first-year). No date filter.

| Query | Activity Type value | What counts | Where it usually lives |
|---|---|---|---|
| 2 | Email Click | Each link click in a Deliver email | Deliver message tracking (clicks) |
| 3 | Email Open | Each email open | Deliver message tracking (opens) |
| 4 | Web Visit | Each tracked web/page visit | Pings |
| 5 | Event Attended | Each event attended, *excluding* the campus visits already in Query 1 | Event/form registrations, status attended |
| 6 | Counselor Interaction | Calls, texts replied to, meetings, counselor emails answered | Interactions |
| 7 | Portal Login | Each applicant status portal login | Portal or ping activity, if tracked |

If a type isn't tracked in your instance, skip that query; the model drops the feature. Don't
substitute lifetime totals for per-activity rows: the model needs the dates.

## Don't export

Names, emails, phone numbers, street address or city, date of birth, SSN, parent or guardian info,
high school name, financial aid amounts, notes or free-text comments. The prep script drops
columns that look like these as a safety net, but it's better if they're never exported.

## After exporting

On an MVNU machine, from this project folder:

```bash
python scripts/prepare_exports.py --people people.csv --activity act_*.csv --current-term "Fall 2027" --zip-centroids 2023_Gaz_zcta_national.txt --key-out /secure/location/study_id_key.csv
```

- `--zip-centroids` is the free Census ZIP Code Tabulation Areas Gazetteer file (search "Census
  Gazetteer files", ZCTA, national). It turns zip into miles from campus.
- `--key-out` must be outside the project folder. It's the only link from Study ID back to Slate.
- It prints people and enrollment counts per cohort. Check them against what you know (a cohort
  with 0 enrolled means census data is missing).

Then point the config at the prepared files (`data/raw/people_history.csv` for `data.files`,
`data/raw/activity.csv` for `data.activity.files`) and run:

```bash
python -m scoring run --input data/raw/people_current.csv --activity data/raw/activity.csv
```
