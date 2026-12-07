# Slate query spec

Matches the Enrollment Scoring Project data request. Name each export column exactly as below
(Slate uses the export name as the CSV header). Header matching ignores capitalization; to use a
different name, edit `data.column_map` in `config/config.yaml`.

CSV, one header row. Dates in any standard format. Yes/no fields as Y or N.

Terms: Fall 2024, Fall 2025, Fall 2026 (finished classes) and Fall 2027 (current pool). FTF only.

## Export 1: People (one row per student)

Person base, so inquiries who never applied are included. Keep denied, withdrawn and melted
students. Where someone has more than one application or decision, use the one for that entry
term and the earliest date.

| Column name | What goes in it | Used for |
|---|---|---|
| Slate ID | Person reference ID | Replaced with a random Study ID by the prep script |
| Entry Term | e.g. Fall 2025 | Cohort |
| Admit Type | FTF | Population filter |
| Trad Origin Source | | Source points |
| Origin Source Date | | Inquiry date: snapshot timing |
| Application Submitted Date | Blank if they never applied | Stage and timing |
| Application Status | Must show **Enrolled** for students who enrolled (see below) | Outcome, closed apps |
| Admit Date | | Stage and timing |
| Deposit Date | | Stage |
| Visited Campus? | Personal Visit, MVNYou Monday or Preview Day; Y/N | Fallback only |
| Visit Date (if applicable) | | Visited, as of each snapshot |
| HS CEEB Code | | Feeder school index |
| HS GPA | | |
| Intended Major | | |
| Tagged Athlete? | Y/N | |
| Tagged Nazarene? | Y/N | |
| CCP App Exists | Y/N | |
| TEMPAS Alumni? | Y/N | |
| TEMPAS Pastor? | Y/N | |
| State | Two-letter home state | Ohio resident |
| Zip | Five-digit home zip | Miles from campus (then deleted) |
| FAFSA Received Date | Blank if not received | FAFSA filed, as of each snapshot |

**Who enrolled.** The model learns from who actually showed up, so it needs that for 2024–2026.
It uses Application Status = Enrolled (`data.enrolled_statuses` in the config). An
`Enrolled at Census` Y/N column would take priority if one were added; with neither, it falls back
to deposits, which ignores summer melt. The prep script prints enrolled counts per class so you can check which one
it used.

**Visits.** Visited Campus? has no date, so it can't be lined up with a point in the cycle. The
model uses Visit Date instead; Y with no date counts as not visited (the prep script reports how
many).

## Export 2: Activity (one row per activity)

One query per activity type, each with the same three columns: **Slate ID**, **Activity Type**
(the fixed value below) and **Activity Date**. Same filters as Export 1, no date limit. Each
activity with its date, not a total.

| Activity Type | What counts | Model feature |
|---|---|---|
| Email Click | Each link clicked in a Deliver email | Email clicks |
| Email Open | Each email opened | Email opens (projection only, not the Slate score) |
| Web Ping | Each tracked status page visit (pings) | Status page visits |
| Event Attended | Each event attended, of any type | Events attended |
| Phone Calls | Phone call interactions, excluding left voicemail and number disconnected | Phone calls |
| SMS Messages | SMS interactions from OpenPhone and Slate Texting; student interactions only, not messages created internally (OpenPhone texting codes matter here) | Text messages |

## Don't export

Names, emails, phone numbers, street address or city, date of birth, SSN, parent or guardian
information, high school name, financial aid amounts, notes or comments. The prep script drops
columns that look like these, but it's better if they're never exported.

## After exporting

On an MVNU machine, from this project folder:

```bash
python scripts/prepare_exports.py --people people.csv --activity act_*.csv --current-term "Fall 2027" --zip-centroids 2023_Gaz_zcta_national.txt --key-out /secure/location/study_id_key.csv
```

Then set `data.files` to `data/raw/people_history.csv` and `data.activity.files` to
`data/raw/activity.csv` in the config, and run:

```bash
python -m scoring run --input data/raw/people_current.csv --activity data/raw/activity.csv
```
