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
                 r"social security|parent|guardian|zip\s*\+?\s*4|add-?on", re.I)
REQUIRED_ACTIVITY = ["Activity Type", "Activity Date"]


def headers_from_config(path: Path) -> dict:
    """Canonical name -> list of accepted export headers, from config/config.yaml."""
    import yaml
    cfg = yaml.safe_load(open(path))
    cmap = {k: (v if isinstance(v, list) else [v]) for k, v in cfg["data"]["column_map"].items()}
    return {"map": cmap, "enrolled_statuses": [s.lower() for s in cfg["data"].get("enrolled_statuses", [])]}


def find(df: pd.DataFrame, options: list) -> str | None:
    cols = {c.lower(): c for c in df.columns}
    return next((cols[o.lower()] for o in options if o.lower() in cols), None)


def read(path: str) -> pd.DataFrame:
    p = str(path)
    df = pd.read_excel(p, dtype=str) if p.lower().endswith((".xlsx", ".xls")) else pd.read_csv(p, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    if p.lower().endswith(".xlsx") and len(df) >= 1_048_570:
        print(f"  WARNING: {Path(p).name} has {len(df):,} rows, Excel's limit. It was almost certainly cut off;"
              " export it from Slate as CSV, or split it by date.")
    return df


def drop_pii(df: pd.DataFrame, keep: set[str], label: str) -> pd.DataFrame:
    bad = [c for c in df.columns if c not in keep and PII.search(c)]
    if bad:
        print(f"  {label}: dropped identifying columns {bad}")
    return df.drop(columns=bad)


def zip_table(centroids_path: str | None) -> pd.DataFrame | None:
    if centroids_path:
        sep = "\t" if centroids_path.endswith(".txt") else ","
        return pd.read_csv(centroids_path, sep=sep, dtype=str)
    try:
        import zipcodes  # bundled US zip table, no download needed
    except ImportError:
        return None
    z = zipcodes.list_all()
    return pd.DataFrame({"ZIP": [r["zip_code"] for r in z], "LAT": [r["lat"] for r in z], "LON": [r["long"] for r in z]})


def zip_distance(zips: pd.Series, g: pd.DataFrame) -> pd.Series:
    """Miles from campus using zip centroids (Census ZCTA gazetteer or any table with zip/lat/lon columns)."""
    g = g.copy()
    g.columns = [c.strip().upper() for c in g.columns]
    zc = next(c for c in g.columns if c in ("GEOID", "ZCTA", "ZIP", "ZCTA5"))
    la = next(c for c in g.columns if c in ("INTPTLAT", "LAT", "LATITUDE"))
    lo = next(c for c in g.columns if c in ("INTPTLONG", "LON", "LNG", "LONGITUDE"))
    g = g.assign(z=g[zc].astype(str).str.strip().str.zfill(5), lat=pd.to_numeric(g[la]), lon=pd.to_numeric(g[lo]))
    lookup = g.drop_duplicates("z").set_index("z")[["lat", "lon"]]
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
    ap.add_argument("--zip-centroids", help="Census ZCTA gazetteer file; defaults to the zipcodes package")
    ap.add_argument("--key-in", help="an earlier key: students already in it keep their Study ID, so files "
                    "keyed by Study ID (activity, neighborhood income) still line up. New students get new IDs.")
    ap.add_argument("--key-out", required=True, help="where to save Study ID <-> Slate ID (outside this repo)")
    ap.add_argument("--out", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--config", default=str(ROOT / "config" / "config.yaml"))
    a = ap.parse_args(argv)

    key_path = Path(a.key_out).expanduser().resolve()
    if ROOT in key_path.parents:
        sys.exit("--key-out must be outside the project folder, so the key can never be committed or shared with the data.")

    h = headers_from_config(Path(a.config))
    print("People export")
    people = read(a.people)
    term_col, inq_col = find(people, h["map"]["entry_term"]), find(people, h["map"]["inquiry_date"])
    missing = [n for n, c in [(a.id_column, a.id_column if a.id_column in people.columns else None),
                              (h["map"]["entry_term"][0], term_col), (h["map"]["inquiry_date"][0], inq_col)] if c is None]
    if missing:
        sys.exit(f"People export is missing {missing}. Columns found: {list(people.columns)}")
    absent = [v[0] for k, v in h["map"].items()
              if k not in ("id", "distance_miles", "enrolled") and find(people, v) is None]
    if absent:
        print(f"  not in export (those features will be skipped): {absent}")
    people = drop_pii(people, {a.id_column}, "people")

    ids = people[a.id_column].dropna().unique()
    known = {}
    if a.key_in:
        old = pd.read_csv(Path(a.key_in).expanduser(), dtype=str)
        known = dict(zip(old[a.id_column], old["Study ID"]))
    used = set(known.values())
    def mint():
        while True:
            s = f"S{secrets.token_hex(5)}"
            if s not in used:
                used.add(s)
                return s
    key = pd.DataFrame({a.id_column: ids, "Study ID": [known.get(i) or mint() for i in ids]})
    if a.key_in:
        print(f"  reused {sum(i in known for i in ids):,} Study IDs from the earlier key; "
              f"{sum(i not in known for i in ids):,} new")
    to_study = dict(zip(key[a.id_column], key["Study ID"]))
    people.insert(0, "Study ID", people.pop(a.id_column).map(to_study))

    zip_col = next((c for c in people.columns if c.lower() in ("zip", "zip code", "postal code", "zipcode")), None)
    if zip_col:
        table = zip_table(a.zip_centroids)
        if table is not None:
            people["Distance (mi)"] = zip_distance(people[zip_col], table)
        else:
            print("  no zip table (pass --zip-centroids or pip install zipcodes): distance will be left out")
        people = people.drop(columns=[zip_col])

    flag_col, date_col = find(people, h["map"].get("visited_flag", [])), find(people, h["map"].get("first_visit_date", []))
    if flag_col and date_col:
        no_date = (people[flag_col].fillna("").str.strip().str.upper().isin(["Y", "YES"]) & people[date_col].isna()).sum()
        if no_date:
            print(f"  {no_date:,} students say they visited but have no visit date; they'll count as not visited")

    current = people[term_col].str.strip().str.lower() == a.current_term.strip().lower()
    if not current.any():
        print(f"  warning: no rows have {term_col} '{a.current_term}'")
    hist = people[~current]
    census = find(hist, h["map"].get("enrolled", []))
    status = find(hist, h["map"].get("app_status", []))
    deposit = find(hist, h["map"].get("deposit_date", []))
    if census:
        enrolled, source = hist[census].fillna("").str.strip().str.upper().isin(["Y", "YES", "TRUE", "1"]), census
    elif status and hist[status].fillna("").str.strip().str.lower().isin(h["enrolled_statuses"]).any():
        enrolled, source = hist[status].fillna("").str.strip().str.lower().isin(h["enrolled_statuses"]), f"{status} values"
    elif deposit:
        enrolled, source = hist[deposit].notna(), f"{deposit} (no enrolled status found; melt ignored)"
    else:
        sys.exit("Can't tell who enrolled: no census column, no 'Enrolled' application status, no deposit date.")
    by_term = enrolled.groupby(hist[term_col]).agg(["size", "sum"])
    print(f"  finished cohorts (people / enrolled), enrollment from {source}:")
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
