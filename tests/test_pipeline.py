import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from make_sample_data import cohort  # noqa: E402
from scoring.data import build_features, canonicalize, load_config, stage_feature_lists  # noqa: E402
from scoring.modeling import tier, train_all  # noqa: E402
from scoring.score import days_before_term, score  # noqa: E402


@pytest.fixture(scope="module")
def cfg():
    return load_config(ROOT / "config" / "config.yaml")


@pytest.fixture(scope="module")
def history(cfg):
    rng = np.random.default_rng(1)
    raw = pd.concat([cohort(y, 2500, rng) for y in (2024, 2025, 2026)], ignore_index=True).astype(str)
    return canonicalize(raw.replace({"nan": None, "NaT": None, "None": None}), cfg)


def one_person(cfg, **overrides):
    row = {"Person ID": "X1", "Entry Term": "Fall 2026", "Student Type": "First-Year",
           "Inquiry Date": "09/01/2025", "Application Submitted Date": "10/15/2025",
           "Admit Date": "02/10/2026", "Deposit Date": "04/01/2026", "Enrolled at Census": "Y",
           "First Campus Visit Date": "03/15/2026", "FAFSA Received Date": "01/05/2026",
           "FAFSA School Rank": "2", "Merit Award": "$9,000", "Net Price": "24,000", "State": "OH"}
    row.update(overrides)
    return canonicalize(pd.DataFrame([row]), cfg)


def test_snapshot_hides_future_events(cfg):
    df = one_person(cfg)
    # Dec 1, 2025: applied, not yet admitted, no visit, no FAFSA
    days = days_before_term(pd.Timestamp("2025-12-01"), 2026, cfg)
    f = build_features(df, cfg, cutoff_days=days).iloc[0]
    assert f["pop_app_to_admit"] == 1 and f["pop_admit_to_enroll"] == 0
    assert f["visited"] == 0 and f["fafsa_filed"] == 0
    assert pd.isna(f["merit_award"]) and pd.isna(f["fafsa_rank"]) and pd.isna(f["days_admit_before_term"])
    # outcomes are still the final truth (they're the targets)
    assert f["admitted"] == 1 and f["enrolled"] == 1


def test_snapshot_after_events(cfg):
    df = one_person(cfg)
    days = days_before_term(pd.Timestamp("2026-03-20"), 2026, cfg)
    f = build_features(df, cfg, cutoff_days=days).iloc[0]
    assert f["pop_admit_to_enroll"] == 1 and f["pop_deposited"] == 0
    assert f["visited"] == 1 and f["fafsa_filed"] == 1 and f["merit_award"] == 9000


def test_enrolled_implies_admitted_and_applied(cfg):
    df = one_person(cfg, **{"Admit Date": "", "Application Submitted Date": ""})
    f = build_features(df, cfg).iloc[0]
    assert f["applied"] == 1 and f["admitted"] == 1


def test_column_map_is_case_insensitive_and_tolerates_missing(cfg):
    raw = pd.DataFrame([{"person id": "A", "ENTRY TERM": "Fall 2025", "student type": "First-Year"}])
    df = canonicalize(raw, cfg)
    assert df.loc[0, "entry_year"] == 2025
    assert "hs_gpa" in df.attrs["missing_columns"]


def test_population_filter_drops_transfers(cfg):
    raw = pd.DataFrame([{"Person ID": "A", "Entry Term": "Fall 2025", "Student Type": "Transfer"},
                        {"Person ID": "B", "Entry Term": "Fall 2025", "Student Type": "first-year"}])
    assert canonicalize(raw, cfg)["id"].tolist() == ["B"]


def test_demographics_can_never_be_features(cfg, history):
    f = build_features(history, cfg)
    with pytest.raises(ValueError):
        stage_feature_lists(f, {"categorical": ["ethnicity"]}, cfg)


def test_tiers_are_ordered():
    p = np.array([0.9, 0.7, 0.5, 0.3, 0.1])
    assert list(tier(p, [0.8, 0.6, 0.4, 0.2], list("ABCDE"))) == list("ABCDE")


def test_end_to_end(cfg, history):
    as_of = pd.Timestamp("2027-01-15")
    days = days_before_term(as_of, 2027, cfg)
    bundle = train_all(history, cfg, days)
    fitted = [s for s in bundle["stages"].values() if s["chosen"] != "historical rate"]
    assert len(fitted) >= 2
    for s in fitted:
        assert s["holdout"]["auc"] > 0.6, s["label"]
    bt = bundle["backtest"]
    assert abs(bt["projected"] - bt["actual"]) / bt["actual"] < 0.2

    rng = np.random.default_rng(2)
    live = cohort(2027, 2500, rng, today=as_of).astype(str).replace({"nan": None, "NaT": None, "None": None})
    scored, summary = score(canonicalize(live, cfg), bundle, cfg, as_of)
    assert scored["p_next_step"].between(0, 1).all()
    assert (scored["p_enroll"] <= scored["p_next_step"] + 1e-9).all()
    assert scored["id"].is_unique
    assert set(scored["tier"]) <= set("ABCDE")
    assert summary["projected_enroll"].sum() > 0
