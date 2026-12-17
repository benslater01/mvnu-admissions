"""Backtest the class projection: model vs pace, at several points in the cycle.

    python scripts/backtest_projection.py [--snapshots 300 246 180 120 75]

For each finished class after the first, trains on earlier classes only, projects the class from
each snapshot, and compares with the actual class. Pace uses the prior class at the same snapshot:
its inquiry-stage enrollee count, and its applicant and deposit same-date rates; late adds are the
per-class average of earlier classes. Prints aggregates only.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scoring.data import canonicalize, load_activities, load_config, read_files, term_start  # noqa: E402
from scoring.modeling import train_all  # noqa: E402
from scoring.score import score  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config" / "config.yaml"))
    ap.add_argument("--snapshots", nargs="+", type=int, default=[300, 246, 180, 120, 75])
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    cfg = load_config(a.config)
    base = canonicalize(read_files(cfg["data"]["files"], cfg["_root"]), cfg)
    acts = load_activities(cfg)
    years = sorted(int(y) for y in base["entry_year"].unique())
    start = lambda y: term_start(pd.Series([y]), cfg).iloc[0]  # noqa: E731
    rows = []
    for cut in a.snapshots:
        for H in years[1:]:
            b = train_all(base[base["entry_year"] < H], cfg, cut, acts)
            # Final application statuses would drop denied/withdrawn students from a past class.
            cur = base[base["entry_year"] == H].assign(app_status=pd.NA).reset_index(drop=True)
            _, summ = score(cur, b, cfg, start(H) - pd.Timedelta(days=cut), acts)
            sc = summ.attrs["scenarios"].set_index("scenario")["projected_class"]
            actual = int(base.loc[base["entry_year"] == H, "enrolled"].sum())
            rows.append({"class": H, "days_before_term": cut, "actual": actual,
                         **{k: round(v, 1) for k, v in sc.items()}})
            print(f"  Fall {H}, {cut} days out: actual {actual}, " +
                  ", ".join(f"{k} {v:.0f}" for k, v in sc.items()), flush=True)
    d = pd.DataFrame(rows)
    names = [c for c in d.columns if c not in ("class", "days_before_term", "actual")]
    err = d[names].div(d["actual"], axis=0).sub(1).mul(100)
    print("\nAverage miss (% of actual class):")
    for n in names:
        print(f"  {n:<45} {err[n].abs().mean():5.1f}%  (worst {err[n].abs().max():.1f}%)")
    out = ROOT / cfg.get("output", {}).get("dir", "outputs") / "projection_backtest.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    d.to_csv(out, index=False)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
