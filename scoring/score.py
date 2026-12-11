"""Score the current cycle with trained stage models and project the incoming class."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from .data import add_feeder, build_features, term_start
from .modeling import _X, reason_codes, tier

STAGE_ORDER = ["inquiry_to_app", "app_to_enroll", "deposit_to_enroll"]
STAGE_NAMES = {"inquiry_to_app": "Inquiry", "app_to_enroll": "Applicant", "deposit_to_enroll": "Deposited"}


def days_before_term(as_of: pd.Timestamp, entry_year: int, cfg: dict) -> int:
    return int((term_start(pd.Series([entry_year]), cfg).iloc[0] - as_of).days)


def score(base: pd.DataFrame, bundle: dict, cfg: dict, as_of: pd.Timestamp,
          activities: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    years = base["entry_year"].unique()
    if len(years) != 1:
        raise ValueError(f"Score one entry cohort at a time; found {sorted(years)}")
    days = days_before_term(as_of, int(years[0]), cfg)
    if abs(days - bundle["cutoff_days"]) > 14:
        warnings.warn(f"Models were trained for {bundle['cutoff_days']} days before term, but this file is "
                      f"{days} days out. Retrain with --as-of {as_of:%Y-%m-%d} for calibrated numbers.")

    stages = bundle["stages"]
    if "feeder_index" not in base:
        base = add_feeder(base, lookup=bundle.get("feeder_lookup", {}))
    f = build_features(base, cfg, cutoff_days=days, activities=activities)
    closed = {s.lower() for s in cfg["data"].get("closed_statuses", [])}
    if "app_status" in f:
        f.loc[f["app_status"].fillna("").str.lower().isin(closed), [f"pop_{s}" for s in STAGE_ORDER]] = 0
    labels = cfg.get("model", {}).get("tiers", list("ABCDE"))

    out = []
    for s in STAGE_ORDER:
        sub = f[f[f"pop_{s}"] == 1].reset_index(drop=True)
        if s not in stages or sub.empty:
            continue
        m = stages[s]
        num, binary, cat = (m["features"][k] for k in ("numeric", "binary", "categorical"))
        X = _X(sub, num, binary, cat)
        p_next = m["model"].predict_proba(X)[:, 1]
        pos, neg = reason_codes(m["lr"], X, num, binary, cat, m["lr_ref_mean"])
        out.append(pd.DataFrame({
            "id": sub["id"],
            "current_stage": STAGE_NAMES[s],
            "next_step": m["label"],
            "p_next_step": p_next.round(4),
            "p_enroll": (p_next * m["enroll_given_next"]).round(4),
            "stage_score": np.round(p_next * 100).astype(int),
            "tier": tier(p_next, m["tier_cuts"], labels),
            "helping": pos,
            "hurting": neg,
        }))
    scored = pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["id", "current_stage", "p_next_step", "p_enroll"])

    summary = (scored.groupby("current_stage")
               .agg(people=("id", "size"), projected_next_step=("p_next_step", "sum"),
                    projected_enroll=("p_enroll", "sum"))
               .reindex(list(STAGE_NAMES.values())).dropna(how="all").reset_index())
    n_dep = int(f["pop_deposited"].sum())
    extra = ([] if "deposit_to_enroll" in stages else
             [{"current_stage": "Deposited", "people": n_dep, "projected_enroll": n_dep * bundle["deposit_show_rate"]}])
    extra += [{"current_stage": "Not in funnel yet (estimated)", "people": np.nan,
              "projected_enroll": bundle["late_enroll_ratio"] * int(f["in_funnel"].sum())}]
    summary = pd.concat([summary, pd.DataFrame(extra)], ignore_index=True).round(1)
    order = {"Deposited": 0, "Applicant": 1, "Inquiry": 2}
    scored = scored.sort_values(["current_stage", "p_next_step"], key=lambda c: c.map(order) if c.name == "current_stage" else -c)
    return scored, summary
