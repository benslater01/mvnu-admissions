"""Three CSVs for Slate's SFTP source format, keyed by Slate ID: an application predictor
(inquiries), an enrollment predictor (applicants) and a melt predictor (deposited students,
where a low score means high melt risk).

Reads <output.dir>/scored_current_cycle.csv from the latest `run`, swaps the
Study ID for the Slate ID using the key file (kept outside the repo), checks the files, and
writes them dated. Nothing but Slate ID and score fields goes into any file.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

EXPORTS = {
    "Inquiry": "application_predictor",
    "Applicant": "enrollment_predictor",
    "Deposited": "melt_predictor",
}
# Small files (deposits early in the cycle) swing by percentage easily; ignore moves this small.
MIN_SWING_ROWS = 25
COLUMNS = ["Slate ID", "Score", "Probability", "Tier", "Score Change", "Helping", "Hurting", "Score Date"]
MAX_REASONS = 3


class UploadCheckFailed(Exception):
    pass


def _top_reasons(s: pd.Series) -> pd.Series:
    def clean(v):
        if not isinstance(v, str) or not v.strip():
            return ""
        parts = [p.strip() for p in v.split(";") if p.strip()]
        return "; ".join(parts[:MAX_REASONS])
    return s.map(clean)


def _previous(out_dir: Path, name: str, date: str) -> pd.DataFrame | None:
    files = sorted(p for p in out_dir.glob(f"{name}_*.csv") if p.stem.rsplit("_", 1)[-1] < date)
    return pd.read_csv(files[-1], dtype={"Slate ID": str}) if files else None


def build(scored: pd.DataFrame, key: pd.DataFrame, stage: str, date: str,
          previous: pd.DataFrame | None) -> pd.DataFrame:
    rows = scored[scored["current_stage"] == stage]
    k = key.drop_duplicates("Study ID").set_index("Study ID")["Slate ID"]
    out = pd.DataFrame({
        "Slate ID": rows["id"].astype(str).map(k),
        # Percentile within the stage (1-100), so inquiries with tiny probabilities still sort.
        "Score": np.ceil(pd.to_numeric(rows["p_next_step"], errors="coerce")
                         .rank(pct=True, method="max") * 100),
        # Chance of reaching the next step, in percent.
        "Probability": (pd.to_numeric(rows["p_next_step"], errors="coerce") * 100).round(2),
        "Tier": rows["tier"],
        "Helping": _top_reasons(rows["helping"]),
        "Hurting": _top_reasons(rows["hurting"]),
    })
    if previous is not None:
        prev = previous.drop_duplicates("Slate ID").set_index("Slate ID")["Score"]
        out["Score Change"] = (out["Score"] - out["Slate ID"].map(prev)).astype("Int64")
    else:
        out["Score Change"] = pd.array([pd.NA] * len(out), dtype="Int64")
    out["Score"] = out["Score"].astype("Int64")
    out["Score Date"] = date
    return out[COLUMNS].reset_index(drop=True)


def check(df: pd.DataFrame, previous: pd.DataFrame | None, name: str, max_swing: float) -> list[str]:
    problems = []
    if df.empty:
        problems.append(f"{name}: no rows")
    n_unmapped = df["Slate ID"].isna().sum()
    if n_unmapped:
        problems.append(f"{name}: {n_unmapped} students have no Slate ID in the key (key out of date?)")
    n_dup = df["Slate ID"].dropna().duplicated().sum()
    if n_dup:
        problems.append(f"{name}: {n_dup} duplicate Slate IDs")
    bad = (~df["Score"].between(1, 100)).sum()
    if bad:
        problems.append(f"{name}: {bad} scores missing or outside 1-100")
    if previous is not None and len(previous):
        swing = abs(len(df) - len(previous)) / len(previous)
        if swing > max_swing and abs(len(df) - len(previous)) > MIN_SWING_ROWS:
            problems.append(f"{name}: {len(df)} rows vs {len(previous)} last time "
                            f"({swing:.0%} change, limit {max_swing:.0%})")
    return problems


def slate_upload(cfg: dict, out_root: Path, key_path: str, as_of: pd.Timestamp,
                 out_dir: str | None = None, max_swing: float = 0.10, force: bool = False) -> dict:
    scored_path = out_root / "scored_current_cycle.csv"
    if not scored_path.exists():
        raise UploadCheckFailed(f"{scored_path} not found. Run `python -m scoring run ...` first.")
    scored = pd.read_csv(scored_path, dtype={"id": str}, low_memory=False)
    key = pd.read_csv(key_path, dtype=str)
    if not {"Slate ID", "Study ID"} <= set(key.columns):
        raise UploadCheckFailed("key file needs Slate ID and Study ID columns")

    dest = Path(out_dir) if out_dir else out_root / "slate_upload"
    dest.mkdir(parents=True, exist_ok=True)
    date = as_of.strftime("%Y-%m-%d")
    built, problems = {}, []
    for stage, name in EXPORTS.items():
        prev = _previous(dest, name, date)
        df = build(scored, key, stage, date, prev)
        problems += check(df, prev, name, max_swing)
        built[name] = df
    if problems and not force:
        raise UploadCheckFailed("Nothing written:\n  " + "\n  ".join(problems))
    paths = {}
    for name, df in built.items():
        p = dest / f"{name}_{date}.csv"
        df.dropna(subset=["Slate ID"]).to_csv(p, index=False)
        paths[name] = (p, len(df))
    return {"paths": paths, "warnings": problems}
