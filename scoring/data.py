"""Load exports, map columns to canonical names, and engineer features."""
from __future__ import annotations

import glob
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DATE_COLS = ["inquiry_date", "app_date", "admit_date", "deposit_date", "first_visit_date", "fafsa_date",
             "athlete_date"]
NUMERIC_COLS = ["distance_miles", "latitude", "longitude", "hs_gpa", "test_score", "visit_count",
                "fafsa_rank", "merit_award", "need_award", "net_price"]
BOOL_COLS = ["enrolled", "athlete", "legacy", "first_gen", "nazarene", "ccp", "tempas_alumni",
             "tempas_pastor", "visited_flag"]
TRUE_VALUES = {"y", "yes", "true", "t", "1", "1.0", "x"}


def parse_dates(s: pd.Series) -> pd.Series:
    """Dates to day precision, whatever mix of formats the exports used.

    Slate's CSV exports write 2026-01-05 and its Excel exports 2026-01-05 00:00:00. Parsing a
    mix in one call makes pandas guess one format and silently blank the rest.
    """
    s = s.astype("string").str.strip()
    iso = s.str.match(r"^\d{4}-\d{2}-\d{2}").fillna(False)
    out = pd.to_datetime(s.str[:10].where(iso), format="%Y-%m-%d", errors="coerce")
    rest = ~iso & s.notna() & (s != "")
    if rest.any():
        out[rest] = pd.to_datetime(s[rest], errors="coerce", format="mixed")
    return out


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: str | Path) -> dict:
    """Read a config. One with `extends: other.yaml` starts from that file and overrides only what it lists."""
    with open(path) as f:
        cfg = yaml.safe_load(f)
    if "extends" in cfg:
        parent = load_config(Path(path).parent / cfg.pop("extends"))
        parent.pop("_root", None)
        cfg = _merge(parent, cfg)
    cfg["_root"] = str(Path(path).resolve().parent.parent)
    return cfg


def _read_one(path: str) -> pd.DataFrame:
    if path.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(path, dtype=str)
    return pd.read_csv(path, dtype=str, keep_default_na=True)


def read_files(patterns: list[str], root: str = ".") -> pd.DataFrame:
    paths: list[str] = []
    for pat in patterns:
        full = pat if Path(pat).is_absolute() else str(Path(root) / pat)
        paths.extend(sorted(glob.glob(full)))
    if not paths:
        raise FileNotFoundError(f"No data files matched {patterns}")
    return pd.concat([_read_one(p) for p in paths], ignore_index=True)


def _to_bool(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.strip().str.lower().isin(TRUE_VALUES).astype(int)


def _to_number(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(r"[$,\s]", "", regex=True), errors="coerce")


def canonicalize(raw: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Rename export headers to canonical names and coerce types."""
    cmap = cfg["data"]["column_map"]
    lower_headers = {c.strip().lower(): c for c in raw.columns}
    out = pd.DataFrame(index=raw.index)
    missing = []
    for canon, header in cmap.items():
        options = header if isinstance(header, list) else [header]  # alternate spellings allowed
        src = next((lower_headers[h.strip().lower()] for h in map(str, options)
                    if h.strip().lower() in lower_headers), None)
        if src is None:
            missing.append(canon)
            continue
        out[canon] = raw[src]
    if "id" not in out or "entry_term" not in out:
        raise ValueError("column_map must resolve at least 'id' and 'entry_term'")

    for c in DATE_COLS:
        if c in out:
            out[c] = parse_dates(out[c])
    for c in NUMERIC_COLS:
        if c in out:
            out[c] = _to_number(out[c])
    for c in BOOL_COLS:
        if c in out:
            out[c] = _to_bool(out[c])
    for c in ["first_source", "state", "intended_major", "denomination", "app_status",
              "student_type", "gender", "ethnicity", "hs_ceeb"]:
        if c in out:
            out[c] = out[c].astype("string").str.strip().replace("", pd.NA)

    if "denomination" in out:
        # Every Nazarene is already tagged; the new signal is "some other Christian church".
        # Blank, "Other", "No Preference" and non-Christian faiths count as no.
        not_christian = {s.lower() for s in cfg["data"].get("denomination_not_christian", [])}
        d = out["denomination"].fillna("").str.lower()
        out["other_christian"] = ((d != "") & (d != "nazarene") & ~d.isin(not_christian)).astype(int)
    if "sport" in out:
        # "Baseball - Varsity" and "Baseball" are the same sport; squad level isn't known early on.
        s = out["sport"].fillna("").astype(str).str.replace(r"\s*-\s*(Varsity|Reserve|JV|Junior Varsity)\s*$", "",
                                                             regex=True, case=False).str.strip()
        out["sport"] = s.replace("", np.nan)

    groups = cfg["data"].get("source_groups")
    if groups and "first_source" in out:
        out["first_source_raw"] = out["first_source"]
        out["first_source"] = group_sources(out["first_source"], groups)

    out["entry_year"] = out["entry_term"].astype(str).str.extract(r"((?:19|20)\d{2})")[0].astype(float)
    if out["entry_year"].isna().any():
        bad = out.loc[out["entry_year"].isna(), "entry_term"].unique()[:5]
        raise ValueError(f"Couldn't find a 4-digit year in entry_term values like {list(bad)}")
    out["entry_year"] = out["entry_year"].astype(int)

    filt = cfg["data"].get("population_filter") or {}
    for col, allowed in filt.items():
        if col in out:
            allowed_l = {a.lower() for a in allowed}
            out = out[out[col].fillna("").str.lower().isin(allowed_l)]

    out = out.reset_index(drop=True)
    out.attrs["enrolled_source"] = "census flag"
    if "enrolled" not in out:
        out = _derive_enrolled(out, cfg)
    out.attrs["missing_columns"] = [m for m in missing if m != "enrolled"]
    return add_neighborhood(out, cfg)


def add_neighborhood(out: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Join neighborhood income (scripts/neighborhood_income.py output) by Study ID.

    nbhd_income_pctile is the neighborhood's median household income ranked within its state,
    0-100. It is a neighborhood estimate, not family income: yield models only, never admit
    decisions. Records with no match stay blank. If the file isn't there, the feature is skipped.
    """
    ncfg = cfg["data"].get("neighborhood") or {}
    path = ncfg.get("file")
    if not path:
        return out
    full = Path(path) if Path(path).is_absolute() else Path(cfg.get("_root", ".")) / path
    attrs = dict(out.attrs)
    if not full.exists():
        attrs.setdefault("missing_columns", []).append("nbhd_income_pctile")
        out.attrs = attrs
        return out
    nb = pd.read_csv(full, dtype={"student_id": str}, usecols=["student_id", "nbhd_income_pctile_state"])
    nb = nb.drop_duplicates("student_id").set_index("student_id")["nbhd_income_pctile_state"]
    out = out.copy()
    out["nbhd_income_pctile"] = (out["id"].astype(str).map(nb) * 100).round()
    out.attrs = attrs
    return out


def _derive_enrolled(out: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """No census column: use Application Status values like 'Enrolled', else deposits."""
    statuses = {s.lower() for s in cfg["data"].get("enrolled_statuses", [])}
    status = out["app_status"].fillna("").str.lower() if "app_status" in out else pd.Series("", index=out.index)
    if status.isin(statuses).any():
        out["enrolled"] = status.isin(statuses).astype(int)
        out.attrs["enrolled_source"] = "application status"
    elif "deposit_date" in out:
        out["enrolled"] = out["deposit_date"].notna().astype(int)
        out.attrs["enrolled_source"] = "deposit (no census or enrolled status found; summer melt is ignored)"
    else:
        out["enrolled"] = 0
        out.attrs["enrolled_source"] = "none"
    return out


FEEDER_PRIOR = 20  # students; small schools are pulled toward average until they have this many


def _school_index(enrolled: pd.Series, n: pd.Series, overall: float) -> pd.Series:
    """Shrunken enrollment rate divided by the overall rate: 1.0 = an average school."""
    if overall <= 0:
        return pd.Series(1.0, index=n.index)
    return ((enrolled + FEEDER_PRIOR * overall) / (n + FEEDER_PRIOR) / overall).round(2)


def _applied(b: pd.DataFrame) -> pd.Series:
    """Rows that ever applied. Without application columns (tests), everyone counts."""
    cols = [c for c in ("app_date", "admit_date") if c in b]
    if not cols:
        return pd.Series(True, index=b.index)
    return b[cols].notna().any(axis=1) | b.get("enrolled", pd.Series(0, index=b.index)).fillna(0).astype(bool)


def _history_index(b: pd.DataFrame, code: pd.Series, source_years=None) -> pd.Series:
    """How often applicants sharing `code` enrolled, relative to the average applicant (1.0),
    shrunk toward 1.0 for small groups. A student's own class never feeds their own value.
    Rows outside the source years (e.g. the live cycle) use every source year."""
    years = sorted(source_years if source_years is not None else b["entry_year"].unique())
    in_src = b["entry_year"].isin(years)
    src = b[in_src & _applied(b)]
    enr = src.groupby([code[src.index], "entry_year"])["enrolled"].agg(["sum", "size"])
    tot = enr.groupby(level=0).sum()
    key = list(zip(code, b["entry_year"]))
    own_e = pd.Series([enr["sum"].get(k, 0) if s_ else 0 for k, s_ in zip(key, in_src)], index=b.index)
    own_n = pd.Series([enr["size"].get(k, 0) if s_ else 0 for k, s_ in zip(key, in_src)], index=b.index)
    e = code.map(tot["sum"]).fillna(0) - own_e
    n = code.map(tot["size"]).fillna(0) - own_n
    # the yardstick (overall rate) also leaves out the student's own year
    yr = src.groupby("entry_year")["enrolled"].agg(["sum", "size"])
    ye = b["entry_year"].map(yr["sum"]).fillna(0).where(in_src, 0)
    yn = b["entry_year"].map(yr["size"]).fillna(0).where(in_src, 0)
    overall = ((yr["sum"].sum() - ye) / (yr["size"].sum() - yn).clip(lower=1)).replace(0, np.nan)
    idx = ((e + FEEDER_PRIOR * overall) / (n + FEEDER_PRIOR) / overall).round(2).fillna(1.0)
    return idx.where(code != "", 1.0)


def _lookup_table(base: pd.DataFrame, code: pd.Series) -> dict:
    app = _applied(base)
    base, code = base[app], code[app]
    g = base[code != ""].groupby(code[code != ""])["enrolled"].agg(["sum", "size"])
    return _school_index(g["sum"], g["size"], float(base["enrolled"].mean())).to_dict()


def _zip_codes(base: pd.DataFrame, digits: int) -> pd.Series:
    z = base["zip"].fillna("").astype(str).str.extract(r"(\d{5})")[0].fillna("")
    return z.str[:digits]


def add_feeder(base: pd.DataFrame, source_years=None, lookup: dict | None = None,
               zip_lookups: dict | None = None) -> pd.DataFrame:
    """History-based location indexes, each 1.0 = an average applicant:

    - feeder_index from HS CEEB code: how often that school's applicants enroll here.
    - zip3_index / zip5_index from home ZIP (3- or 5-digit), when the export has ZIP.

    Measured on applicants because most inquiry records are purchased names; against that
    yardstick every school with an applicant looked strong. Unknown or blank codes get 1.0.
    """
    b = base.copy()
    if "hs_ceeb" in b:
        code = b["hs_ceeb"].fillna("").astype(str).str.strip()
        b["feeder_index"] = (code.map(lookup).fillna(1.0) if lookup is not None
                             else _history_index(b, code, source_years))
    if "zip" in b:
        for d in (3, 5):
            code = _zip_codes(b, d)
            col = f"zip{d}_index"
            if zip_lookups is not None:
                b[col] = code.map(zip_lookups.get(col, {})).fillna(1.0)
            else:
                b[col] = _history_index(b, code, source_years)
    return b


def zip_lookups(base: pd.DataFrame) -> dict:
    """ZIP -> index across all finished cohorts, for scoring the live cycle and for Slate."""
    if "zip" not in base:
        return {}
    return {f"zip{d}_index": _lookup_table(base, _zip_codes(base, d)) for d in (3, 5)}


def feeder_lookup(base: pd.DataFrame) -> dict:
    """CEEB -> feeder index across all finished cohorts, for scoring the live cycle and for Slate."""
    if "hs_ceeb" not in base:
        return {}
    return _lookup_table(base, base["hs_ceeb"].fillna("").astype(str).str.strip())


def _haversine_miles(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(a))


def group_sources(raw: pd.Series, groups: list) -> pd.Series:
    """Collapse raw origin sources into the groups in config (first matching pattern wins)."""
    raw = raw.astype("string")
    out = pd.Series(pd.NA, index=raw.index, dtype="string")
    for name, pattern in groups:
        hit = out.isna() & raw.str.contains(pattern, case=False, regex=True, na=False)
        out[hit] = name
    return out.mask(out.isna() & raw.notna(), "Other")


def term_start(years: pd.Series, cfg: dict) -> pd.Series:
    return pd.to_datetime(years.astype(int).astype(str) + "-" + cfg["institution"].get("term_start", "08-20"))


def load_activities(cfg: dict, files: list[str] | None = None) -> pd.DataFrame | None:
    """Read the activity export(s): one row per engagement event with id, type and date.

    Activity types are mapped to feature names by data.activity.types in the config;
    unmapped types are ignored.
    """
    acfg = cfg["data"].get("activity")
    if not acfg:
        return None
    raw = read_files(files or acfg["files"], cfg["_root"])
    headers = {c.strip().lower(): c for c in raw.columns}
    cols = {}
    for canon in ["id", "type", "date"]:
        src = headers.get(str(acfg["column_map"][canon]).strip().lower())
        if src is None:
            raise ValueError(f"Activity export has no '{acfg['column_map'][canon]}' column")
        cols[canon] = raw[src]
    a = pd.DataFrame(cols)
    a["date"] = parse_dates(a["date"])
    lookup = {str(v).strip().lower(): feat for feat, vals in acfg["types"].items() for v in vals}
    a["feature"] = a["type"].astype(str).str.strip().str.lower().map(lookup)
    unmapped = a.loc[a["feature"].isna(), "type"].value_counts()
    if len(unmapped):
        print(f"Ignoring unmapped activity types: {', '.join(f'{k} ({v:,})' for k, v in unmapped.head(8).items())}")
    bad = a["feature"].notna() & a["date"].isna()
    if bad.any():  # never drop activity silently: a format mismatch once lost every email open
        print(f"WARNING: {bad.sum():,} activity rows have unreadable dates and were skipped")
    return a.dropna(subset=["feature", "date"])[["id", "feature", "date"]]


def add_engagement(f: pd.DataFrame, acts: pd.DataFrame | None, cfg: dict, ref: pd.Series) -> pd.DataFrame:
    """Count each activity type per person up to `ref` (their snapshot date), plus recency."""
    if acts is None:
        return f
    feats = list(cfg["data"]["activity"]["types"])
    window = int(cfg["data"]["activity"].get("recent_days", 90))
    d = acts.merge(pd.DataFrame({"id": f["id"].values, "_row": f.index, "_ref": ref.values}), on="id")
    d = d[d["date"] <= d["_ref"]]
    recent = d[d["date"] > d["_ref"] - pd.Timedelta(days=window)]
    for frame, suffix in [(d, ""), (recent, f"_{window}d")]:
        counts = frame.groupby(["_row", "feature"]).size().unstack(fill_value=0)
        for feat in feats:
            f[feat + suffix] = counts[feat].reindex(f.index).fillna(0).astype(int) if feat in counts else 0
    f["n_activities"] = f[feats].sum(axis=1)
    # passive signals (e.g. email opens, which privacy features trigger automatically) are
    # counted but don't make someone look recently active
    passive = set(cfg["data"]["activity"].get("not_recency", []))
    last = d[~d["feature"].isin(passive)].groupby("_row")["date"].max().reindex(f.index)
    f["days_since_last_activity"] = (ref - last).dt.days
    f["active_last_30"] = (f["days_since_last_activity"] <= 30).astype(int)
    return f


def build_features(df: pd.DataFrame, cfg: dict, cutoff_days: int | None = None,
                   activities: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add model features as of a snapshot `cutoff_days` before each cohort's term start.

    Final outcomes (applied/admitted/enrolled) always use all data: they are the targets.
    Everything used as an input, and which stage a person sits in, uses only what had
    happened by the snapshot. That keeps training identical to scoring on the same day
    of a live cycle. cutoff_days=None means no snapshot (every event counts).
    """
    f = df.copy()
    inst = cfg["institution"]
    start = term_start(f["entry_year"], cfg)
    cutoff = start - pd.to_timedelta(cutoff_days, unit="D") if cutoff_days is not None else None

    def by_cutoff(col):
        if col not in f:
            return pd.Series(False, index=f.index)
        ok = f[col].notna()
        return ok & (f[col] <= cutoff) if cutoff is not None else ok

    # final outcomes (targets). Enrolling implies admit implies application.
    if "enrolled" not in f:
        f["enrolled"] = 0
    ever = lambda col: f[col].notna().astype(int) if col in f else 0
    f["admitted"] = ever("admit_date") | f["enrolled"]
    f["applied"] = ever("app_date") | f["admitted"]
    f["inquired"] = f["inquiry_date"].notna().astype(int) if "inquiry_date" in f else 1

    # funnel position at the snapshot
    dep_o = by_cutoff("deposit_date")
    adm_o = by_cutoff("admit_date") | dep_o
    app_o = by_cutoff("app_date") | adm_o
    inq_o = by_cutoff("inquiry_date") if "inquiry_date" in f else pd.Series(True, index=f.index)
    if cutoff is None:  # no snapshot: everyone who ever reached a stage
        f["pop_inquiry_to_app"] = f["inquired"]
        f["pop_app_to_enroll"] = f["applied"]
        f["pop_deposited"] = ever("deposit_date") & f["applied"]
        f["admitted_now"] = f["admitted"]
    else:
        f["pop_inquiry_to_app"] = (inq_o & ~app_o).astype(int)
        f["pop_app_to_enroll"] = (app_o & ~dep_o).astype(int)
        f["pop_deposited"] = dep_o.astype(int)
        f["admitted_now"] = adm_o.astype(int)
    f["pop_deposit_to_enroll"] = f["pop_deposited"]
    f["in_funnel"] = (inq_o | app_o).astype(int)

    # geography
    if "distance_miles" not in f and {"latitude", "longitude"} <= set(f.columns):
        f["distance_miles"] = _haversine_miles(f["latitude"], f["longitude"], inst["campus_lat"], inst["campus_lon"])
    if "distance_miles" in f:
        f["log_distance"] = np.log1p(f["distance_miles"].clip(lower=0))
    if "state" in f:
        f["in_state"] = (f["state"].fillna("").str.upper() == inst["home_state"].upper()).astype(int)

    # timing (only for events that had happened)
    for date_col, feat, seen in [("inquiry_date", "days_inquiry_before_term", inq_o),
                                 ("app_date", "days_app_before_term", app_o),
                                 ("admit_date", "days_admit_before_term", adm_o),
                                 ("deposit_date", "days_deposit_before_term", dep_o)]:
        if date_col in f:
            f[feat] = (start - f[date_col]).dt.days.where(seen)

    if "test_score" in f:
        f["test_missing"] = f["test_score"].isna().astype(int)

    # Athlete tags count from the date they were added, so a past class looks the way it did on
    # the snapshot date (coaches keep tagging recruits through spring). Tags without a date count.
    if "athlete_date" in f and "athlete" in f:
        tagged = (f["athlete"] == 1) & (by_cutoff("athlete_date") | f["athlete_date"].isna())
        f["athlete"] = tagged.astype(int)
        if "sport" in f:
            f["sport"] = f["sport"].where(tagged)

    # engagement and aid, gated to the snapshot
    if "first_visit_date" in f:
        f["visited"] = by_cutoff("first_visit_date").astype(int)
    elif "visited_flag" in f:  # no date, so it can't be time-gated
        f["visited"] = f["visited_flag"].astype(int)
    elif "visit_count" in f:
        f["visited"] = (f["visit_count"].fillna(0) > 0).astype(int)
    if "fafsa_date" in f:
        f["fafsa_filed"] = by_cutoff("fafsa_date").astype(int)
        for c in ["fafsa_rank", "need_award"]:
            if c in f:
                f[c] = f[c].where(f["fafsa_filed"] == 1)
    if cutoff is not None:
        for c in ["merit_award", "net_price"]:
            if c in f:
                f[c] = f[c].where(adm_o)

    return add_engagement(f, activities, cfg, cutoff if cutoff is not None else start)


def stage_feature_lists(f: pd.DataFrame, stage_cfg: dict, cfg: dict) -> tuple[list, list, list, list]:
    """Return (numeric, binary, categorical, dropped) keeping only usable columns."""
    never = set(cfg.get("never_features", []))
    keep, dropped = {}, []
    for kind in ["numeric", "binary", "categorical"]:
        keep[kind] = []
        for c in stage_cfg.get(kind, []):
            if c in never:
                raise ValueError(f"'{c}' is in never_features and can't be a model input")
            if c not in f or f[c].isna().all() or f[c].nunique(dropna=True) < 2:
                dropped.append(c)
            else:
                keep[kind].append(c)
    return keep["numeric"], keep["binary"], keep["categorical"], dropped


LABELS = {
    "log_distance": "Distance from campus",
    "distance_miles": "Distance from campus",
    "days_inquiry_before_term": "Days from inquiry to term start",
    "days_app_before_term": "Days from application to term start",
    "days_admit_before_term": "Days from admit to term start",
    "admitted_now": "Admitted",
    "days_deposit_before_term": "Days from deposit to term start",
    "hs_gpa": "HS GPA",
    "test_score": "Test score",
    "test_missing": "No test score",
    "in_state": "Ohio resident",
    "athlete": "Athletic interest",
    "legacy": "Legacy",
    "visited": "Visited campus",
    "fafsa_filed": "FAFSA filed",
    "fafsa_rank": "FAFSA school rank (1 = top)",
    "merit_award": "Merit award",
    "need_award": "Need-based award",
    "net_price": "Net price",
    "first_source": "Origin source (grouped)",
    "nazarene": "Tagged Nazarene",
    "other_christian": "Other Christian denomination",
    "nbhd_income_pctile": "Neighborhood income percentile in state (estimate, not family income)",
    "ccp": "CCP application",
    "tempas_alumni": "TEMPAS alumni",
    "tempas_pastor": "TEMPAS pastor",
    "feeder_index": "Feeder school index (1.0 = average)",
    "zip3_index": "3-digit ZIP index (1.0 = average)",
    "zip5_index": "ZIP code index (1.0 = average)",
    "n_status_visits": "Status page visits",
    "n_calls": "Phone calls",
    "n_texts": "Text messages",
    "n_email_opens": "Email opens",
    "n_email_clicks": "Email clicks",
    "n_web_visits": "Web visits",
    "n_events": "Events attended",
    "n_interactions": "Counselor interactions",
    "n_portal_logins": "Portal logins",
    "n_activities": "Total activities",
    "days_since_last_activity": "Days since last activity",
    "active_last_30": "Active in last 30 days",
    "denomination": "Affiliation",
    "intended_major": "Major",
}


def label(feature: str) -> str:
    m = re.fullmatch(r"(.+)_(\d+)d", feature)
    if m and m.group(1) in LABELS:
        return f"{LABELS[m.group(1)]} (last {m.group(2)} days)"
    return LABELS.get(feature, re.sub(r"_", " ", feature).capitalize())
