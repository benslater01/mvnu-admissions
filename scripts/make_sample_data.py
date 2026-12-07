"""Generate synthetic Slate-style exports (already de-identified, as prepare_exports.py writes them) for testing the pipeline.

Not real students. Writes to data/sample/:
  history_fall{2024,2025,2026}.csv    one row per person, completed cycles
  current_fall2027.csv                cycle in progress as of --today
  activity_fall{2024..2027}.csv       one row per engagement activity (id, type, date)
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SOURCES = ["Student Search", "Website", "College Fair", "Church/Pastor Referral", "Athletics",
           "Campus Visit", "Friend/Family", "Social Media"]
SOURCE_P = [0.36, 0.15, 0.11, 0.07, 0.10, 0.05, 0.09, 0.07]
SOURCE_APP = [-0.9, 0.3, -0.2, 0.9, 0.8, 1.2, 0.5, -0.3]
MAJORS = ["Nursing", "Business", "Education", "Ministry", "Psychology", "Biology", "Computer Science",
          "Undecided", "Communication", "Exercise Science", "Engineering", "Art"]
MAJOR_P = [0.17, 0.13, 0.11, 0.06, 0.09, 0.07, 0.06, 0.12, 0.05, 0.07, 0.04, 0.03]
OTHER_STATES = ["PA", "MI", "IN", "WV", "KY", "NY", "IL", "FL", "TX", "VA", "NC", "CA"]


# High schools are shared across cohorts; some send MVNU students year after year.
_school_rng = np.random.default_rng(123)
SCHOOLS = np.array([f"36{i:04d}" for i in _school_rng.choice(9999, 350, replace=False)])
SCHOOL_W = _school_rng.lognormal(0, 1.1, 350)
SCHOOL_W /= SCHOOL_W.sum()
SCHOOL_EFF = _school_rng.normal(0, 0.6, 350)


def sig(x):
    return 1 / (1 + np.exp(-x))


def cohort(year: int, n: int, rng, today: pd.Timestamp | None = None) -> pd.DataFrame:
    term = pd.Timestamp(f"{year}-08-20")
    asof = pd.Timestamp(f"{year}-03-01")
    ohio = rng.random(n) < 0.62
    dist = np.where(ohio, rng.lognormal(4.2, 0.6, n).clip(3, 260), rng.lognormal(5.8, 0.7, n).clip(80, 2600))
    state = np.where(ohio, "OH", rng.choice(OTHER_STATES, n))
    denom = rng.choice(["Church of the Nazarene", "Other Christian", "None/Unknown"], n, p=[0.2, 0.45, 0.35])
    naz, xian = denom == "Church of the Nazarene", denom == "Other Christian"
    src_i = rng.choice(len(SOURCES), n, p=SOURCE_P)
    athlete = (rng.random(n) < np.where(src_i == 4, 0.85, 0.08)).astype(int)
    legacy = (rng.random(n) < np.where(naz, 0.15, 0.03)).astype(int)
    gpa = np.clip(rng.normal(3.35, 0.48, n), 1.8, 4.0).round(2)
    test = np.where(rng.random(n) < 0.45, np.clip(1040 + 330 * (gpa - 3.35) + rng.normal(0, 110, n), 700, 1560), np.nan).round(-1)
    major = rng.choice(MAJORS, n, p=MAJOR_P)
    sex = rng.choice(["F", "M"], n, p=[0.58, 0.42])
    eth = rng.choice(["White", "Black", "Hispanic", "Two or more", "Asian", "Unknown"], n,
                     p=[0.72, 0.09, 0.07, 0.05, 0.02, 0.05])
    first_gen = (rng.random(n) < 0.32).astype(int)
    ccp = (rng.random(n) < 0.18).astype(int)
    pastor = (rng.random(n) < np.where(naz, 0.12, 0.01)).astype(int)
    sch = rng.choice(len(SCHOOLS), n, p=SCHOOL_W)
    s_eff = SCHOOL_EFF[sch]
    eng = rng.normal(0, 1, n)  # unobserved interest; shows up only through engagement activity

    inq = pd.Series(term - pd.to_timedelta(rng.integers(120, 720, n), unit="D"))
    early = (term - inq).dt.days.values / 365

    # inquiry -> application
    la = (-1.65 + 0.85 * naz + 0.3 * xian + 0.9 * athlete + 0.5 * legacy
          - 0.55 * np.log(dist / 60) + np.array(SOURCE_APP)[src_i] + 0.5 * (gpa - 3.35)
          - 0.25 * (early - 1) + 0.4 * ccp + 0.3 * pastor + 0.5 * s_eff + 0.7 * eng + rng.normal(0, 0.4, n))
    applied = rng.random(n) < sig(la)
    app = inq + pd.to_timedelta((rng.uniform(0.1, 0.9, n) * (term - inq).dt.days.values).astype(int), unit="D")
    app = app.where(applied)

    # application -> admit
    lad = 1.4 + 2.6 * (gpa - 3.0) + 0.004 * np.nan_to_num(test - 1040) - 0.4 * (term - app).dt.days.lt(60).values.astype(float) + rng.normal(0, 0.5, n)
    admitted = applied & (rng.random(n) < sig(lad))
    adm = app + pd.to_timedelta(rng.integers(5, 40, n), unit="D")
    adm = adm.where(admitted)
    status = np.where(admitted, "Admitted", np.where(applied, rng.choice(["Denied", "Withdrawn", "Incomplete-Closed"], n,
                                                                        p=[0.45, 0.2, 0.35]), None))

    # engagement and aid
    visit_p = sig(-0.6 + 0.9 * naz + 0.7 * athlete - 0.45 * np.log(dist / 60) + 1.2 * applied + 0.5 * eng)
    visited = rng.random(n) < visit_p
    vdate = inq + pd.to_timedelta((rng.uniform(0.05, 0.98, n) * (term - inq).dt.days.values).astype(int), unit="D")
    vdate = vdate.where(visited)
    vcount = np.where(visited, rng.integers(1, 4, n), 0)
    fafsa = admitted & (rng.random(n) < 0.78)
    fdate = pd.Series(pd.Timestamp(f"{year - 1}-10-01") + pd.to_timedelta(rng.integers(0, 230, n), unit="D"))
    fdate = fdate.where(fafsa)
    # aid exists in reality but isn't in Slate, so it only acts as unobserved noise here
    merit = np.clip(6000 + 9000 * (gpa - 3.0) + rng.normal(0, 1500, n), 2000, 18000)
    net = 47500 - merit - rng.normal(9000, 4500, n).clip(0) * (rng.random(n) < 0.78) - rng.normal(4000, 2000, n)

    # admit -> enroll (uses only what's known by Mar 1, plus noise standing in for unobserved stuff)
    v_by = visited & (vdate <= asof).values
    f_by = fafsa & (fdate <= asof).values
    ly = (-1.05 + 1.1 * v_by + 0.75 * naz + 0.2 * xian + 0.95 * athlete + 0.35 * legacy + 0.45 * f_by
          - 0.42 * np.log(dist / 60) - 0.00006 * (net - 26000) - 0.35 * (gpa - 3.35)
          + 0.2 * ccp + 0.4 * pastor + 0.6 * s_eff + 0.8 * eng + rng.normal(0, 0.5, n))
    enrolled = admitted & (rng.random(n) < sig(ly))
    melt = rng.random(n) < 0.07
    deposited = enrolled | (admitted & melt & (rng.random(n) < 0.5))
    enrolled = enrolled & ~(melt & enrolled & (rng.random(n) < 0.6))
    ddate = adm + pd.to_timedelta(rng.integers(10, 120, n), unit="D")
    ddate = ddate.where(deposited)
    status = np.where(enrolled, "Enrolled", np.where(deposited, "Withdrawn", status))
    yn = lambda v: np.where(v, "Y", "N")
    vflag = yn(visited | (rng.random(n) < 0.03))  # a few "visited" with no date, as in real exports

    df = pd.DataFrame({
        "Study ID": [f"S{year}{i:05d}" for i in range(n)],
        "Entry Term": f"Fall {year}",
        "Admit Type": "FTF",
        "Trad Origin Source": np.array(SOURCES)[src_i],
        "Origin Source Date": inq, "Application Submitted Date": app, "Application Status": status,
        "Admit Date": adm, "Deposit Date": ddate,
        "Visited Campus?": vflag, "Visit Date (if applicable)": vdate,
        "HS CEEB Code": SCHOOLS[sch], "HS GPA": gpa, "Intended Major": major,
        "Tagged Athlete?": yn(athlete), "Tagged Nazarene?": yn(naz), "CCP App Exists": yn(ccp),
        "TEMPAS Alumni?": yn(legacy), "TEMPAS Pastor?": yn(pastor),
        "State": state, "Distance (mi)": dist.round(1), "FAFSA Received Date": fdate,
    })

    acts = activities(df["Study ID"].values, inq, app, adm, term, eng, rng)

    if today is not None:  # an in-progress cycle: hide anything that hasn't happened yet
        df = df[df["Origin Source Date"] <= today].copy()
        for c in ["Application Submitted Date", "Admit Date", "Deposit Date", "Visit Date (if applicable)",
                  "FAFSA Received Date"]:
            df.loc[df[c] > today, c] = pd.NaT
        no_app = df["Application Submitted Date"].isna()
        no_adm = df["Admit Date"].isna()
        df.loc[no_app, "Application Status"] = None
        df.loc[~no_app & no_adm, "Application Status"] = "Pending"
        df.loc[~no_adm, "Application Status"] = "Admitted"
        df.loc[df["Deposit Date"].notna(), "Application Status"] = "Deposited"
        df["Visited Campus?"] = np.where(df["Visit Date (if applicable)"].notna(), "Y", "N")

        acts = acts[(acts["Activity Date"] <= today) & acts["Study ID"].isin(df["Study ID"])]

    for c in df.columns:
        if "Date" in c:
            df[c] = df[c].dt.strftime("%m/%d/%Y")
    acts = acts.sort_values(["Study ID", "Activity Date"])
    acts["Activity Date"] = acts["Activity Date"].dt.strftime("%m/%d/%Y")
    return df, acts


# monthly rate at average interest, and how strongly it tracks interest
ACTIVITY = {
    "Email Open": (0.9, 0.25),          # weak signal: privacy features auto-open mail
    "Email Click": (0.18, 0.8),
    "Web Ping": (0.9, 0.7),             # status page visits: applicants only
    "Event Attended": (0.03, 0.6),
    "Phone Calls": (0.06, 0.4),
    "SMS Messages": (0.08, 0.5),
}


def activities(ids, inq, app, adm, term, eng, rng) -> pd.DataFrame:
    rows = []
    start = inq.values.astype("datetime64[D]").astype(np.int64)
    app_d = app.values.astype("datetime64[D]")
    end = np.int64(np.datetime64(term.date(), "D").astype(np.int64))
    for kind, (rate, slope) in ACTIVITY.items():
        if kind == "Web Ping":
            ok = ~np.isnat(app_d)
            s = np.where(ok, app_d.astype(np.int64), end)
        else:
            s = start
        months = np.maximum(end - s, 0) / 30.4
        boost = 1 + 0.6 * app.notna().values + 0.6 * adm.notna().values
        k = rng.poisson(rate * months * np.exp(slope * eng) * boost / 2)
        if kind == "Email Open":
            k = k + rng.poisson(0.5 * months)
        who = np.repeat(np.arange(len(ids)), k)
        days = s[who] + (rng.random(len(who)) * (end - s[who])).astype(np.int64)
        rows.append(pd.DataFrame({"Study ID": ids[who], "Activity Type": kind,
                                  "Activity Date": pd.to_datetime(days, unit="D")}))
    return pd.concat(rows, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/sample")
    ap.add_argument("--today", default="2026-12-03")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for year, n in [(2024, 5600), (2025, 5900), (2026, 6100)]:
        people, acts = cohort(year, n, rng)
        people.to_csv(out / f"history_fall{year}.csv", index=False)
        acts.to_csv(out / f"activity_fall{year}.csv", index=False)
    people, acts = cohort(2027, 6300, rng, today=pd.Timestamp(a.today))
    people.to_csv(out / "current_fall2027.csv", index=False)
    acts.to_csv(out / "activity_fall2027.csv", index=False)
    print(f"Wrote sample files to {out}/")


if __name__ == "__main__":
    main()
