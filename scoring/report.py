"""Self-contained HTML model report (inline SVG charts, no external assets)."""
from __future__ import annotations

import html
import math
from datetime import date

CSS = """
.viz-root{color-scheme:light;--surface:#fff;--surface-2:#f6f6f4;--text:#191919;--text-2:#666;--grid:#e4e4e4;
--s1:#257de0;--neg:#ec4647;--ref:#9c9c9c;font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;
background:var(--surface);color:var(--text);margin:0}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme=light])) .viz-root{color-scheme:dark;
--surface:#191919;--surface-2:#222;--text:#efefef;--text-2:#9c9c9c;--grid:#333;--s1:#338ced;--neg:#eb6263;--ref:#777}}
:root[data-theme=dark] .viz-root{color-scheme:dark;--surface:#191919;--surface-2:#222;--text:#efefef;--text-2:#9c9c9c;
--grid:#333;--s1:#338ced;--neg:#eb6263;--ref:#777}
main{max-width:1040px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:21px;margin:48px 0 4px;padding-top:24px;border-top:1px solid var(--grid)}
h3{font-size:15px;margin:24px 0 8px;color:var(--text-2);font-weight:600}
.sub{color:var(--text-2);margin:0 0 16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:16px 0}
.tile{background:var(--surface-2);border-radius:8px;padding:12px 14px}
.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.tile span{color:var(--text-2);font-size:13px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:24px}@media(max-width:760px){.grid2{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums;margin:8px 0}
th,td{text-align:right;padding:5px 8px;border-bottom:1px solid var(--grid)}th{color:var(--text-2);font-weight:600}
th:first-child,td:first-child{text-align:left}
details{margin:8px 0}summary{cursor:pointer;color:var(--text-2);font-size:13px}
svg text{fill:var(--text-2);font-size:11px}svg .lbl{fill:var(--text);font-size:12px}
svg .hit:hover+.mark,svg .mark:hover{opacity:.75}
.note{background:var(--surface-2);border-radius:8px;padding:12px 16px;margin:12px 0}
.note li{margin:4px 0}code{font-size:13px}
table.card tr.first td{border-top:1px solid var(--text-2)}table.card td{border-bottom-color:transparent}
"""


def esc(x) -> str:
    return html.escape(str(x))


def pct(x, d=1):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x * 100:.{d}f}%"


def nice_ticks(vmax, target=4):
    """Round tick values (e.g. 0, 10, 20, 30, 40%) covering vmax."""
    raw = vmax / target
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 0.01
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    n = math.ceil(vmax / step - 1e-9)
    return [i * step for i in range(n + 1)]


def lift_chart(deciles, base_rate, w=480, h=250):
    pad_l, pad_b, pad_t = 40, 34, 12
    iw, ih = w - pad_l - 8, h - pad_b - pad_t
    ticks = nice_ticks(max(max(r["actual"] for r in deciles), base_rate) * 1.08 or 0.01)
    top = ticks[-1]
    bw = iw / len(deciles)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Actual conversion rate by score decile">']
    for v in ticks:
        y = pad_t + ih - ih * v / top
        parts.append(f'<line x1="{pad_l}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--grid)"/>'
                     f'<text x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end">{v * 100:g}%</text>')
    for i, r in enumerate(deciles):
        x = pad_l + i * bw + 3
        bh = ih * r["actual"] / top
        y = pad_t + ih - bh
        rad = min(4, bh / 2)
        tip = (f"Decile {r['decile']}: {r['n']} people, actual {pct(r['actual'])}, "
               f"predicted {pct(r['predicted'])}, lift {r['lift']:.2f}x")
        parts.append(f'<g><title>{esc(tip)}</title><rect class="mark" x="{x:.1f}" y="{y:.1f}" width="{bw - 6:.1f}" '
                     f'height="{bh + rad:.1f}" rx="{rad:.1f}" fill="var(--s1)"/>'
                     f'<rect x="{x - 3:.1f}" y="{pad_t}" width="{bw:.1f}" height="{ih}" fill="transparent"/></g>'
                     f'<text x="{x + (bw - 6) / 2:.1f}" y="{h - pad_b + 16}" text-anchor="middle">{r["decile"]}</text>')
    # mask the rounded bottom so data-ends are rounded only at the top
    parts.append(f'<rect x="{pad_l}" y="{pad_t + ih:.1f}" width="{iw}" height="6" fill="var(--surface)"/>')
    by = pad_t + ih - ih * base_rate / top
    parts.append(f'<line x1="{pad_l}" x2="{w - 8}" y1="{by:.1f}" y2="{by:.1f}" stroke="var(--ref)" stroke-width="1.5" '
                 f'stroke-dasharray="4 4"/><text class="lbl" x="{w - 10}" y="{by - 5:.1f}" text-anchor="end">'
                 f'average {pct(base_rate)}</text>')
    parts.append(f'<line x1="{pad_l}" x2="{w - 8}" y1="{pad_t + ih}" y2="{pad_t + ih}" stroke="var(--ref)"/>'
                 f'<text x="{pad_l + iw / 2}" y="{h - 4}" text-anchor="middle">Score decile (1 = highest scores)</text></svg>')
    return "".join(parts)


def calibration_chart(deciles, w=480, h=250):
    pad_l, pad_b, pad_t = 40, 34, 12
    iw, ih = w - pad_l - 12, h - pad_b - pad_t
    ticks = nice_ticks(min(1.0, max(max(r["actual"] for r in deciles), max(r["predicted"] for r in deciles)) * 1.05))
    top = ticks[-1]
    sx = lambda v: pad_l + iw * v / top
    sy = lambda v: pad_t + ih - ih * v / top
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Predicted versus actual rate by decile">']
    for v in ticks:
        parts.append(f'<line x1="{pad_l}" x2="{w - 12}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="var(--grid)"/>'
                     f'<text x="{pad_l - 6}" y="{sy(v) + 4:.1f}" text-anchor="end">{v * 100:g}%</text>'
                     f'<text x="{sx(v):.1f}" y="{h - pad_b + 16}" text-anchor="middle">{v * 100:g}%</text>')
    parts.append(f'<line x1="{sx(0)}" y1="{sy(0)}" x2="{sx(top):.1f}" y2="{sy(top):.1f}" stroke="var(--ref)" '
                 f'stroke-dasharray="4 4" stroke-width="1.5"/>'
                 f'<text class="lbl" x="{sx(top * .62) + 8:.1f}" y="{sy(top * .62) + 30:.1f}">perfect calibration</text>')
    pts = sorted(deciles, key=lambda r: r["predicted"])
    parts.append('<polyline fill="none" stroke="var(--s1)" stroke-width="2" points="' +
                 " ".join(f"{sx(r['predicted']):.1f},{sy(r['actual']):.1f}" for r in pts) + '"/>')
    for r in pts:
        tip = f"Decile {r['decile']}: predicted {pct(r['predicted'])}, actual {pct(r['actual'])} (n={r['n']})"
        parts.append(f'<g><title>{esc(tip)}</title><circle cx="{sx(r["predicted"]):.1f}" cy="{sy(r["actual"]):.1f}" '
                     f'r="12" fill="transparent"/><circle class="mark" cx="{sx(r["predicted"]):.1f}" '
                     f'cy="{sy(r["actual"]):.1f}" r="4.5" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/></g>')
    parts.append(f'<text x="{pad_l + iw / 2}" y="{h - 4}" text-anchor="middle">Predicted rate</text></svg>')
    return "".join(parts)


def drivers_chart(rows, w=960):
    row_h, pad_t, label_w = 24, 8, 280
    h = pad_t * 2 + row_h * len(rows) + 22
    iw = w - label_w - 70
    m = max(abs(r["coef"]) for r in rows) or 1
    zero = label_w + iw / 2
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Strongest model drivers">',
             f'<line x1="{zero}" x2="{zero}" y1="{pad_t}" y2="{h - 22}" stroke="var(--ref)"/>']
    for i, r in enumerate(rows):
        y = pad_t + i * row_h
        bw = (iw / 2 - 48) * abs(r["coef"]) / m
        x = zero if r["coef"] >= 0 else zero - bw
        color = "var(--s1)" if r["coef"] >= 0 else "var(--neg)"
        tip = f"{r['text']}: odds x{r['odds_ratio']:.2f}"
        parts.append(f'<g><title>{esc(tip)}</title><rect x="0" y="{y}" width="{w}" height="{row_h}" fill="transparent"/>'
                     f'<rect class="mark" x="{x:.1f}" y="{y + 5}" width="{max(bw, 1):.1f}" height="{row_h - 10}" rx="3" fill="{color}"/></g>'
                     f'<text class="lbl" x="{label_w - 12}" y="{y + row_h / 2 + 4}" text-anchor="end">{esc(r["text"])}</text>'
                     f'<text x="{(x + bw + 6) if r["coef"] >= 0 else (x - 6):.1f}" y="{y + row_h / 2 + 4}" '
                     f'text-anchor="{"start" if r["coef"] >= 0 else "end"}">x{r["odds_ratio"]:.2f}</text>')
    parts.append(f'<text x="{zero - 8}" y="{h - 6}" text-anchor="end">◀ lowers odds</text>'
                 f'<text x="{zero + 8}" y="{h - 6}">raises odds ▶</text></svg>')
    return "".join(parts)


def _metric_table(stage):
    rows = "".join(
        f"<tr><td>{ {'logistic': 'Logistic regression', 'gbm': 'Gradient boosting'}.get(k, k)}"
        f"{' ✓ chosen' if k == stage['chosen'] else ''}</td><td>{v['auc']:.3f}</td><td>{v['log_loss']:.4f}</td>"
        f"<td>{v['brier']:.4f}</td><td>{v['predicted_total']:.0f}</td><td>{v['actual_total']}</td></tr>"
        for k, v in stage["comparison"].items())
    return ("<table><tr><th>Model (holdout cohort)</th><th>AUC</th><th>Log loss</th><th>Brier</th>"
            f"<th>Predicted total</th><th>Actual total</th></tr>{rows}</table>")


def _decile_table(deciles):
    rows = "".join(f"<tr><td>{r['decile']}</td><td>{r['n']}</td><td>{pct(r['predicted'])}</td>"
                   f"<td>{pct(r['actual'])}</td><td>{r['lift']:.2f}x</td></tr>" for r in deciles)
    return ("<details><summary>Table view</summary><table><tr><th>Decile</th><th>People</th><th>Predicted</th>"
            f"<th>Actual</th><th>Lift</th></tr>{rows}</table></details>")


def _count(v):
    return "–" if v is None else f"{v:,}"


def _auc(v):
    return "–" if math.isnan(v) else f"{v:.3f}"


def _fairness_table(rows):
    if not rows:
        return "<p class='sub'>No demographic fields available for a fairness check.</p>"
    names = {"gender": "Sex", "ethnicity": "Race/ethnicity", "first_gen": "First generation"}
    val = lambda g, v: {"0": "No", "1": "Yes"}.get(v, v) if g == "first_gen" else v
    body = "".join(f"<tr><td>{esc(names.get(r['group'], r['group']))}: {esc(val(r['group'], r['value']))}</td><td>{r['n']:,}</td><td>{pct(r['actual'])}</td>"
                   f"<td>{pct(r['predicted'])}</td><td>{_auc(r['auc'])}</td></tr>"
                   for r in rows)
    return ("<table><tr><th>Group (holdout)</th><th>People</th><th>Actual rate</th><th>Predicted rate</th>"
            f"<th>AUC</th></tr>{body}</table>")


def stage_section(s):
    h = s["holdout"]
    top2 = sum(r["actual"] * r["n"] for r in h["deciles"][:2]) / max(1, sum(r["n"] for r in h["deciles"][:2]))
    err = (h["predicted_total"] - h["actual_total"]) / max(1, h["actual_total"])
    feats = ", ".join(sum(s["features"].values(), []))
    small = (f"<div class='note'><b>Small holdout ({h['n']} people).</b> Treat this stage's metrics as directional; "
             "they'll firm up as more cohorts are added or when scored later in the cycle.</div>") if h["n"] < 300 else ""
    dropped = f" Dropped (missing in data): {', '.join(s['dropped_features'])}." if s["dropped_features"] else ""
    return f"""
<h2>{esc(s['label'])}</h2>
<p class="sub">{esc(s['validation'])}. Population: people at this stage on the snapshot day.</p>
{small}
<div class="tiles">
 <div class="tile"><b>{h['auc']:.2f}</b><span>AUC on unseen cohort (0.5 = coin flip)</span></div>
 <div class="tile"><b>{pct(top2, 0)}</b><span>conversion in top 20% of scores vs {pct(h['base_rate'], 0)} overall</span></div>
 <div class="tile"><b>{h['predicted_total']:.0f} vs {h['actual_total']}</b><span>predicted vs actual count ({err:+.1%})</span></div>
 <div class="tile"><b>{h['n']:,}</b><span>people in holdout cohort</span></div>
</div>
{_metric_table(s)}
<div class="grid2">
 <div><h3>Actual rate by score decile</h3>{lift_chart(h['deciles'], h['base_rate'])}</div>
 <div><h3>Calibration: predicted vs actual</h3>{calibration_chart(h['deciles'])}</div>
</div>
{_decile_table(h['deciles'])}
<h3>Strongest drivers (logistic model, all cohorts)</h3>
{drivers_chart(s['drivers']) if s['drivers'] else "<p class='sub'>Too few people at this stage on the snapshot day to fit a model; it uses the historical rate.</p>"}
<p class="sub">Odds multipliers. Numeric features are per one standard deviation; category levels are relative to the average student.</p>
<h3>Fairness check (demographics are not model inputs)</h3>
{_fairness_table(s['fairness'])}
<details><summary>Features used</summary><p>{esc(feats)}.{esc(dropped)}</p></details>
"""


def funnel_table(stages):
    years = sorted({r["entry_year"] for s in stages.values() for r in s["by_year"]})
    get = lambda s, y, k: next((r[k] for r in stages[s]["by_year"] if r["entry_year"] == y), None) if s in stages else None
    rows = ""
    for y in years:
        inq, app = get("inquiry_to_app", y, "n"), get("app_to_admit", y, "n")
        adm, enr = get("admit_to_enroll", y, "n"), get("admit_to_enroll", y, "converted")
        r = lambda a, b: pct(a / b) if a is not None and b else "–"
        n = lambda v: "–" if v is None else f"{v:,}"
        rows += (f"<tr><td>Fall {y}</td><td>{n(inq)}</td><td>{n(app)}</td><td>{n(adm)}</td>"
                 f"<td>{n(enr)}</td><td>{r(get('inquiry_to_app', y, 'converted'), inq)}</td>"
                 f"<td>{r(get('app_to_admit', y, 'converted'), app)}</td><td>{r(enr, adm)}</td></tr>")
    return ("<table><tr><th>Cohort</th><th>Open inquiries</th><th>Pending apps</th><th>Undeposited admits</th>"
            "<th>Admits who enrolled</th><th>Inquiries → applied</th><th>Apps → admitted</th><th>Admits → enrolled</th>"
            f"</tr>{rows}</table>")


def backtest_section(bundle):
    b = bundle.get("backtest")
    if not b:
        return ""
    err = (b["projected"] - b["actual"]) / max(1, b["actual"])
    rows = "".join(f"<tr><td>{esc(l['stage'])}</td><td>{_count(l['people'])}</td>"
                   f"<td>{l['projected']:.0f}</td><td>{l['actual']}</td></tr>" for l in b["lines"])
    return f"""
<h2>Class projection backtest</h2>
<p class="sub">Where the Fall {b['year']} class stood {bundle['cutoff_days']} days before term, projected with models
trained only on earlier cohorts, compared with who actually enrolled.</p>
<div class="tiles">
 <div class="tile"><b>{b['projected']:.0f}</b><span>projected Fall {b['year']} class</span></div>
 <div class="tile"><b>{b['actual']}</b><span>actually enrolled</span></div>
 <div class="tile"><b>{err:+.1%}</b><span>projection error</span></div>
</div>
<table><tr><th>Where they were on the snapshot day</th><th>People</th><th>Projected enrolls</th><th>Actual enrolls</th></tr>{rows}
<tr><th>Total</th><th></th><th>{b['projected']:.0f}</th><th>{b['actual']}</th></tr></table>
"""


def band_chart(bands, w=480, h=230):
    """Holdout conversion rate by scorecard points band (single series)."""
    pad_l, pad_b, pad_t = 40, 34, 12
    iw, ih = w - pad_l - 8, h - pad_b - pad_t
    ticks = nice_ticks(max(b["rate"] for b in bands) * 1.08 or 0.01)
    top = ticks[-1]
    bw = iw / len(bands)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Conversion rate by scorecard points">']
    for v in ticks:
        y = pad_t + ih - ih * v / top
        parts.append(f'<line x1="{pad_l}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--grid)"/>'
                     f'<text x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end">{v * 100:g}%</text>')
    for i, b in enumerate(bands):
        x = pad_l + i * bw + 2
        bh = ih * b["rate"] / top
        y = pad_t + ih - bh
        rad = min(4, bh / 2)
        tip = f"{b['band']} points: {b['n']:,} people, {pct(b['rate'])} converted"
        parts.append(f'<g><title>{esc(tip)}</title><rect x="{x - 2:.1f}" y="{pad_t}" width="{bw:.1f}" height="{ih}" '
                     f'fill="transparent"/><rect class="mark" x="{x:.1f}" y="{y:.1f}" width="{max(bw - 4, 1):.1f}" '
                     f'height="{bh + rad:.1f}" rx="{rad:.1f}" fill="var(--s1)"/></g>'
                     f'<text x="{x + (bw - 4) / 2:.1f}" y="{h - pad_b + 16}" text-anchor="middle">{b["band"].split("–")[0]}</text>')
    parts.append(f'<rect x="{pad_l}" y="{pad_t + ih:.1f}" width="{iw}" height="6" fill="var(--surface)"/>'
                 f'<line x1="{pad_l}" x2="{w - 8}" y1="{pad_t + ih}" y2="{pad_t + ih}" stroke="var(--ref)"/>'
                 f'<text x="{pad_l + iw / 2}" y="{h - 4}" text-anchor="middle">Scorecard points (band start)</text></svg>')
    return "".join(parts)


def scorecard_section(card, tiers):
    if not card:
        return ""
    v = card["validation"]
    head = ""
    if v:
        head = f"""<div class="tiles">
 <div class="tile"><b>{v['auc']:.2f}</b><span>scorecard AUC on unseen Fall {v['year']}, all snapshots</span></div>
 <div class="tile"><b>{v['full_model_auc']:.2f}</b><span>unrestricted model on the same data (the cost of whole points)</span></div>
 <div class="tile"><b>{card['n_rows']:,}</b><span>stacked person-snapshots trained on</span></div>
</div>"""
        per = "".join(f"<tr><td>{r['days_before_term']} days before term</td><td>{r['n']:,}</td><td>{r['auc']:.3f}</td></tr>"
                      for r in v["by_snapshot"])
        head += (f"<div class='grid2'><div><h3>Unseen-cohort conversion by points</h3>{band_chart(v['bands'])}</div>"
                 "<div><h3>Holds up across the cycle</h3><table><tr><th>Snapshot</th><th>People</th><th>AUC</th></tr>"
                 f"{per}</table></div></div>")
    rows, last = "", None
    for r in card["table"]:
        name = esc(r["feature_label"]) if r["feature"] != last else ""
        last = r["feature"]
        rows += (f"<tr{' class=first' if name else ''}><td>{name}</td><td style='text-align:left'>{esc(r['band'])}</td>"
                 f"<td>{r['points']}</td><td>{'<1%' if 0 < r['share_of_people'] < 0.005 else pct(r['share_of_people'], 0)}</td></tr>")
    cuts = card["tier_cuts"]
    tier_txt = ", ".join(f"{t}: {c}+" for t, c in zip(tiers, cuts)) + f", {tiers[-1]}: below {cuts[-1]}"
    return f"""
<h2>Slate scorecard: {esc(card['label'])}</h2>
<p class="sub">Points add up to at most {card['max_points']}. Trained on past cycles stacked at
{', '.join(str(d) for d in card['snapshots'])} days before term so one set of points works all year.
Tiers (quintiles of past students): {esc(tier_txt)}.</p>
{head}
<details open><summary>Points table</summary>
<table class="card"><tr><th>Feature</th><th style="text-align:left">Band</th><th>Points</th><th>Share of students</th></tr>{rows}</table>
</details>"""


def render(bundle: dict, cfg: dict) -> str:
    stages = bundle["stages"]
    sample = " (SAMPLE DATA)" if bundle.get("sample_data") else ""
    banner = ("<div class='note'><b>These results come from synthetic sample data.</b> They show how the pipeline "
              "works, not how MVNU's real students behave. Rerun on real exports before using any number here.</div>"
              if bundle.get("sample_data") else "")
    sections = "".join(stage_section(stages[k]) for k in ["inquiry_to_app", "app_to_admit", "admit_to_enroll"] if k in stages)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Enrollment prediction model report{sample}</title><style>{CSS}</style></head>
<body class="viz-root"><main>
<h1>Enrollment prediction model{sample}</h1>
<p class="sub">{esc(cfg['institution']['name'])} · traditional first-year · built {date.today():%B %-d, %Y}</p>
{banner}
<div class="note">All models are snapshot models for <b>{bundle['cutoff_days']} days before term start</b>
(as of {esc(bundle.get('as_of', ''))}). Each past cohort is rebuilt as it stood on that day: who had inquired,
applied, been admitted or deposited, and whether they had visited or filed the FAFSA yet.
Retrain when you score at a different point in the cycle.</div>
<h3>Snapshot funnel by cohort (people at each stage on the snapshot day)</h3>{funnel_table(stages)}
<div class="note"><b>How to read this.</b><ul>
<li>Each stage has its own model, scored on a cohort it never saw during training. That's the honest test of whether it works next year.</li>
<li><b>AUC</b> says how well the model ranks people (0.5 is random, 0.7 is useful, 0.8+ is strong).
<b>Predicted vs actual count</b> says whether the probabilities add up, which is what matters for class projections.</li>
<li>A steep lift chart means counselors can focus on the top deciles and capture most of the conversions.</li>
</ul></div>
{backtest_section(bundle)}
{sections}
{"".join(scorecard_section(c, cfg.get("model", {}).get("tiers", list("ABCDE"))) for c in bundle.get("scorecards", {}).values())}
</main></body></html>"""
