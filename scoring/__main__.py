"""CLI.

  python -m scoring train --as-of 2026-12-03                 # fit models for this point in the cycle
  python -m scoring score --as-of 2026-12-03 --input FILE    # score the live cycle, project the class
  python -m scoring run   --as-of 2026-12-03 --input FILE    # both
  python -m scoring slate-upload --key KEY.csv               # three dated CSVs for Slate's SFTP import

--as-of defaults to today. Models are fit on where past cohorts stood the same number of days
before term start, so retrain whenever you score at a meaningfully different point (monthly is fine).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd

from .data import add_feeder, canonicalize, feeder_lookup, load_activities, load_config, read_files, term_start
from .modeling import train_all
from .report import render
from .scorecard import apply_scorecard, build_scorecard, table_frame
from .score import PACE, days_before_term, score
from .slate_upload import UploadCheckFailed, slate_upload


def _out_dir(cfg) -> Path:
    d = Path(cfg["_root"]) / cfg.get("output", {}).get("dir", "outputs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _entry_year_for(as_of: pd.Timestamp, cfg: dict) -> int:
    """The fall cohort being recruited on a given date."""
    this_fall = term_start(pd.Series([as_of.year]), cfg).iloc[0]
    return as_of.year if as_of < this_fall else as_of.year + 1


def train(cfg_path: str, as_of: pd.Timestamp) -> dict:
    cfg = load_config(cfg_path)
    base = canonicalize(read_files(cfg["data"]["files"], cfg["_root"]), cfg)
    if base.attrs.get("missing_columns"):
        print(f"Not in export (related features skipped): {', '.join(base.attrs['missing_columns'])}")
    print(f"Enrollment outcome taken from: {base.attrs.get('enrolled_source')}")
    by_year = base.groupby("entry_year")["enrolled"].agg(["size", "sum"])
    for y, (n, e) in by_year.iterrows():
        print(f"  Fall {y}: {n:,} students, {e:,} enrolled" + ("  <- none enrolled: check the export" if e == 0 else ""))
    entry = _entry_year_for(as_of, cfg)
    cutoff = days_before_term(as_of, entry, cfg)
    print(f"Loaded {len(base):,} records, cohorts {sorted(int(y) for y in base['entry_year'].unique())}. "
          f"Snapshot: {cutoff} days before term (as of {as_of:%b %-d} for Fall {entry}).")

    acts = load_activities(cfg)
    bundle = train_all(base, cfg, cutoff, acts)
    bundle["feeder_lookup"] = feeder_lookup(base)
    bundle["enrolled_source"] = base.attrs.get("enrolled_source")
    bundle["scorecards"] = {st: build_scorecard(base, cfg, st, acts) for st in cfg["stages"]}
    for s in bundle["stages"].values():
        h = s["holdout"]
        print(f"  {s['label']:<28} n={h['n']:>5}  AUC={h['auc']:.3f}  predicted {h['predicted_total']:.0f} "
              f"vs actual {h['actual_total']}  [{s['chosen']}]")
    if "backtest" in bundle:
        b = bundle["backtest"]
        print(f"  Backtest: projected Fall {b['year']} class {b['projected']:.0f} vs actual {b['actual']}")
    for c in bundle["scorecards"].values():
        if c and c["validation"]:
            v = c["validation"]
            print(f"  Slate scorecard {c['label']:<28} AUC={v['auc']:.3f} vs unrestricted model "
                  f"{v['full_model_auc']:.3f} (Fall {v['year']}, all snapshots)")

    bundle["as_of"] = as_of.strftime("%Y-%m-%d")
    bundle["sample_data"] = any("sample" in p for p in cfg["data"]["files"])
    out = _out_dir(cfg)
    joblib.dump(bundle, out / "model_bundle.joblib")
    (out / "model_report.html").write_text(render(bundle, cfg))
    metrics = {k: {"label": v["label"], "chosen": v["chosen"], "validation": v["validation"],
                   **{m: v["holdout"][m] for m in ["n", "auc", "log_loss", "brier", "predicted_total", "actual_total"]}}
               for k, v in bundle["stages"].items()}
    metrics["backtest"] = bundle.get("backtest")
    (out / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    table_frame(bundle["scorecards"]).to_csv(out / "slate_scorecard.csv", index=False)
    if bundle["feeder_lookup"]:  # Slate needs this to look up each student's high school
        (pd.Series(bundle["feeder_lookup"], name="feeder_index").rename_axis("HS CEEB Code")
         .sort_values(ascending=False).to_csv(out / "slate_feeder_schools.csv"))
    if "first_source_raw" in base:  # Slate needs this to put each source in its group
        (base.groupby(["first_source_raw", "first_source"]).size().rename("records").reset_index()
         .rename(columns={"first_source_raw": "Trad Origin Source", "first_source": "Source Group"})
         .sort_values(["Source Group", "records"], ascending=[True, False])
         .to_csv(out / "slate_source_groups.csv", index=False))
    print(f"Wrote {out / 'model_report.html'} and {out / 'slate_scorecard.csv'}")
    return bundle


def run_score(cfg_path: str, input_path: str, as_of: pd.Timestamp, activity_path: str | None = None):
    cfg = load_config(cfg_path)
    out = _out_dir(cfg)
    bundle = joblib.load(out / "model_bundle.joblib")
    base = canonicalize(read_files([str(Path(input_path).resolve())]), cfg)
    acts = load_activities(cfg, [str(Path(activity_path).resolve())] if activity_path else None)
    base = add_feeder(base, lookup=bundle.get("feeder_lookup", {}))
    scored, summary = score(base, bundle, cfg, as_of, acts)
    scored.to_csv(out / "scored_current_cycle.csv", index=False)
    # Scorecard points per person, to check a Slate build matches Python
    from .data import build_features
    f = build_features(base, cfg, cutoff_days=days_before_term(as_of, int(base["entry_year"].iloc[0]), cfg),
                       activities=acts)
    for st, card in bundle.get("scorecards", {}).items():
        if card is not None:
            pop = f[f[f"pop_{st}"] == 1].reset_index(drop=True)
            apply_scorecard(pop, card, cfg).to_csv(out / f"slate_scorecard_check_{st}.csv", index=False)
    summary.to_csv(out / "class_projection.csv", index=False)
    print(summary.to_string(index=False))
    for g in summary.attrs.get("volume_guard", []):
        print(f"Volume guard: {g['origin_source']} has {g['inquiries']:,} inquiries (past max "
              f"{g['largest_past_pool']:,}); projecting {g['historical_rate_enrollees']} from them, "
              f"not the model's {g['model_enrollees']}")
    sc = summary.attrs.get("scenarios")
    model_total = summary["projected_enroll"].sum()
    if cfg.get("model", {}).get("headline", "pace") == "pace" and sc is not None and not sc.empty:
        pace = float(sc.loc[sc["scenario"] == PACE, "projected_class"].iloc[0])
        print(f"\nProjected incoming class: {pace:.0f} (pace). Model: {model_total:.0f}.")
    else:
        print(f"\nProjected incoming class: {model_total:.0f}")
    if sc is not None and not sc.empty:
        sc.to_csv(out / "projection_scenarios.csv", index=False)
        print("\nScenarios:\n" + sc.to_string(index=False))
    print(f"Wrote {out / 'scored_current_cycle.csv'} and {out / 'class_projection.csv'}")
    return scored, summary


def main():
    ap = argparse.ArgumentParser(prog="python -m scoring")
    ap.add_argument("command", choices=["train", "score", "run", "slate-upload"])
    ap.add_argument("--config", default="config/config.yaml")
    ap.add_argument("--input", help="current-cycle export to score")
    ap.add_argument("--activity", help="current-cycle activity export (default: data.activity.files)")
    ap.add_argument("--as-of", default=None, help="YYYY-MM-DD, default today")
    ap.add_argument("--key", help="slate-upload: Slate ID / Study ID key (keep outside the repo)")
    ap.add_argument("--out-dir", help="slate-upload: where to write (default <output.dir>/slate_upload)")
    ap.add_argument("--max-swing", type=float, default=0.10,
                    help="slate-upload: stop if a file's row count moves more than this vs last time")
    ap.add_argument("--force", action="store_true", help="slate-upload: write even if checks fail")
    a = ap.parse_args()
    as_of = pd.Timestamp(a.as_of) if a.as_of else pd.Timestamp.today().normalize()
    if a.command in ("score", "run") and not a.input:
        ap.error(f"{a.command} needs --input")
    if a.command in ("train", "run"):
        train(a.config, as_of)
    if a.command in ("score", "run"):
        run_score(a.config, a.input, as_of, a.activity)
    if a.command == "slate-upload":
        if not a.key:
            ap.error("slate-upload needs --key")
        cfg = load_config(a.config)
        try:
            res = slate_upload(cfg, _out_dir(cfg), a.key, as_of, a.out_dir, a.max_swing, a.force)
        except UploadCheckFailed as e:
            raise SystemExit(str(e))
        for w in res["warnings"]:
            print(f"WARNING (forced): {w}")
        for name, (p, n) in res["paths"].items():
            print(f"Wrote {p} ({n} rows)")


if __name__ == "__main__":
    main()
