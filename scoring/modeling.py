"""Train, validate, and explain the stage models."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .data import add_feeder, build_features, label, stage_feature_lists


def _preprocessor(num, binary, cat, min_count):
    parts = []
    if num:
        parts.append(("num", Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True)),
                                       ("scale", StandardScaler())]), num))
    if binary:
        parts.append(("bin", SimpleImputer(strategy="constant", fill_value=0), binary))
    if cat:
        parts.append(("cat", Pipeline([
            ("impute", SimpleImputer(strategy="constant", fill_value="Unknown")),
            ("onehot", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=min_count,
                                     sparse_output=False)),
        ]), cat))
    return ColumnTransformer(parts, verbose_feature_names_out=True)


def _gbm():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=250,
                                          l2_regularization=1.0, min_samples_leaf=40, random_state=0)


def make_model(kind, num, binary, cat, min_count=25):
    pre = _preprocessor(num, binary, cat, min_count)
    if kind == "logistic":
        clf = LogisticRegression(C=0.5, max_iter=5000)
    elif kind == "elasticnet":
        clf = LogisticRegression(penalty="elasticnet", solver="saga", l1_ratio=0.5, C=0.5, max_iter=5000)
    elif kind == "gbm":
        clf = _gbm()
    elif kind == "rf":
        clf = RandomForestClassifier(n_estimators=300, min_samples_leaf=30, max_features="sqrt",
                                     n_jobs=-1, random_state=0)
    elif kind == "blend":  # average of logistic and gradient boosting probabilities
        clf = VotingClassifier([("lr", LogisticRegression(C=0.5, max_iter=5000)), ("gbm", _gbm())], voting="soft")
    else:
        raise ValueError(f"Unknown model kind {kind}")
    return Pipeline([("pre", pre), ("clf", clf)])


class RateModel:
    """Fallback when a stage has too few people (or one outcome) to fit: predicts the historical rate."""
    kind = "historical rate"

    def fit(self, X, y):
        self.rate_ = float(np.mean(y)) if len(y) else 0.0
        return self

    def predict_proba(self, X):
        return np.column_stack([np.full(len(X), 1 - self.rate_), np.full(len(X), self.rate_)])


MIN_PER_CLASS = 10


def _fit(kind, X, y, num, binary, cat, min_count, weight=None):
    if len(y) == 0 or min(np.bincount(y, minlength=2)) < MIN_PER_CLASS:
        return RateModel().fit(X, y)
    m = make_model(kind, num, binary, cat, min_count)
    return m.fit(X, y) if weight is None else m.fit(X, y, clf__sample_weight=weight)


def year_weights(years: pd.Series, cfg: dict) -> np.ndarray | None:
    """Per-row training weights from model.train_recency_weights (oldest to newest class).
    None when not set, which weighs every class equally."""
    w = cfg.get("model", {}).get("train_recency_weights")
    if not w:
        return None
    order = sorted(int(v) for v in years.unique())
    w = list(w)[-len(order):]
    w = [w[0]] * (len(order) - len(w)) + w
    return years.astype(int).map(dict(zip(order, w))).astype(float).values


def _X(f, num, binary, cat):
    X = f[num + binary + cat].copy()
    for c in cat:
        X[c] = X[c].astype(object).where(X[c].notna(), np.nan)
    for c in num + binary:
        X[c] = pd.to_numeric(X[c], errors="coerce").astype(float)
    return X


def evaluate(y, p) -> dict:
    y = np.asarray(y)
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    out = {
        "n": int(len(y)),
        "actual_total": int(y.sum()),
        "predicted_total": float(p.sum()),
        "base_rate": float(y.mean()) if len(y) else float("nan"),
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else float("nan"),
    }
    out["deciles"] = decile_table(y, p)
    return out


def decile_table(y, p) -> list[dict]:
    d = pd.DataFrame({"y": y, "p": p})
    d["decile"] = 10 - pd.qcut(d["p"].rank(method="first"), 10, labels=False)  # 1 = highest scores
    base = d["y"].mean()
    rows = []
    for dec, g in d.groupby("decile"):
        rows.append({"decile": int(dec), "n": int(len(g)), "predicted": float(g["p"].mean()),
                     "actual": float(g["y"].mean()), "lift": float(g["y"].mean() / base) if base else float("nan")})
    return sorted(rows, key=lambda r: r["decile"])


def fairness(f, y, p, groups) -> list[dict]:
    rows = []
    for g in groups:
        if g not in f:
            continue
        col = f[g].astype("string").fillna("Unknown")
        for val, idx in col.groupby(col).groups.items():
            yy, pp = np.asarray(y)[f.index.get_indexer(idx)], np.asarray(p)[f.index.get_indexer(idx)]
            if len(yy) < 30:
                continue
            rows.append({"group": g, "value": str(val), "n": int(len(yy)), "actual": float(yy.mean()),
                         "predicted": float(pp.mean()),
                         "auc": float(roc_auc_score(yy, pp)) if len(np.unique(yy)) == 2 else float("nan")})
    return rows


# ---------- explanation ----------

def _feature_map(model, num, binary, cat):
    """Map each transformed column to the original feature it came from."""
    names = model.named_steps["pre"].get_feature_names_out()
    owner = []
    for n in names:
        block, rest = n.split("__", 1)
        if block == "num":
            orig = rest.replace("missingindicator_", "")
        elif block == "bin":
            orig = rest
        else:
            orig = max((c for c in cat if rest.startswith(c + "_")), key=len)
        owner.append(orig)
    return names, owner


def drivers(lr_model, num, binary, cat, top=14) -> list[dict]:
    names, owner = _feature_map(lr_model, num, binary, cat)
    coefs = lr_model.named_steps["clf"].coef_[0]
    rows = []
    for n, o, c in zip(names, owner, coefs):
        block, rest = n.split("__", 1)
        if rest.startswith("missingindicator_"):
            text = f"{label(o)} missing"
        elif block == "num":
            text = f"{label(o)} (+1 SD)"
        elif block == "bin":
            text = label(o)
        else:
            level = rest[len(o) + 1:]
            text = f"{label(o)}: {'Other (rare)' if level == 'infrequent_sklearn' else level}"
        rows.append({"feature": o, "text": text, "coef": float(c), "odds_ratio": float(np.exp(c))})
    rows.sort(key=lambda r: abs(r["coef"]), reverse=True)
    return rows[:top]


def reason_codes(lr_model, X, num, binary, cat, ref_mean, n_pos=3, n_neg=2):
    """Per-person top factors pushing the score up and down, relative to the average student."""
    if not isinstance(lr_model, Pipeline):
        return [""] * len(X), [""] * len(X)
    names, owner = _feature_map(lr_model, num, binary, cat)
    Xt = lr_model.named_steps["pre"].transform(X)
    contrib = (Xt - ref_mean) * lr_model.named_steps["clf"].coef_[0]
    feats = list(dict.fromkeys(owner))
    owner = np.array(owner)
    by_feat = np.column_stack([contrib[:, owner == f].sum(axis=1) for f in feats])

    def describe(f, v):
        if f in cat:
            return f"{label(f)}: {v if isinstance(v, str) else 'Unknown'}"
        if f in binary:
            return label(f) if v == 1 else f"{label(f)}: no"
        if pd.isna(v):
            return f"{label(f)}: missing"
        if f == "log_distance":
            return f"Distance: {np.expm1(v):,.0f} mi"
        if f.startswith("days_"):
            return f"{label(f)}: {v:,.0f}"
        return f"{label(f)}: {v:g}"

    pos, neg = [], []
    Xv = X.reset_index(drop=True)
    for i in range(len(X)):
        order = np.argsort(by_feat[i])
        pos.append("; ".join(describe(feats[j], Xv.at[i, feats[j]]) for j in order[::-1][:n_pos] if by_feat[i, j] > 0.05))
        neg.append("; ".join(describe(feats[j], Xv.at[i, feats[j]]) for j in order[:n_neg] if by_feat[i, j] < -0.05))
    return pos, neg


# ---------- stage training ----------

def train_stage(f: pd.DataFrame, name: str, stage_cfg: dict, cfg: dict, f_val: pd.DataFrame | None = None) -> dict:
    """Fit one stage on people sitting at that stage at the snapshot; validate on the latest cohort.

    `f_val` is the same people with history-based features (feeder school) rebuilt from the
    training years only, so the holdout year never informs its own test.
    """
    pop = f[f[f"pop_{name}"] == 1].reset_index(drop=True)
    y = pop[stage_cfg["target"]].astype(int).values
    num, binary, cat, dropped = stage_feature_lists(pop, stage_cfg, cfg)
    X = _X(pop, num, binary, cat)
    pop_val = f_val[f_val[f"pop_{name}"] == 1].reset_index(drop=True) if f_val is not None else pop
    Xv = _X(pop_val, num, binary, cat)
    mcfg = cfg.get("model", {})
    min_count = mcfg.get("min_category_count", 25)

    years = sorted(int(v) for v in f["entry_year"].unique())
    if len(years) >= 2:
        test_mask = (pop["entry_year"] == years[-1]).values
        validation = f"Trained on {', '.join(map(str, years[:-1]))}; tested on {years[-1]} (unseen cohort)"
    else:
        warnings.warn(f"{name}: only one cohort, falling back to a random 25% holdout")
        test_mask = np.random.default_rng(0).random(len(pop)) < 0.25
        validation = "Random 25% holdout (only one cohort available)"

    wt_all = year_weights(pop["entry_year"], cfg)
    wt_train = year_weights(pop.loc[~test_mask, "entry_year"], cfg)
    results = {}
    for kind in mcfg.get("candidates", ["logistic"]):
        m = _fit(kind, Xv[~test_mask], y[~test_mask], num, binary, cat, min_count, wt_train)
        p = m.predict_proba(Xv[test_mask])[:, 1]
        results[kind] = {"metrics": evaluate(y[test_mask], p), "p_test": p}

    metric = mcfg.get("selection_metric", "log_loss")
    chosen = min(results, key=lambda k: results[k]["metrics"][metric])
    test_pop = pop[test_mask].reset_index(drop=True)
    fair = fairness(test_pop, y[test_mask], results[chosen]["p_test"], cfg.get("fairness_groups", []))

    final = _fit(chosen, X, y, num, binary, cat, min_count, wt_all)
    lr = _fit("logistic", X, y, num, binary, cat, min_count)
    explainable = isinstance(lr, Pipeline)
    chosen_label = "historical rate" if isinstance(final, RateModel) else chosen
    cuts = np.quantile(final.predict_proba(X)[:, 1], [0.8, 0.6, 0.4, 0.2]).tolist()

    # Of those who make the next step, how many end up enrolled (1.0 for the yield stage).
    nxt = pop[stage_cfg["target"]] == 1
    egn_all = float(pop.loc[nxt, "enrolled"].mean()) if nxt.any() else 0.0
    egn_train = float(pop.loc[nxt & ~test_mask, "enrolled"].mean()) if (nxt & ~test_mask).any() else egn_all

    by_year = (pop.groupby("entry_year")[stage_cfg["target"]].agg(["count", "sum"])
               .rename(columns={"count": "n", "sum": "converted"}).reset_index())
    return {
        "name": name,
        "label": stage_cfg.get("label", name),
        "target": stage_cfg["target"],
        "features": {"numeric": num, "binary": binary, "categorical": cat},
        "dropped_features": dropped,
        "validation": validation,
        "comparison": {k: {kk: vv for kk, vv in v["metrics"].items() if kk != "deciles"} for k, v in results.items()},
        "holdout": results[chosen]["metrics"],
        "chosen": chosen_label,
        "fairness": fair,
        "drivers": drivers(lr, num, binary, cat) if explainable else [],
        "model": final,
        "lr": lr,
        "lr_ref_mean": lr.named_steps["pre"].transform(X).mean(axis=0) if explainable else None,
        "tier_cuts": cuts,
        "enroll_given_next": egn_all,
        "_backtest": {"p_test": results[chosen]["p_test"], "egn_train": egn_train},
        "by_year": [{k: int(v) for k, v in r.items()} for r in by_year.to_dict("records")],
    }


def train_all(base: pd.DataFrame, cfg: dict, cutoff_days: int, activities: pd.DataFrame | None = None) -> dict:
    years = sorted(int(v) for v in base["entry_year"].unique())
    f = build_features(add_feeder(base), cfg, cutoff_days=cutoff_days, activities=activities)
    f_val = (build_features(add_feeder(base, years[:-1]), cfg, cutoff_days=cutoff_days, activities=activities)
             if len(years) >= 2 else None)
    stages = {name: train_stage(f, name, scfg, cfg, f_val) for name, scfg in cfg["stages"].items()}

    def show_rate(mask):
        d = f[mask & (f["pop_deposited"] == 1)]
        return float(d["enrolled"].mean()) if len(d) else 1.0

    def late_per_class(mask):
        """Average late enrollees (not in the funnel at the snapshot) per past class. A count,
        not a ratio to the funnel: the funnel is mostly purchased names, so a ratio swings with
        list buys (it tripled the Fall 2025 backtest after a large Encoura load)."""
        d = f[mask]
        late = (d["enrolled"].astype(bool) & (d["in_funnel"] == 0)).groupby(d["entry_year"]).sum()
        return float(late.mean()) if len(late) else 0.0

    all_rows = pd.Series(True, index=f.index)
    # per-class snapshot counts, for recency-weighted rates and the "like last year" scenario
    year_stats = {}
    for y in years:
        d = f[f["entry_year"] == y]
        st = {"late": int((d["enrolled"].astype(bool) & (d["in_funnel"] == 0)).sum()),
              "in_funnel": int(d["in_funnel"].sum())}
        for name in ["inquiry_to_app", "app_to_enroll", "deposit_to_enroll"]:
            col = f"pop_{name}" if f"pop_{name}" in d else "pop_deposited"
            st[f"{name}_n"] = int((d[col] == 1).sum())
            st[f"{name}_enrolled"] = int(d.loc[d[col] == 1, "enrolled"].sum())
        inq = d[d["pop_inquiry_to_app"] == 1] if "pop_inquiry_to_app" in d else d.iloc[:0]
        if "first_source" in inq:
            g = inq.groupby(inq["first_source"].fillna("Unknown"))["enrolled"].agg(["size", "sum"])
            st["inquiry_by_source"] = {k: [int(r["size"]), int(r["sum"])] for k, r in g.iterrows()}
        app = d[d["pop_app_to_enroll"] == 1] if "pop_app_to_enroll" in d else d.iloc[:0]
        if "first_source" in app:
            g = app.groupby(app["first_source"].fillna("Unknown"))["enrolled"].agg(["size", "sum"])
            st["app_by_source"] = {k: [int(r["size"]), int(r["sum"])] for k, r in g.iterrows()}
        year_stats[int(y)] = st
    bundle = {"year_stats": year_stats, "stages": stages, "cutoff_days": int(cutoff_days), "years": years,
              "deposit_show_rate": show_rate(all_rows), "late_enrollees": late_per_class(all_rows)}

    if len(years) >= 2:  # project the latest class from its snapshot using only earlier cohorts
        latest = f["entry_year"] == years[-1]
        lines = []
        for name, s in stages.items():
            bt = s.pop("_backtest")
            lines.append({"stage": s["label"], "people": int(len(bt["p_test"])),
                          "projected": float((bt["p_test"] * bt["egn_train"]).sum()),
                          "actual": int(f.loc[latest & (f[f"pop_{name}"] == 1), "enrolled"].sum())})
        dep = latest & (f["pop_deposited"] == 1)
        if "deposit_to_enroll" not in stages:  # otherwise the melt model already covers them
            lines.append({"stage": "Already deposited", "people": int(dep.sum()),
                      "projected": float(dep.sum() * show_rate(~latest)), "actual": int(f.loc[dep, "enrolled"].sum())})
        lines.append({"stage": "Not in funnel yet", "people": None,
                      "projected": late_per_class(~latest),
                      "actual": int((f.loc[latest, "enrolled"].astype(bool) & (f.loc[latest, "in_funnel"] == 0)).sum())})
        bundle["backtest"] = {"year": years[-1], "lines": lines,
                              "projected": sum(l["projected"] for l in lines),
                              "actual": int(f.loc[latest, "enrolled"].sum())}
    else:
        for s in stages.values():
            s.pop("_backtest")
    return bundle


def tier(p, cuts, labels):
    out = np.full(len(p), labels[-1], dtype=object)
    for cut, lab in sorted(zip(cuts, labels[:-1]), reverse=True):
        out[(p >= cut) & (out == labels[-1])] = lab
    return out
