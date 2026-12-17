import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from make_sample_data import cohort  # noqa: E402
from scoring.data import add_engagement, add_feeder, build_features, canonicalize, load_activities, load_config, stage_feature_lists  # noqa: E402
from scoring.modeling import tier, train_all  # noqa: E402
from scoring.score import days_before_term, score  # noqa: E402
from scoring.scorecard import apply_scorecard, build_scorecard  # noqa: E402


def _clean(df):
    return df.astype(str).replace({"nan": None, "NaT": None, "None": None})


def _acts(raw):
    a = raw.rename(columns={"Study ID": "id", "Activity Date": "date"})
    a["date"] = pd.to_datetime(a["date"])
    a["feature"] = a["Activity Type"].map({"Email Open": "n_email_opens", "Email Click": "n_email_clicks",
                                           "Web Ping": "n_status_visits", "Event Attended": "n_events",
                                           "Phone Calls": "n_calls", "SMS Messages": "n_texts"})
    return a[["id", "feature", "date"]]


@pytest.fixture(scope="module")
def cfg():
    return load_config(ROOT / "config" / "config.yaml")


@pytest.fixture(scope="module")
def sample(cfg):
    rng = np.random.default_rng(1)
    parts = [cohort(y, 2500, rng) for y in (2024, 2025, 2026)]
    people = canonicalize(_clean(pd.concat([p for p, _ in parts], ignore_index=True)), cfg)
    return people, _acts(pd.concat([a for _, a in parts], ignore_index=True))


@pytest.fixture(scope="module")
def history(sample):
    return sample[0]


def one_person(cfg, **overrides):
    row = {"Study ID": "X1", "Entry Term": "Fall 2026", "Admit Type": "FTF",
           "Origin Source Date": "09/01/2025", "Application Submitted Date": "10/15/2025",
           "Admit Date": "02/10/2026", "Deposit Date": "04/01/2026", "Application Status": "Enrolled",
           "Visit Date (if applicable)": "03/15/2026", "FAFSA Received Date": "01/05/2026",
           "State": "OH"}
    row.update(overrides)
    return canonicalize(pd.DataFrame([row]), cfg)


def test_snapshot_hides_future_events(cfg):
    df = one_person(cfg)
    # Dec 1, 2025: applied, not yet admitted, no visit, no FAFSA
    days = days_before_term(pd.Timestamp("2025-12-01"), 2026, cfg)
    f = build_features(df, cfg, cutoff_days=days).iloc[0]
    assert f["pop_app_to_enroll"] == 1 and f["admitted_now"] == 0
    assert f["visited"] == 0 and f["fafsa_filed"] == 0
    assert pd.isna(f["days_admit_before_term"])
    # outcomes are still the final truth (they're the targets)
    assert f["admitted"] == 1 and f["enrolled"] == 1


def test_snapshot_after_events(cfg):
    df = one_person(cfg)
    days = days_before_term(pd.Timestamp("2026-03-20"), 2026, cfg)
    f = build_features(df, cfg, cutoff_days=days).iloc[0]
    assert f["pop_app_to_enroll"] == 1 and f["admitted_now"] == 1 and f["pop_deposited"] == 0
    assert f["visited"] == 1 and f["fafsa_filed"] == 1


def test_athlete_tag_counts_from_its_date(cfg):
    df = one_person(cfg, **{"Tagged Athlete?": "Y", "Date Tagged Athlete": "02/01/2026",
                            "Sport": "Men's Soccer - Varsity"})
    before = build_features(df, cfg, cutoff_days=days_before_term(pd.Timestamp("2025-12-01"), 2026, cfg)).iloc[0]
    after = build_features(df, cfg, cutoff_days=days_before_term(pd.Timestamp("2026-03-01"), 2026, cfg)).iloc[0]
    assert before["athlete"] == 0 and pd.isna(before["sport"])
    assert after["athlete"] == 1 and after["sport"] == "Men's Soccer"


def test_enrolled_implies_admitted_and_applied(cfg):
    df = one_person(cfg, **{"Admit Date": "", "Application Submitted Date": ""})
    f = build_features(df, cfg).iloc[0]
    assert f["applied"] == 1 and f["admitted"] == 1


def test_column_map_is_case_insensitive_and_tolerates_missing(cfg):
    raw = pd.DataFrame([{"study id": "A", "ENTRY TERM": "Fall 2025", "student type": "First-Year"}])
    df = canonicalize(raw, cfg)
    assert df.loc[0, "entry_year"] == 2025
    assert "hs_gpa" in df.attrs["missing_columns"]


def test_population_filter_drops_transfers(cfg):
    raw = pd.DataFrame([{"Study ID": "A", "Entry Term": "Fall 2025", "Admit Type": "Transfer"},
                        {"Study ID": "B", "Entry Term": "Fall 2025", "Admit Type": "ftf"}])
    assert canonicalize(raw, cfg)["id"].tolist() == ["B"]


def test_demographics_can_never_be_features(cfg, history):
    f = build_features(history, cfg)
    with pytest.raises(ValueError):
        stage_feature_lists(f, {"categorical": ["ethnicity"]}, cfg)


def test_tiers_are_ordered():
    p = np.array([0.9, 0.7, 0.5, 0.3, 0.1])
    assert list(tier(p, [0.8, 0.6, 0.4, 0.2], list("ABCDE"))) == list("ABCDE")


def test_activity_counts_respect_snapshot_and_window(cfg):
    f = pd.DataFrame({"id": ["A"]})
    acts = pd.DataFrame({"id": ["A"] * 4, "feature": ["n_email_clicks"] * 3 + ["n_events"],
                         "date": pd.to_datetime(["2025-06-01", "2025-11-20", "2025-12-15", "2025-11-25"])})
    out = add_engagement(f, acts, cfg, pd.Series([pd.Timestamp("2025-12-01")])).iloc[0]
    assert out["n_email_clicks"] == 2          # Dec 15 hasn't happened yet
    assert out["n_email_clicks_90d"] == 1      # June is outside the 90-day window
    assert out["n_events"] == 1 and out["days_since_last_activity"] == 6 and out["active_last_30"] == 1


def test_scorecard_points_are_sane(cfg, sample):
    people, acts = sample
    card_cfg = cfg["scorecard"]
    for stage in cfg["stages"]:
        card = build_scorecard(people, cfg, stage, acts)
        assert card is not None
        t = pd.DataFrame(card["table"])
        assert (t["points"] >= 0).all()
        assert t.groupby("feature")["points"].max().sum() <= card_cfg["max_points"] + len(card["features"])
        for feat in set(card_cfg["never_negative"]) & set(card["features"]):
            pts = t[(t["feature"] == feat) & ~t["band"].isin(["Missing", "No activity yet"])]["points"].tolist()
            if card["features"][feat] == "binary":
                assert pts[0] >= pts[1], feat     # Yes >= No
            else:
                assert pts == sorted(pts), feat   # more activity never loses points
        assert not set(card["features"]) & set(card_cfg["drop"])

        f = build_features(add_feeder(people), cfg, cutoff_days=200, activities=acts)
        pop = f[f[f"pop_{stage}"] == 1].reset_index(drop=True)
        check = apply_scorecard(pop, card, cfg)
        pts_cols = [c for c in check.columns if c.endswith(" pts")]
        assert (check["total_points"] == check[pts_cols].sum(axis=1)).all()
        assert set(check["tier"]) <= set("ABCDE")


def test_enrolled_comes_from_status_or_deposit(cfg):
    base = {"Study ID": ["a", "b"], "Entry Term": ["Fall 2025"] * 2, "Admit Type": ["FTF"] * 2,
            "Deposit Date": ["05/01/2025", "05/01/2025"]}
    by_status = canonicalize(pd.DataFrame({**base, "Application Status": ["Enrolled", "Withdrawn"]}), cfg)
    assert by_status["enrolled"].tolist() == [1, 0] and by_status.attrs["enrolled_source"] == "application status"
    by_deposit = canonicalize(pd.DataFrame({**base, "Application Status": ["Admitted", "Admitted"]}), cfg)
    assert by_deposit["enrolled"].tolist() == [1, 1] and by_deposit.attrs["enrolled_source"].startswith("deposit")


def test_feeder_never_uses_own_year(cfg):
    b = pd.DataFrame({"hs_ceeb": ["A"] * 4, "entry_year": [2024, 2025, 2026, 2027], "enrolled": [1, 1, 0, 0]})
    f = add_feeder(b, [2024, 2025, 2026])
    # 2026's index ignores 2026's own outcome; changing it leaves the value alone
    b2 = b.assign(enrolled=[1, 1, 1, 0])
    assert f["feeder_index"].iloc[2] == add_feeder(b2, [2024, 2025, 2026])["feeder_index"].iloc[2]


def test_end_to_end(cfg, history):
    as_of = pd.Timestamp("2027-01-15")
    days = days_before_term(as_of, 2027, cfg)
    bundle = train_all(history, cfg, days)
    fitted = [s for s in bundle["stages"].values() if s["chosen"] != "historical rate"]
    assert len(fitted) >= 2
    for name, s in bundle["stages"].items():
        # the synthetic generator melts deposits at random, so there's nothing for that model to find
        if s["chosen"] != "historical rate" and name != "deposit_to_enroll":
            assert s["holdout"]["auc"] > 0.6, s["label"]
    bt = bundle["backtest"]
    assert abs(bt["projected"] - bt["actual"]) / bt["actual"] < 0.2

    rng = np.random.default_rng(2)
    live = _clean(cohort(2027, 2500, rng, today=as_of)[0])
    scored, summary = score(canonicalize(live, cfg), bundle, cfg, as_of)
    assert scored["p_next_step"].between(0, 1).all()
    assert (scored["p_enroll"] <= scored["p_next_step"] + 1e-9).all()
    assert scored["id"].is_unique
    assert set(scored["tier"]) <= set("ABCDE")
    assert summary["projected_enroll"].sum() > 0


def test_prepare_exports_deidentifies(tmp_path):
    from prepare_exports import PII, main
    for col in ["First Name", "Email", "Mobile Phone", "Home Address", "City", "Date of Birth", "Parent 1 Email"]:
        assert PII.search(col), col
    for col in ["Race/Ethnicity", "Intended Major", "First Source", "Legacy", "Entry Term"]:
        assert not PII.search(col), col

    pd.DataFrame({"Slate ID": ["a", "b", "c"], "Email": ["x@y"] * 3, "Entry Term": ["Fall 2025", "Fall 2025", "Fall 2026"],
                  "Origin Source Date": ["01/01/2025"] * 3, "Application Status": ["Enrolled", "Denied", ""],
                  "Zip": ["43050", "90210", ""]}).to_csv(tmp_path / "people.csv", index=False)
    pd.DataFrame({"Slate ID": ["a", "zzz"], "Activity Type": ["Email Click"] * 2,
                  "Activity Date": ["02/01/2025"] * 2}).to_csv(tmp_path / "act.csv", index=False)
    (tmp_path / "gaz.txt").write_text("GEOID\tINTPTLAT\tINTPTLONG   \n43050\t40.39\t-82.48\n90210\t34.10\t-118.41\n")
    out, key = tmp_path / "out", tmp_path / "secure" / "key.csv"
    main(["--people", str(tmp_path / "people.csv"), "--activity", str(tmp_path / "act.csv"), "--current-term", "Fall 2026",
          "--zip-centroids", str(tmp_path / "gaz.txt"), "--key-out", str(key), "--out", str(out)])

    hist, cur = pd.read_csv(out / "people_history.csv"), pd.read_csv(out / "people_current.csv")
    acts = pd.read_csv(out / "activity.csv")
    assert len(hist) == 2 and len(cur) == 1
    assert not {"Slate ID", "Email", "Zip"} & set(hist.columns)
    assert hist["Distance (mi)"].iloc[0] < 5 and hist["Distance (mi)"].iloc[1] > 1500
    assert len(acts) == 1 and acts["Study ID"].iloc[0] == hist["Study ID"].iloc[0]   # unknown id dropped
    k = pd.read_csv(key)
    assert dict(zip(k["Slate ID"], k["Study ID"]))["a"] == hist["Study ID"].iloc[0]

    with pytest.raises(SystemExit):   # key may not live inside the project
        main(["--people", str(tmp_path / "people.csv"), "--current-term", "Fall 2026",
              "--key-out", str(ROOT / "key.csv"), "--out", str(out)])


def test_activity_dates_in_mixed_formats_are_all_kept(cfg, tmp_path):
    # CSV exports write "2026-01-05"; Excel ones write "2026-01-05 00:00:00". Both must parse.
    p = tmp_path / "acts.csv"
    pd.DataFrame({"Study ID": ["a", "b", "c"], "Activity Type": ["Email Click", "Email Open", "Email Open"],
                  "Activity Date": ["2026-01-05 00:00:00", "2026-01-06", "2026-02-07"]}).to_csv(p, index=False)
    acts = load_activities(cfg, [str(p)])
    assert len(acts) == 3 and acts["date"].notna().all()


def test_volume_guard_pulls_an_unprecedented_inquiry_pool_to_its_historical_rate():
    import pandas as pd
    from scoring.score import volume_guard
    ids = [f"s{i}" for i in range(1200)]
    src = ["Big list"] * 1000 + ["Fair"] * 200
    f = pd.DataFrame({"id": ids, "first_source": src, "pop_inquiry_to_app": 1})
    scored = pd.DataFrame({"id": ids, "current_stage": "Inquiry", "p_enroll": 0.01, "p_next_step": 0.02})
    stats = {2025: {"inquiry_by_source": {"Big list": [300, 0], "Fair": [200, 4]}},
             2026: {"inquiry_by_source": {"Big list": [200, 1], "Fair": [250, 5]}}}
    changes = volume_guard(scored, f, {"year_stats": stats}, {"model": {"inquiry_volume_guard": 2.0}})
    assert [c["origin_source"] for c in changes] == ["Big list"]
    assert abs(scored.loc[:999, "p_enroll"].sum() - 1000 * 1 / 500) < 1e-6   # 1 enrollee per 500 names
    assert scored.loc[1000:, "p_enroll"].eq(0.01).all()                       # normal pools untouched
    assert scored["p_next_step"].eq(0.02).all()                               # scores untouched


def test_slate_upload_two_files_and_checks(tmp_path):
    import pytest
    from scoring.slate_upload import UploadCheckFailed, slate_upload
    out = tmp_path / "out"; out.mkdir()
    pd.DataFrame({
        "id": ["S1", "S2", "S3", "S4"],
        "current_stage": ["Inquiry", "Inquiry", "Applicant", "Deposited"],
        "p_next_step": [0.001, 0.02, 0.6, 0.9],
        "stage_score": [0, 2, 60, 90], "tier": ["E", "A", "B", "A"],
        "helping": ["a; b; c; d", "", "x", "y"], "hurting": ["", "z", "", ""],
    }).to_csv(out / "scored_current_cycle.csv", index=False)
    key = tmp_path / "key.csv"
    pd.DataFrame({"Slate ID": ["g1", "g2", "g3", "g4"], "Study ID": ["S1", "S2", "S3", "S4"]}).to_csv(key, index=False)
    res = slate_upload({}, out, str(key), pd.Timestamp("2026-12-17"))
    app = pd.read_csv(res["paths"]["application_predictor"][0])
    enr = pd.read_csv(res["paths"]["enrollment_predictor"][0])
    melt = pd.read_csv(res["paths"]["melt_predictor"][0])
    assert list(app["Slate ID"]) == ["g1", "g2"] and list(enr["Slate ID"]) == ["g3"]
    assert list(melt["Slate ID"]) == ["g4"] and melt.loc[0, "Probability"] == 90
    assert "Study ID" not in app.columns and "id" not in app.columns
    assert app.loc[0, "Helping"] == "a; b; c"          # top 3 reasons only
    assert app["Score"].tolist() == [50, 100]          # percentile within stage
    # A key missing a student stops the run and writes nothing new.
    pd.DataFrame({"Slate ID": ["g1"], "Study ID": ["S1"]}).to_csv(key, index=False)
    with pytest.raises(UploadCheckFailed):
        slate_upload({}, out, str(key), pd.Timestamp("2026-12-24"))
    assert not list((out / "slate_upload").glob("*2026-12-24*"))
