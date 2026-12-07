"""Points scorecards that can be rebuilt as rules inside Slate.

Every feature is cut into a few bands ("2-3 email clicks", "50 to under 100 mi"), a
logistic regression learns a weight per band, and the weights are rescaled to whole
points so the best possible student totals `max_points`. Slate then only has to add up
points; no model has to run there.

A Slate score doesn't know what month it is, so each scorecard is trained on several
snapshots of past cycles stacked together (fall through late spring). It ranks students
consistently all year. Calibrated class projections stay with the Python pipeline.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import OneHotEncoder

from .data import add_feeder, build_features, label, stage_feature_lists
from .modeling import _X, make_model

COUNT_PREFIX = "n_"
MISSING = {"days_since_last_activity": "No activity yet", "test_score": "No score"}


def _num_label(lo, hi, integer):
    if integer:
        if lo is None:
            return "0" if hi == 1 else f"under {hi:g}"
        if hi is None:
            return f"{lo:g}+"
        return f"{lo:g}" if hi - lo == 1 else f"{lo:g}–{hi - 1:g}"
    if lo is None:
        return f"under {hi:g}"
    if hi is None:
        return f"{lo:g} or more"
    return f"{lo:g} to under {hi:g}"


def features_for(stage_cfg: dict, card_cfg: dict) -> dict:
    drop = set(card_cfg.get("drop", []))
    feats = {}
    for kind in ["numeric", "binary", "categorical"]:
        for c in stage_cfg.get(kind, []):
            c = "distance_miles" if c == "log_distance" else c
            if c not in drop:
                feats[c] = kind
    return feats


def edges_for(feat: str, card_cfg: dict):
    bins = card_cfg.get("bins", {})
    if feat in bins:
        return bins[feat]
    if feat.startswith(COUNT_PREFIX):
        return bins.get("counts", [1, 2, 4, 8])
    return None


def band(series: pd.Series, feat: str, kind: str, card_cfg: dict, levels: list | None = None) -> pd.Series:
    """Turn one feature into band labels."""
    if kind == "binary":
        return series.fillna(0).astype(int).map({1: "Yes", 0: "No"})
    if kind == "categorical":
        s = series.astype("string").fillna("Unknown")
        return s.where(s.isin(levels), "Other") if levels is not None else s
    edges = edges_for(feat, card_cfg)
    if edges is None:
        raise ValueError(f"No scorecard bins for numeric feature '{feat}'; add scorecard.bins.{feat} to the config")
    integer = feat.startswith(COUNT_PREFIX) or feat.startswith("days_")
    out = pd.Series(MISSING.get(feat, "Missing"), index=series.index, dtype=object)
    bounds = [None] + list(edges) + [None]
    for lo, hi in zip(bounds[:-1], bounds[1:]):
        m = series.notna()
        if lo is not None:
            m &= series >= lo
        if hi is not None:
            m &= series < hi
        out[m] = _num_label(lo, hi, integer)
    return out


def band_order(feat: str, kind: str, card_cfg: dict, seen: list) -> list:
    if kind == "binary":
        return ["Yes", "No"]
    if kind == "categorical":
        return sorted(seen, key=lambda v: (v in ("Other", "Unknown"), v))
    edges = edges_for(feat, card_cfg)
    integer = feat.startswith(COUNT_PREFIX) or feat.startswith("days_")
    bounds = [None] + list(edges) + [None]
    order = [_num_label(lo, hi, integer) for lo, hi in zip(bounds[:-1], bounds[1:])]
    return order + [MISSING.get(feat, "Missing")]


def stacked(base, cfg, stage, activities, days_list):
    """People at `stage` on each snapshot day of each past cycle, stacked."""
    frames = []
    for d in days_list:
        f = build_features(base, cfg, cutoff_days=d, activities=activities)
        if "distance_miles" not in f and "log_distance" in f:
            f["distance_miles"] = np.expm1(f["log_distance"])
        pop = f[f[f"pop_{stage}"] == 1].copy()
        pop["_snapshot"] = d
        frames.append(pop)
    return pd.concat(frames, ignore_index=True)


def _banded(pop, feats, card_cfg, levels):
    return pd.DataFrame({c: band(pop[c], c, k, card_cfg, levels.get(c)) for c, k in feats.items()})


def _fit_points(B, y, feats, card_cfg):
    enc = OneHotEncoder(handle_unknown="ignore", sparse_output=False).fit(B)
    lr = LogisticRegression(C=card_cfg.get("C", 0.3), max_iter=5000).fit(enc.transform(B), y)
    coefs = dict(zip(enc.get_feature_names_out(), lr.coef_[0]))
    raw = {}
    for c in feats:
        for v in enc.categories_[list(B.columns).index(c)]:
            raw[(c, v)] = coefs[f"{c}_{v}"]
    nonneg = set(card_cfg.get("never_negative", []))
    for c in nonneg & {c for c, k in feats.items() if k == "binary"}:
        if (c, "Yes") in raw and (c, "No") in raw and raw[(c, "Yes")] < raw[(c, "No")]:
            raw[(c, "Yes")] = raw[(c, "No")]
    if card_cfg.get("monotonic", True):
        for c, k in feats.items():
            if k != "numeric":
                continue
            order = [v for v in band_order(c, k, card_cfg, []) if (c, v) in raw and v != MISSING.get(c, "Missing")]
            if len(order) < 3:
                continue
            w = [max(1, int((B[c] == v).sum())) for v in order]
            direction = True if c in nonneg else "auto"
            with warnings.catch_warnings():  # "auto" warns when the direction is a coin flip; fine here
                warnings.simplefilter("ignore", UserWarning)
                fit = IsotonicRegression(increasing=direction).fit(range(len(order)), [raw[(c, v)] for v in order],
                                                                   sample_weight=w).predict(range(len(order)))
            raw.update({(c, v): float(x) for v, x in zip(order, fit)})
    for c in card_cfg.get("missing_is_lowest", []):
        miss = (c, MISSING.get(c, "Missing"))
        others = [v for (cc, b), v in raw.items() if cc == c and (cc, b) != miss]
        if miss in raw and others:
            raw[miss] = min(others)
    floor = {c: min(v for (cc, _), v in raw.items() if cc == c) for c in feats}
    shifted = {k: v - floor[k[0]] for k, v in raw.items()}
    top = sum(max(v for (cc, _), v in shifted.items() if cc == c) for c in feats) or 1
    scale = card_cfg.get("max_points", 100) / top
    return {k: int(round(v * scale)) for k, v in shifted.items()}


def points_for(B: pd.DataFrame, pts: dict) -> np.ndarray:
    total = np.zeros(len(B), dtype=int)
    for c in B.columns:
        total += B[c].map(lambda v, c=c: pts.get((c, v), 0)).astype(int).values
    return total


def build_scorecard(base, cfg, stage, activities=None) -> dict | None:
    card_cfg = cfg.get("scorecard", {})
    stage_cfg = cfg["stages"][stage]
    days_list = card_cfg.get("snapshots_days_before_term", [300, 240, 180, 120, 75])
    years_all = sorted(int(v) for v in base["entry_year"].unique())
    pop = stacked(add_feeder(base), cfg, stage, activities, days_list)
    # same rows, with feeder rebuilt from training years only (for the holdout check)
    pop_val = stacked(add_feeder(base, years_all[:-1]), cfg, stage, activities, days_list) if len(years_all) >= 2 else pop
    feats = {c: k for c, k in features_for(stage_cfg, card_cfg).items()
             if c in pop and pop[c].notna().any() and pop[c].nunique(dropna=False) > 1}
    if pop.empty or not feats:
        return None
    y = pop[stage_cfg["target"]].astype(int).values
    min_count = cfg.get("model", {}).get("min_category_count", 25)
    levels = {c: [v for v, n in pop[c].astype("string").fillna("Unknown").value_counts().items() if n >= min_count]
              for c, k in feats.items() if k == "categorical"}
    B = _banded(pop, feats, card_cfg, levels)
    Bv = _banded(pop_val, feats, card_cfg, levels)

    years = sorted(int(v) for v in pop["entry_year"].unique())
    validation = None
    if len(years) >= 2 and len(np.unique(y)) == 2:
        test = (pop["entry_year"] == years[-1]).values
        if len(np.unique(y[~test])) == 2:
            pts = _fit_points(Bv[~test], y[~test], feats, card_cfg)
            s_test = points_for(Bv[test], pts)
            per = []
            for d in days_list:
                m = pop.loc[test, "_snapshot"].values == d
                if m.sum() and len(np.unique(y[test][m])) == 2:
                    per.append({"days_before_term": d, "n": int(m.sum()),
                                "auc": float(roc_auc_score(y[test][m], s_test[m]))})
            num, binary, cat, _ = stage_feature_lists(pop, stage_cfg, cfg)
            X = _X(pop_val, num, binary, cat)
            full = make_model("logistic", num, binary, cat, min_count).fit(X[~test], y[~test])
            validation = {"year": years[-1], "auc": float(roc_auc_score(y[test], s_test)),
                          "full_model_auc": float(roc_auc_score(y[test], full.predict_proba(X[test])[:, 1])),
                          "by_snapshot": per, "bands": _band_table(s_test, y[test])}

    pts = _fit_points(B, y, feats, card_cfg)
    total = points_for(B, pts)
    rows = []
    for c, k in feats.items():
        for v in band_order(c, k, card_cfg, list(B[c].unique())):
            if (c, v) in pts:
                rows.append({"feature": c, "feature_label": label(c), "band": v, "points": pts[(c, v)],
                             "share_of_people": float((B[c] == v).mean())})
    cuts = np.quantile(total, [0.8, 0.6, 0.4, 0.2]).round().astype(int).tolist()
    return {"stage": stage, "label": stage_cfg.get("label", stage), "snapshots": days_list,
            "features": feats, "levels": levels, "points": pts, "table": rows,
            "tier_cuts": cuts, "validation": validation, "bands_all": _band_table(total, y),
            "n_rows": int(len(pop)), "max_points": card_cfg.get("max_points", 100)}


def _band_table(points, y, width=10):
    d = pd.DataFrame({"pts": points, "y": y})
    d["band"] = (d["pts"] // width) * width
    g = d.groupby("band")["y"].agg(["size", "mean"]).reset_index()
    return [{"band": f"{int(b)}–{int(b) + width - 1}", "n": int(n), "rate": float(r)}
            for b, n, r in g.itertuples(index=False)]


def apply_scorecard(f: pd.DataFrame, card: dict, cfg: dict) -> pd.DataFrame:
    """Points per feature and total, for checking a Slate build against Python."""
    if "distance_miles" not in f and "log_distance" in f:
        f = f.assign(distance_miles=np.expm1(f["log_distance"]))
    B = _banded(f, card["features"], cfg.get("scorecard", {}), card["levels"])
    out = pd.DataFrame({"id": f["id"].values})
    for c in B.columns:
        out[f"{c} band"] = B[c].values
        out[f"{c} pts"] = B[c].map(lambda v, c=c: card["points"].get((c, v), 0)).values
    out["total_points"] = out[[c for c in out.columns if c.endswith(" pts")]].sum(axis=1)
    labels = cfg.get("model", {}).get("tiers", list("ABCDE"))
    out["tier"] = [next((t for t, cut in zip(labels, card["tier_cuts"]) if p >= cut), labels[-1])
                   for p in out["total_points"]]
    return out


def table_frame(cards: dict) -> pd.DataFrame:
    rows = [{"stage": c["label"], **r} for c in cards.values() if c for r in c["table"]]
    return pd.DataFrame(rows)
