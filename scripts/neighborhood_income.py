"""Neighborhood income estimates for inquiry records (a modeling feature, not family income).

    python scripts/neighborhood_income.py --input inquiries.csv --output data/raw/nbhd_features.csv
    python scripts/neighborhood_income.py --input inquiries.csv --output ... --geocode   # see GOVERNANCE

Input columns: student_id, street, city, state, zip (street/city may be blank).

Steps
  1. Clean: trim, uppercase state, 5-digit ZIP, flag PO boxes (they skip geocoding).
     International (non-US state and no 5-digit ZIP) and blank addresses get income_source "none".
  2. Geocode street addresses to census block groups with the Census batch geocoder (only with
     --geocode). Records without a street, PO boxes and non-matches fall back to their ZIP.
  3. ACS 5-year (latest vintage) at block group, tract and ZCTA level, cached by vintage under
     data/cache/acs/<year>/ so it downloads once. Census sentinels (negative values) become null.
  4. Fallback: block group -> tract -> ZCTA -> none, recorded in income_source.
  5. Features: nbhd_median_income, nbhd_log_income, nbhd_income_pctile_state (rank among every
     geography of that level in the state, not just our students), nbhd_poverty_rate,
     nbhd_homeown_rate, nbhd_bachelors_pct, income_source, geocode_match_type.
     Optional --rpp CSV (state,rpp with 100 = national average) adds nbhd_income_rpp_adj.
  6. QA report to stdout; output holds student_id + features only (no addresses).

GOVERNANCE: --geocode sends street addresses to the U.S. Census Bureau. Confirm that is approved
under MVNU's FERPA and data-governance policy before using it. Everything else sends no student
data: ACS tables are downloaded whole, by state, and joined locally.

These are neighborhood estimates. Use them for yield, aid-budget and outreach models, never admit
decisions, and run a disparate-impact check before deploying any model that uses them.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ACS_URL = "https://api.census.gov/data/{year}/acs/acs5"
GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/addressbatch"
VINTAGES = "https://geocoding.geo.census.gov/geocoder/vintages"
BATCH = 10_000
CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "acs"

VARS = ["B19013_001E", "B17001_001E", "B17001_002E", "B25003_001E", "B25003_002E",
        "B15003_001E", "B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E"]

STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10",
    "DC": "11", "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19",
    "KS": "20", "KY": "21", "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27",
    "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35",
    "NY": "36", "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53",
    "WV": "54", "WI": "55", "WY": "56", "PR": "72",
}
FIPS_STATE = {v: k for k, v in STATE_FIPS.items()}
PO_BOX = re.compile(r"\bP\.?\s*O\.?\s*BOX\b|\bP\.\s*O\.|\bPOST\s+OFFICE\s+BOX\b", re.I)
FEATURES = ["nbhd_median_income", "nbhd_log_income", "nbhd_income_pctile_state", "nbhd_poverty_rate",
            "nbhd_homeown_rate", "nbhd_bachelors_pct", "income_source", "geocode_match_type"]


# ---------- step 1 ----------

def clean(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for c in ["student_id", "street", "city", "state", "zip"]:
        if c not in d:
            d[c] = ""
        d[c] = d[c].fillna("").astype(str).str.strip()
    d["street"] = d["street"].str.replace(r"\s+", " ", regex=True)
    d["state"] = d["state"].str.upper()
    d["zip"] = d["zip"].str.extract(r"(\d{5})")[0].fillna("")
    d["po_box"] = d["street"].str.contains(PO_BOX, na=False)
    us = d["state"].isin(STATE_FIPS)
    d["international"] = ~us & d["zip"].eq("") & (d["state"] != "")
    d["blank"] = d[["street", "city", "state", "zip"]].eq("").all(axis=1)
    d["geocodable"] = us & d["street"].ne("") & ~d["po_box"] & ~d["international"]
    return d


# ---------- step 2 ----------

def geocoder_vintage(acs_year: int, session=requests) -> str:
    """Geocoder vintage whose geography matches the ACS year.

    The ACS<year>_Current vintages return tracts but leave the block blank, so block groups
    can't be read from them. ACS 5-year data ending 2020-2029 uses 2020 Census geography,
    which the Census2020_Current vintage returns down to the block.
    """
    r = session.get(VINTAGES, params={"benchmark": "Public_AR_Current", "format": "json"}, timeout=60)
    r.raise_for_status()
    names = [v["vintageName"] for v in r.json()["vintages"]]
    decade = acs_year // 10 * 10
    want = f"Census{decade}_Current"
    if want not in names:
        raise SystemExit(f"Geocoder has no {want} for ACS {acs_year}; available: {names}")
    return want


def parse_geocoder(text: str) -> pd.DataFrame:
    """Batch geocoder CSV -> id, match_type, block_group_geoid."""
    rows = []
    # Matched rows have 12 fields, unmatched rows only 3, so read row by row.
    for rec in csv.reader(io.StringIO(text)):
        if not rec:
            continue
        rec = [x.strip() for x in rec] + [""] * 12
        rid, status, mtype = rec[0], rec[2], rec[3]
        state, county, tract, block = rec[8], rec[9], rec[10], rec[11]
        if status == "Match":
            match_type = "Exact" if mtype == "Exact" else "Non_Exact"
        else:
            match_type = "No_Match"
        geoid = None
        if match_type != "No_Match" and state and county and tract and block:
            geoid = f"{state.zfill(2)}{county.zfill(3)}{tract.zfill(6)}{block[0]}"
            if len(geoid) != 12:
                geoid = None
        rows.append({"student_id": rid, "geocode_match_type": match_type, "block_group_geoid": geoid})
    return pd.DataFrame(rows)


def geocode(d: pd.DataFrame, vintage: str, session=requests, cache_dir: str | None = None) -> pd.DataFrame:
    """cache_dir keeps each parsed batch (student_id, match type, block group; no addresses)
    so a rerun resumes instead of resending addresses."""
    todo = d[d["geocodable"]][["student_id", "street", "city", "state", "zip"]]
    out = []
    cdir = Path(cache_dir) if cache_dir else None
    if cdir:
        cdir.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(todo), BATCH):
        chunk = todo.iloc[i:i + BATCH]
        part = cdir / f"batch_{i // BATCH:04d}_{vintage}.csv" if cdir else None
        if part and part.exists():
            out.append(pd.read_csv(part, dtype=str))
            print(f"  cached {min(i + BATCH, len(todo)):,} / {len(todo):,}")
            continue
        buf = chunk.to_csv(index=False, header=False)
        for attempt in range(4):
            try:
                r = session.post(GEOCODER, files={"addressFile": ("addresses.csv", buf, "text/csv")},
                                 data={"benchmark": "Public_AR_Current", "vintage": vintage}, timeout=900)
                r.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 ** (attempt + 2))
        res = parse_geocoder(r.text)
        if (res["geocode_match_type"] != "No_Match").any() and res["block_group_geoid"].isna().all():
            raise SystemExit(f"Geocoder vintage {vintage} returned matches without block codes; stopping "
                             "before sending more addresses.")
        if part:
            res.to_csv(part, index=False)
        out.append(res)
        print(f"  geocoded {min(i + BATCH, len(todo)):,} / {len(todo):,}")
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(
        columns=["student_id", "geocode_match_type", "block_group_geoid"])


# ---------- step 3 ----------

KEY_HELP = ("The Census API needs a key: request a free one at api.census.gov/data/key_signup.html "
            "and set it in the CENSUS_API_KEY environment variable.")


def _key() -> dict:
    return {"key": os.environ["CENSUS_API_KEY"]} if os.environ.get("CENSUS_API_KEY") else {}


def _missing_key(r) -> bool:
    return r.status_code in (301, 302, 303, 307) and "missing_key" in r.headers.get("location", "") or \
        "invalid_key" in r.headers.get("location", "")


def latest_acs_year(session=requests, start: int | None = None) -> int:
    year = start or pd.Timestamp.today().year
    for y in range(year, year - 6, -1):
        if (CACHE / str(y) / "zcta.csv").exists():
            return y
        r = session.get(ACS_URL.format(year=y), params={"get": "NAME", "for": "us:1", **_key()},
                        timeout=60, allow_redirects=False)
        if _missing_key(r):
            raise SystemExit(KEY_HELP)
        if r.status_code == 200:
            return y
    raise SystemExit("No ACS 5-year vintage found in the last six years")


def _get(year: int, params: dict, session=requests) -> pd.DataFrame:
    p = {"get": ",".join(["NAME"] + VARS), **params, **_key()}
    for attempt in range(4):
        r = session.get(ACS_URL.format(year=year), params=p, timeout=300, allow_redirects=False)
        if _missing_key(r):
            raise SystemExit(KEY_HELP)
        if r.status_code == 200:
            rows = r.json()
            return pd.DataFrame(rows[1:], columns=rows[0])
        if r.status_code == 204:  # no data for this geography
            return pd.DataFrame()
        if attempt == 3:
            r.raise_for_status()
        time.sleep(2 ** (attempt + 2))


def _cached(path: Path, fetch) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path, dtype=str)
    df = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return df


def acs_tables(year: int, states: list[str], need_block: bool, session=requests) -> dict[str, pd.DataFrame]:
    base = CACHE / str(year)
    tabs = {"zcta": _cached(base / "zcta.csv",
                            lambda: _get(year, {"for": "zip code tabulation area:*"}, session))}
    tract, bg = [], []
    for st in states:
        fips = STATE_FIPS[st]
        tract.append(_cached(base / f"tract_{fips}.csv",
                             lambda: _get(year, {"for": "tract:*", "in": f"state:{fips}"}, session)))
        if need_block:
            bg.append(_cached(base / f"bg_{fips}.csv", lambda: _get(
                year, {"for": "block group:*", "in": [f"state:{fips}", "county:*", "tract:*"]}, session)))
    tabs["tract"] = pd.concat(tract, ignore_index=True) if tract else pd.DataFrame()
    tabs["block_group"] = pd.concat(bg, ignore_index=True) if bg else pd.DataFrame()
    return tabs


def metrics(t: pd.DataFrame, level: str, zip_state: dict | None = None) -> pd.DataFrame:
    """ACS rows -> geoid, state, and the neighborhood measures; Census sentinels become null."""
    if t.empty:
        return pd.DataFrame(columns=["geoid", "state", "income", "poverty", "homeown", "bachelors"])
    v = t[VARS].apply(pd.to_numeric, errors="coerce")
    v = v.mask(v < 0)  # -666666666 and the other negative sentinels
    ratio = lambda a, b: (a / b.where(b > 0)).astype(float)
    out = pd.DataFrame({
        "income": v["B19013_001E"],
        "poverty": ratio(v["B17001_002E"], v["B17001_001E"]),
        "homeown": ratio(v["B25003_002E"], v["B25003_001E"]),
        "bachelors": ratio(v[["B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E"]].sum(axis=1, min_count=4),
                           v["B15003_001E"]),
    })
    if level == "block_group":
        out["geoid"] = t["state"] + t["county"] + t["tract"] + t["block group"]
        out["state"] = t["state"].map(FIPS_STATE)
    elif level == "tract":
        out["geoid"] = t["state"] + t["county"] + t["tract"]
        out["state"] = t["state"].map(FIPS_STATE)
    else:
        out["geoid"] = t["zip code tabulation area"]
        out["state"] = out["geoid"].map(zip_state or {})
    # percentile rank of income among every geography of this level in the same state
    out["pctile"] = out.groupby("state")["income"].rank(pct=True)
    return out


def zip_states() -> dict:
    try:
        import zipcodes
        return {z["zip_code"]: z["state"] for z in zipcodes.list_all()}
    except ImportError:
        return {}


# ---------- steps 4-5 ----------

def build(d: pd.DataFrame, geo: pd.DataFrame, tabs: dict, rpp: dict | None = None) -> pd.DataFrame:
    d = d.merge(geo, on="student_id", how="left")
    d["geocode_match_type"] = d["geocode_match_type"].fillna("Not_Geocoded")
    bg = metrics(tabs.get("block_group", pd.DataFrame()), "block_group").set_index("geoid")
    tr = metrics(tabs.get("tract", pd.DataFrame()), "tract").set_index("geoid")
    zc = metrics(tabs.get("zcta", pd.DataFrame()), "zcta", zip_states()).set_index("geoid")
    keys = {"block_group": d["block_group_geoid"],
            "tract": d["block_group_geoid"].str[:11],
            "zcta": d["zip"].where(d["zip"] != "")}
    cols = ["income", "poverty", "homeown", "bachelors", "pctile"]
    res = pd.DataFrame(np.nan, index=d.index, columns=cols)
    src = pd.Series("none", index=d.index)
    skip = d["blank"] | d["international"]
    for level, table in [("block_group", bg), ("tract", tr), ("zcta", zc)]:
        if table.empty:
            continue
        hit = table.reindex(keys[level])[cols].set_axis(d.index)
        use = (src == "none") & ~skip & hit["income"].notna()
        res.loc[use] = hit.loc[use].values
        src[use] = level
    out = pd.DataFrame({
        "student_id": d["student_id"],
        "nbhd_median_income": res["income"],
        "nbhd_log_income": np.log(res["income"].where(res["income"] > 0)),
        "nbhd_income_pctile_state": res["pctile"].round(4),
        "nbhd_poverty_rate": res["poverty"].round(4),
        "nbhd_homeown_rate": res["homeown"].round(4),
        "nbhd_bachelors_pct": res["bachelors"].round(4),
        "income_source": src,
        "geocode_match_type": d["geocode_match_type"],
    })
    if rpp:
        out["nbhd_income_rpp_adj"] = (res["income"] / (d["state"].map(rpp) / 100)).round(0)
    return out


# ---------- step 6 ----------

def qa(d: pd.DataFrame, out: pd.DataFrame, sample: int = 10) -> None:
    n = len(out)
    print(f"\nRecords: {n:,}")
    print("Income source:")
    for k, v in out["income_source"].value_counts().reindex(["block_group", "tract", "zcta", "none"]).fillna(0).items():
        print(f"  {k:<12} {int(v):>8,}  {v / max(n, 1):6.1%}")
    geo = d[d["geocodable"]].merge(out[["student_id", "geocode_match_type"]], on="student_id")
    if len(geo) and geo["geocode_match_type"].ne("Not_Geocoded").any():
        rate = geo.groupby("state")["geocode_match_type"].apply(lambda s: s.isin(["Exact", "Non_Exact"]).mean())
        print("Geocode match rate by state (states with 25+ geocodable records):")
        sizes = geo.groupby("state").size()
        for st, r in rate[sizes >= 25].sort_values().items():
            print(f"  {st}  {r:6.1%}  of {sizes[st]:,}")
    inc = out["nbhd_median_income"].dropna()
    if len(inc):
        q = inc.quantile([0, .25, .5, .75, 1]).round(0).astype(int).tolist()
        print("Neighborhood median income: min ${:,}  p25 ${:,}  median ${:,}  p75 ${:,}  max ${:,}".format(*q))
    gc = out[out["income_source"].isin(["block_group", "tract"])]
    if len(gc):
        print(f"\nSpot-check: {min(sample, len(gc))} random geocoded records are in the spot-check file "
              "(addresses stay in that local file only; compare each to the Census map by hand).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True, help="student_id + features (no addresses)")
    ap.add_argument("--geocode", action="store_true",
                    help="send street addresses to the Census geocoder (governance approval required)")
    ap.add_argument("--geocode-cache", help="folder for parsed geocoder batches (IDs and block groups only), "
                    "so an interrupted run resumes without resending addresses")
    ap.add_argument("--acs-year", type=int, help="ACS 5-year end year; default: latest available")
    ap.add_argument("--rpp", help="optional CSV of state,rpp (BEA Regional Price Parity, 100 = U.S.)")
    ap.add_argument("--spot-check", help="where to write 10 random geocoded records for hand review "
                    "(contains addresses; keep it out of the project and delete after review)")
    a = ap.parse_args()

    raw = pd.read_csv(a.input, dtype=str)
    raw.columns = [c.strip().lower() for c in raw.columns]
    d = clean(raw)
    print(f"Loaded {len(d):,} records: {int(d['geocodable'].sum()):,} geocodable street addresses, "
          f"{int(d['po_box'].sum()):,} PO boxes, {int(d['international'].sum()):,} international, "
          f"{int(d['blank'].sum()):,} blank")

    year = a.acs_year or latest_acs_year()
    print(f"ACS 5-year vintage: {year - 4}-{year}")
    if a.geocode and d["geocodable"].any():
        geo = geocode(d, geocoder_vintage(year), cache_dir=a.geocode_cache)
    else:
        if d["geocodable"].any():
            print("Geocoding skipped (pass --geocode once governance has approved sending addresses); "
                  "street addresses fall back to ZIP.")
        geo = pd.DataFrame(columns=["student_id", "geocode_match_type", "block_group_geoid"])
    states = sorted(set(d.loc[d["state"].isin(STATE_FIPS), "state"]))
    need_block = geo["block_group_geoid"].notna().any() if len(geo) else False
    tabs = acs_tables(year, states if need_block else [], need_block)
    rpp = None
    if a.rpp:
        r = pd.read_csv(a.rpp, dtype={"state": str})
        rpp = dict(zip(r["state"].str.upper(), pd.to_numeric(r["rpp"], errors="coerce")))
    out = build(d, geo, tabs, rpp)
    out.to_csv(a.output, index=False)
    qa(d, out)
    if a.spot_check:
        gc = out[out["income_source"].isin(["block_group", "tract"])]
        if len(gc):
            pick = gc.sample(min(10, len(gc)), random_state=0)[["student_id", "nbhd_median_income", "income_source"]]
            pick.merge(d[["student_id", "street", "city", "state", "zip"]], on="student_id").merge(
                geo, on="student_id").to_csv(a.spot_check, index=False)
    print(f"\nWrote {a.output} ({len(out):,} rows, columns: student_id, {', '.join(out.columns[1:])})")


if __name__ == "__main__":
    main()
