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


def _weighted(stats: dict, weights: list, num: str, den: str) -> float:
    years = sorted(stats)[-len(weights):]
    w = weights[-len(years):]
    n = sum(wi * stats[y][den] for wi, y in zip(w, years))
    return sum(wi * stats[y][num] for wi, y in zip(w, years)) / n if n else float("nan")


def volume_guard(scored: pd.DataFrame, f: pd.DataFrame, bundle: dict, cfg: dict) -> list[dict]:
    """When an origin source's inquiry pool is far bigger than any past class at this date
    (e.g. a list load that went wrong), the model is extrapolating. For those inquiries the
    projection uses the source's historical enroll rate per name instead; scores, tiers and
    ranking are left alone. Changes scored['p_enroll'] in place and returns what it changed."""
    multiple = cfg.get("model", {}).get("inquiry_volume_guard", 2.0)
    stats = {int(k): v for k, v in (bundle.get("year_stats") or {}).items()}
    if not multiple or not stats or "first_source" not in f:
        return []
    inq = f[f["pop_inquiry_to_app"] == 1]
    src = inq.set_index("id")["first_source"].fillna("Unknown")
    rows = scored["current_stage"].eq("Inquiry")
    group = scored.loc[rows, "id"].map(src)
    changes = []
    for g, n_now in group.value_counts().items():
        past = [stats[y].get("inquiry_by_source", {}).get(g, [0, 0]) for y in sorted(stats)]
        biggest = max((n for n, _ in past), default=0)
        if biggest < 100 or n_now <= multiple * biggest:
            continue
        rate = sum(e for _, e in past) / max(1, sum(n for n, _ in past))
        idx = group.index[group == g]
        before = float(scored.loc[idx, "p_enroll"].sum())
        after = rate * n_now
        if before > after:  # only ever pulls an inflated pool down
            scored.loc[idx, "p_enroll"] = (scored.loc[idx, "p_enroll"] * after / before).round(6)
            changes.append({"origin_source": g, "inquiries": int(n_now), "largest_past_pool": int(biggest),
                            "model_enrollees": round(before, 1), "historical_rate_enrollees": round(after, 1)})
    return changes


PACE = "Pace (last year's same-date rates)"


def scenarios(summary: pd.DataFrame, f: pd.DataFrame, bundle: dict, cfg: dict) -> pd.DataFrame:
    """Three ways to project the class, so planning can use a range instead of one number.

    model: the stage models as trained (all past classes count equally).
    recent: same, but melt and late enrollees are weighted toward the newest class.
    like_last_year: today's applicants and deposits convert at last year's rates from the same
    date. Inquiries and late enrollees use last year's counts, because inquiry pools swing with
    purchased names and aren't comparable year to year.
    like_last_year_by_source: the same, but each origin source's applicants convert at that
    source's rate last year, so a shift in the applicant mix counts. Sources with fewer than 20
    applicants last year use last year's overall rate.
    """
    stats = bundle.get("year_stats")
    if not stats:
        return pd.DataFrame()
    stats = {int(k): v for k, v in stats.items()}
    weights = cfg.get("model", {}).get("recency_weights", [1])
    proj = dict(zip(summary["current_stage"], summary["projected_enroll"]))
    people = dict(zip(summary["current_stage"], summary["people"]))
    n_dep, n_app = people.get("Deposited", 0) or 0, people.get("Applicant", 0) or 0
    in_funnel = int(f["in_funnel"].sum())
    late_model = proj.get("Not in funnel yet (estimated)", 0)
    last = stats[max(stats)]
    show_w = _weighted(stats, weights, "deposit_to_enroll_enrolled", "deposit_to_enroll_n")
    yrs = sorted(stats)[-len(weights):]
    w = weights[-len(yrs):]
    late_w = sum(wi * stats[y]["late"] for wi, y in zip(w, yrs)) / sum(w)
    rate = lambda k: last[f"{k}_enrolled"] / last[f"{k}_n"] if last[f"{k}_n"] else 0.0
    # Pace: last year's same-date results carried forward. Inquiries as last year's count (inquiry
    # pools swing with list buys, so a per-name rate doesn't travel), applicants and deposits at
    # last year's same-date rates, late adds at the per-class average. In the Fall 2025/2026
    # backtests (five snapshots each) it missed by 3.9% on average and 8% at most; the model
    # alone missed by 13%. The model still ranks students and shows engagement shifts.
    rows = [
        (PACE, last["inquiry_to_app_enrolled"], n_app * rate("app_to_enroll"),
         n_dep * rate("deposit_to_enroll"), late_model),
        ("Model", proj.get("Inquiry", 0), proj.get("Applicant", 0), proj.get("Deposited", 0), late_model),
        ("Model, recent-year melt and late adds", proj.get("Inquiry", 0), proj.get("Applicant", 0),
         n_dep * show_w, late_w),
    ]
    by_src = last.get("app_by_source")
    if by_src and "first_source" in f and "pop_app_to_enroll" in f:
        overall = rate("app_to_enroll")
        apps = f.loc[f["pop_app_to_enroll"] == 1, "first_source"].fillna("Unknown")
        src_rate = {k: e / n for k, (n, e) in by_src.items() if n >= 20}
        from_apps = float(apps.map(src_rate).fillna(overall).sum())
        rows.append((f"Pace, applicants by origin source", last["inquiry_to_app_enrolled"],
                     from_apps, n_dep * rate("deposit_to_enroll"), late_model))
    out = pd.DataFrame(rows, columns=["scenario", "from_inquiries", "from_applicants", "from_deposits",
                                      "not_in_funnel_yet"])
    out["projected_class"] = out.iloc[:, 1:].sum(axis=1)
    return out.round(1)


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

    guard = volume_guard(scored, f, bundle, cfg)
    for g in guard:
        warnings.warn(f"{g['origin_source']}: {g['inquiries']:,} inquiries vs at most {g['largest_past_pool']:,} "
                      f"in past classes; projecting {g['historical_rate_enrollees']} enrollees from them at the "
                      f"historical rate instead of the model's {g['model_enrollees']}.")
    summary = (scored.groupby("current_stage")
               .agg(people=("id", "size"), projected_next_step=("p_next_step", "sum"),
                    projected_enroll=("p_enroll", "sum"))
               .reindex(list(STAGE_NAMES.values())).dropna(how="all").reset_index())
    n_dep = int(f["pop_deposited"].sum())
    extra = ([] if "deposit_to_enroll" in stages else
             [{"current_stage": "Deposited", "people": n_dep, "projected_enroll": n_dep * bundle["deposit_show_rate"]}])
    extra += [{"current_stage": "Not in funnel yet (estimated)", "people": np.nan,
              "projected_enroll": bundle.get("late_enrollees",
                                             bundle.get("late_enroll_ratio", 0) * int(f["in_funnel"].sum()))}]
    summary = pd.concat([summary, pd.DataFrame(extra)], ignore_index=True).round(1)
    summary.attrs["scenarios"] = scenarios(summary, f, bundle, cfg)
    summary.attrs["volume_guard"] = guard
    order = {"Deposited": 0, "Applicant": 1, "Inquiry": 2}
    scored = scored.sort_values(["current_stage", "p_next_step"], key=lambda c: c.map(order) if c.name == "current_stage" else -c)
    return scored, summary
