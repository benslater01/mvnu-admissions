"""Turn raw Slate exports into the de-identified files the pipeline reads.

Run this on an MVNU machine, right after exporting from Slate:

  python scripts/prepare_exports.py \
      --people ~/slate/people.csv \
      --activity ~/slate/act_clicks.csv ~/slate/act_events.csv ... \
      --current-term "Fall 2027" \
      --zip-centroids ~/Downloads/2023_Gaz_zcta_national.txt \
      --key-out /secure/share/study_id_key.csv

What it does:
  * replaces the Slate ID with a random Study ID (same ID across all files); the key
    linking the two is written only to --key-out, which must be outside this repo
  * converts Zip to miles from campus, then drops Zip
  * drops any column that looks like a name, email, phone, address, birth date or SSN
  * splits finished cohorts (training) from the in-progress one (scoring)
  * writes data/raw/people_history.csv, data/raw/people_current.csv, data/raw/activity.csv
"""
from __future__ import annotations

import argparse
import re
import secrets
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CAMPUS = (40.3934, -82.4857)  # Mount Vernon, OH
PII = re.compile(r"\bname\b|e-?mail|phone|mobile|\bcell\b|address|street|\bcity\b|birth|\bdob\b|\bssn\b|"
                 r"social security|parent|guardian", re.I)
REQUIRED_PEOPLE = ["Entry Term", "Inquiry Date", "Enrolled at Census"]
REQUIRED_ACTIVITY = ["Activity Type", "Activity Date"]


def read(path: str) -> pd.DataFrame:
    p = str(path)
    df = pd.read_excel(p, dtype=str) if p.lower().endswith((".xlsx", ".xls")) else pd.read_csv(p, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    return df


def drop_pii(df: pd.DataFrame, keep: set[str], label: str) -> pd.DataFrame:
    bad = [c for c in df.columns if c not in keep and PII.search(c)]
    if bad:
        print(f"  {label}: dropped identifying columns {bad}")
    return df.drop(columns=bad)


def zip_distance(zips: pd.Series, centroids_path: str) -> pd.Series:
    """Miles from campus using Census ZCTA centroids (or any file with zip/lat/lon columns)."""
    sep = "\t" if centroids_path.endswith(".txt") else ","
    g = pd.read_csv(centroids_path, sep=sep, dtype=str)
    g.columns = [c.strip().upper() for c in g.columns]
    zc = next(c for c in g.columns if c in ("GEOID", "ZCTA", "ZIP", "ZCTA5"))
    la = next(c for c in g.columns if c in ("INTPTLAT", "LAT", "LATITUDE"))
    lo = next(c for c in g.columns if c in ("INTPTLONG", "LON", "LNG", "LONGITUDE"))
    g = g.assign(z=g[zc].str.strip().str.zfill(5), lat=pd.to_numeric(g[la]), lon=pd.to_numeric(g[lo]))
    lookup = g.set_index("z")[["lat", "lon"]]
    z5 = zips.fillna("").astype(str).str.extract(r"(\d{5})")[0]
    ll = lookup.reindex(z5)
    lat1, lon1, lat2, lon2 = map(np.radians, (ll["lat"].values, ll["lon"].values, CAMPUS[0], CAMPUS[1]))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    miles = 3958.8 * 2 * np.arcsin(np.sqrt(a))
    found = ~np.isnan(miles)
    print(f"  matched {found.mean():.0%} of zips to a distance")
    return pd.Series(np.round(miles, 1), index=zips.index)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--people", required=True)
    ap.add_argument("--activity", nargs="*", default=[])
    ap.add_argument("--id-column", default="Slate ID", help="the Slate identifier column in every export")
    ap.add_argument("--current-term", required=True, help='entry term still in progress, e.g. "Fall 2027"')
    ap.add_argument("--zip-centroids", help="Census ZCTA gazetteer file; without it, distance is left out")
    ap.add_argument("--key-out", required=True, help="where to save Study ID <-> Slate ID (outside this repo)")
    ap.add_argument("--out", default=str(ROOT / "data" / "raw"))
    a = ap.parse_args(argv)

    key_path = Path(a.key_out).expanduser().resolve()
    if ROOT in key_path.parents:
        sys.exit("--key-out must be outside the project folder, so the key can never be committed or shared with the data.")

    print("People export")
    people = read(a.people)
    missing = [c for c in [a.id_column] + REQUIRED_PEOPLE if c not in people.columns]
    if missing:
        sys.exit(f"People export is missing {missing}. Columns found: {list(people.columns)}")
    people = drop_pii(people, {a.id_column}, "people")

    ids = people[a.id_column].dropna().unique()
    key = pd.DataFrame({a.id_column: ids, "Study ID": [f"S{secrets.token_hex(5)}" for _ in ids]})
    to_study = dict(zip(key[a.id_column], key["Study ID"]))
    people.insert(0, "Study ID", people.pop(a.id_column).map(to_study))

    zip_col = next((c for c in people.columns if c.lower() in ("zip", "zip code", "postal code", "zipcode")), None)
    if zip_col:
        if a.zip_centroids:
            people["Distance (mi)"] = zip_distance(people[zip_col], a.zip_centroids)
        else:
            print("  no --zip-centroids given: distance from campus will be left out of the model")
        people = people.drop(columns=[zip_col])

    current = people["Entry Term"].str.strip().str.lower() == a.current_term.strip().lower()
    if not current.any():
        print(f"  warning: no rows have Entry Term '{a.current_term}'")
    hist = people[~current]
    enrolled = hist["Enrolled at Census"].fillna("").str.strip().str.upper().isin(["Y", "YES", "TRUE", "1"])
    by_term = enrolled.groupby(hist["Entry Term"]).agg(["size", "sum"])
    print("  finished cohorts (people / enrolled):")
    for term, (n, e) in by_term.iterrows():
        flag = "  <- no enrollments: is census data missing?" if e == 0 else ""
        print(f"    {term}: {n:,} / {e:,}{flag}")

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    hist.to_csv(out / "people_history.csv", index=False)
    people[current].to_csv(out / "people_current.csv", index=False)

    if a.activity:
        print("Activity exports")
        frames = []
        for path in a.activity:
            act = read(path)
            miss = [c for c in [a.id_column] + REQUIRED_ACTIVITY if c not in act.columns]
            if miss:
                sys.exit(f"{path} is missing {miss}. Columns found: {list(act.columns)}")
            act = act[[a.id_column] + REQUIRED_ACTIVITY]
            act.insert(0, "Study ID", act.pop(a.id_column).map(to_study))
            unknown = act["Study ID"].isna().sum()
            act = act.dropna(subset=["Study ID"])
            print(f"  {Path(path).name}: {len(act):,} rows"
                  + (f" ({unknown:,} dropped: not in the people export)" if unknown else ""))
            frames.append(act)
        acts = pd.concat(frames, ignore_index=True)
        print("  by type: " + ", ".join(f"{k} {v:,}" for k, v in acts["Activity Type"].value_counts().items()))
        acts.to_csv(out / "activity.csv", index=False)

    key_path.parent.mkdir(parents=True, exist_ok=True)
    key.to_csv(key_path, index=False)
    print(f"\nWrote {out}/people_history.csv, people_current.csv" + (", activity.csv" if a.activity else ""))
    print(f"Key saved to {key_path}. Keep it restricted; it's the only link back to real students.")


if __name__ == "__main__":
    main()
