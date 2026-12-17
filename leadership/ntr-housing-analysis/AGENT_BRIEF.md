# Agent Brief: MVNU 2027-28 NTR Target and Net Revenue

**How to use this:** Paste this whole file into your AI agent (Claude, ChatGPT, Copilot) as the first message, or attach it with `NTR_Housing_Model.xlsx`. Then ask your questions. The brief has all the data, the method, and the conclusions so far. The package also holds `BOARD_CASE.md` (the case to the Board) and `BOARD_DECK.md` (key points of the Board slide deck); PDFs and a Word copy are in `exports/`.

---

## Instructions for the agent

You are helping Mount Vernon Nazarene University leadership set a net tuition revenue (NTR) target for the 2027-28 new-student class. **The Board of Trustees asked for $11,800 NTR for the incoming class. Leadership is petitioning to set the goal at $10,800 instead, and this analysis supports that request.** Keep the case honest: if a question turns up evidence that favors $11,800, say so plainly. Use only the data in this brief and the attached workbook unless the user gives you more. When you calculate:

1. Always include housing and food revenue. Leaving it out understates what each student is worth and makes cutting enrollment look cheaper than it is.
2. Show the math in a short table and state your assumptions.
3. Test any proposed NTR against the 8-year trends below, on the same NTR basis (see "NTR basis"). Say whether it is realistic, not just what it would produce on paper.
4. Note that housing and food revenue is gross, not net of food and operating costs.
5. Be concise and write plainly.

---

## Key assumptions (2027-28)

| Input | Value | Source |
|---|---|---|
| Tuition + required fees per new student | $39,508 | $38,918 tuition (3% increase) + $590 fees, Encoura plan |
| Residential share of new students | 80% | Leadership assumption |
| Housing + food per resident | $11,490 | $6,990 housing + $4,500 food, Encoura plan |
| Housing + food per new student (blended) | $9,192 | 80% × $11,490 |
| Continuing students | 811 | From original scenario workbook |
| Continuing students' T&F / NTR | $32,040,988 / $8,229,836 | From original scenario workbook |

**Formulas**
- NTR per student = $39,508 × (1 − discount rate)
- Net revenue = (students × NTR) + (students × 80% × $11,490)
- Break-even students at a given NTR = baseline net revenue ÷ (NTR + $9,192)
- NTR needed at a given count = baseline net revenue ÷ students − $9,192

---

## Where the Board is coming from

The Board set $11,800 after seeing this campus table (NTR per student, same basis as the goal):

| Year | Campus tuition discount | Campus NTR per student |
|---|---|---|
| 2018-19 | 61.0% | $10,807 |
| 2019-20 | 61.0% | $11,206 |
| 2020-21 | 61.6% | $11,525 |
| 2021-22 | 63.9% | $11,222 |
| 2022-23 | 64.5% | $11,471 |
| 2023-24 | 67.3% | $10,953 |
| 2024-25 | 71.2% | $10,207 |
| 2025-26 | 72.9% | $9,837 |
| 2026-27 (proj.) | 75.2% | $9,318 |

- NTR per student fell four straight years while the discount rose 14 points. $11,800 is roughly the 2022-23 level plus one year of price increase. The concern is fair; acknowledge it first.
- The table shows per-student NTR but not totals. Fall 2025 new students paid more per head ($9,843) than Fall 2026 ($9,628), but 322 students brought in $3.17M of net tuition ($5.98M with housing) versus $3.63M ($7.42M) from 377.
- A $10,800 class lifts campus NTR to about $10,344 in 2027-28 (FAN Plan method), the first increase in four years.
- The FAN Plan puts 2026-27 at $9,329, $11 off the Board's $9,318: same basis, small difference in method.
- If the FAN Plan's method (continuing students' aid held flat in dollars) carries forward, campus NTR recovers further as heavily discounted classes graduate, under either goal. That depends on renewal policy, so it isn't used in the Board materials.

---

## NTR basis (read this first)

The goal, the model and the FAN Plan measure NTR as T&F minus **unfunded** institutional aid, so funded and endowed scholarships count as revenue. Encoura's trend deck measures NTR as T&F minus **all** institutional aid. The two differ by funded aid per student, about $830 per new student in Fall 2026. Always compare on the same basis.

| | Encoura basis (all aid) | Goal basis (unfunded aid) |
|---|---|---|
| Fall 2026 new students | $9,628 | ~$10,457 |
| Fall 2026 first-years | $9,674 | ~$10,609 |
| Fall 2026 transfers/readmits | $9,275 | ~$9,309 |
| Encoura 2027-28 first-year plan | $10,581 | ~$11,470 |
| Encoura 2027-28 blended plan (395–400 students) | ~$10,650–$10,850 | ~$11,430–$11,630 |

- **$10,800** is about this year's discount rate (~72.4–72.6% unfunded) at next year's 3% higher price: +3.3% over Fall 2026.
- **$11,800** is about what next year's price gives with unfunded aid per student held at this year's dollars (~$27,900 → $11,591). Book1 models it as a 70% discount ($11,852): +12.8% over Fall 2026.
- Trend years before 2026 can't be restated on the goal basis because the deck doesn't give funded aid by year.

---

## Scenario results

Baseline is ~$10,800 NTR at 370 new students (72.6% discount).

| Scenario | Discount | NTR | Housing/Food | Net Revenue | vs Baseline |
|---|---|---|---|---|---|
| ~$10,800 @ 370 (baseline) | 72.6% | $4,005,321 | $3,401,040 | $7,406,361 | — |
| $11,852 @ 370 | 70.0% | $4,385,388 | $3,401,040 | $7,786,428 | +$380,067 |
| $11,852 @ 350 | 70.0% | $4,148,340 | $3,217,200 | $7,365,540 | −$40,821 |
| $11,852 @ 325 | 70.0% | $3,852,030 | $2,987,400 | $6,839,430 | −$566,931 |
| $11,852 @ 300 | 70.0% | $3,555,720 | $2,757,600 | $6,313,320 | −$1,093,041 |
| ~$10,800 @ 400 | 72.6% | $4,330,077 | $3,676,800 | $8,006,877 | +$600,516 |
| $11,852 @ 400 | 70.0% | $4,740,960 | $3,676,800 | $8,417,760 | +$1,011,399 |
| ~$10,457 (Fall 2026, goal basis) @ 400 | 73.5% | $4,182,800 | $3,676,800 | $7,859,600 | +$453,239 |

**Break-even points**
- At $11,852 NTR you need **352 students** to match the baseline. Without housing it was 338, so housing raises the bar by about 14 students.
- At 400 students, NTR can fall to **$9,324** and still match the baseline.
- Each extra resident student at ~$10,800 NTR brings in about $22,300 (blended across residents and commuters: about $20,000).

---

## 8-year trends (Encoura deck)

### All new students (first-year, transfer, readmit)

| | F19 | F20 | F21 | F22 | F23 | F24 | F25 | F26 |
|---|---|---|---|---|---|---|---|---|
| Admitted | 1,050 | 1,053 | 1,098 | 949 | 1,010 | 1,195 | 1,108 | 1,401 |
| Enrolled | 374 | 386 | 343 | 319 | 303 | 366 | 322 | 377 |
| Yield | 35.6% | 36.7% | 31.2% | 33.6% | 30.0% | 30.6% | 29.1% | 26.9% |
| Avg revenue (T&F + H/F) | $37,652 | $38,916 | $40,627 | $42,093 | $43,376 | $45,933 | $47,133 | $48,110 |
| Avg inst. gift | $18,989 | $20,372 | $21,578 | $23,703 | $25,136 | $28,778 | $28,431 | $28,746 |
| **Avg NTR (all-aid basis)** | **$11,415** | $11,197 | $11,286 | $10,465 | $10,388 | $8,380 | $9,843 | **$9,628** |
| Net revenue per student | $18,640 | $18,285 | $18,865 | $18,288 | $18,230 | $17,195 | $18,573 | $19,691 |
| Total rev. minus unfunded gift | $6.97M | $7.06M | $6.47M | $5.83M | $5.52M | $6.29M | $5.98M | **$7.42M** |

### First-year only

| | F22 | F23 | F24 | F25 | F26 |
|---|---|---|---|---|---|
| Enrolled | 288 | 272 | 300 | 279 | 333 |
| Yield | 32.3% | 28.5% | 28.3% | 27.3% | 25.1% |
| Avg NTR (all-aid basis) | $10,010 | $9,991 | $8,522 | $9,421 | $9,674 |
| T&F discount rate | 70.7% | 71.9% | 77.1% | 75.4% | 74.8% |
| Unfunded tuition discount | 70.8% | 71.9% | 77.9% | 76.0% | 74.6% |
| Avg need (needy filers) | $37,254 | $39,423 | $40,754 | $41,899 | $42,910 |
| Avg EFC/SAI (needy filers) | $10,258 | $11,676 | $12,396 | $13,253 | $13,127 |

### Encoura 2027-28 plan
- **First-year:** 1,765 admits (up 436), 350 enrolled, 19.8% yield, avg NTR $10,581 (all-aid basis), T&F discount 74.8% → 73.2%. On the goal basis (funded aid added back) that's $11,470.
- **Segment yields planned:** Nazarene 30.5%, non-Nazarene 10.2%, athletes 65.0%.
- **Transfer/readmit:** 45 students at $12,806 NTR (fewer athletes, 15 → 10) or 50 at $11,092 (same athletes).
- **Blended plan:** about 395–400 new students at roughly $10,650–$10,850 NTR on the all-aid basis, or ~$11,430–$11,630 on the goal basis.

---

## Whole student body (FA27 FAN Plan, using Fall 2026 enrollment)

Continuing students move up one class at the 2027-28 price ($39,508) with their current unfunded aid held flat. Seniors graduate. Retention is 80% (FR→SO) and 90% (SO→JR, JR→SR), the rates the FAN Plan itself uses.

**2026-27 today:** 1,074 students, $10.02M NTR, **$9,329 average NTR**, 75.7% unfunded discount.

| Class | Students | Avg NTR | Unfunded DR |
|---|---|---|---|
| FR | 269 | $10,490 | 72.7% |
| SO | 250 | $8,752 | 77.2% |
| JR | 292 | $7,878 | 79.5% |
| SR (graduating) | 263 | $10,301 | 73.2% |

| Segment (all classes) | Students | Avg NTR | Unfunded DR | First-year avg NTR | First-year unfunded DR |
|---|---|---|---|---|---|
| Athletes | 438 | $7,886 | 79.5% | $10,300 | 73.2% |
| Nazarene, non-athlete | 239 | $8,313 | 78.3% | $10,122 | 73.6% |
| Non-Nazarene, non-athlete | 397 | $11,533 | 69.9% | $10,988 | 71.4% |

Segments were recomputed from student-level rows on the goal basis. The FAN Plan's own segment block doesn't remove endowment aid, so its averages run lower.

**Continuing students in 2027-28:** 703 students and $7.09M NTR after retention (avg $10,091). Assuming 100% retention, as the original Book1 "ALL" totals do, gives 811 students and $8.23M. That's $1.14M of NTR that won't show up.

**2027-28 campus total (with retention)**

| New-class scenario | Total NTR | Students | Campus avg NTR | vs 2026-27 |
|---|---|---|---|---|
| ~$10,800 @ 370 | $11.10M | 1,073 | $10,344 | +$1.08M (+10.8%) |
| $11,852 @ 370 | $11.48M | 1,073 | $10,699 | +$1.46M (+14.6%) |
| $11,852 @ 350 | $11.24M | 1,053 | $10,677 | +$1.22M (+12.2%) |
| $11,852 @ 325 | $10.95M | 1,028 | $10,648 | +$0.93M (+9.2%) |
| ~$10,800 @ 400 | $11.42M | 1,103 | $10,357 | +$1.40M (+14.0%) |

**What this means**
- At $10,800 the incoming class would have the highest NTR on campus: 16% above today's $9,329 average and above every current class.
- No current segment averages $11,800. The best is non-Nazarene non-athletes at $11,533. Nazarene non-athletes average $8,313.
- $10,800 still raises campus NTR about $1.08M (+10.8%) and the campus average about $1,000.
- At 370 students, the gap between the two goals is $380K, about 3.4% of total NTR. It's a third of what retention assumptions swing ($1.14M).
- Both goals ($10,800 and $11,800) apply to the incoming class only, not the campus-wide average.
- A side table in the FAN Plan pairs a 130 / 90 / 130 / 50 class (athletes, Nazarene, non-Nazarene, transfer) with 72.8% / 72% / 68.4% / 62.3% discounts. If those are discount rates on $39,508, they blend to about $11,900, which may be the $11,800 path. Against current first-year unfunded discounts that would mean athletes 73.2% → 72.8%, Nazarene 73.6% → 72% and non-Nazarene 71.4% → 68.4%. The notes are unlabeled and their discount basis is unknown, so don't use them without confirming.
- The FAN Plan's "Room & Food" lines are total aid minus T&F. That's aid applied beyond tuition, not housing revenue, so don't treat them as housing income. The segment block's "Unfunded Only" figures include endowment aid: they sum to total institutional aid ($32.09M), not unfunded aid ($31.19M). Also, cell B1107 (Nazarene avg) divides by the athlete count. Its value is wrong, but the total column is correct.

---

## Conclusions so far

**1. $11,800 is reachable on paper, but it puts enrollment at risk.**
- On the goal basis, Fall 2026 new students came in at about $10,457. $10,800 is +3.3%, roughly this year's discount rate at next year's price. $11,800 is +12.8%.
- $11,800 is about what holding aid per student flat in dollars would give. Encoura's own first-year plan lands near $11,470 on this basis, but it assumes 436 more admits (1,765) and 19.8% first-year yield.
- Yield fell from 35.6% (2019) to 26.9% (2026). Since 2022, need among needy filers rose $5,656 while their EFC/SAI rose $2,869, and EFC/SAI has been flat for two years. Holding aid flat while price rises would likely cost students.
- With housing counted, the higher NTR only pays off if the class shrinks by fewer than 18 students (under 5%).
- The honest case for $10,800 is risk, not impossibility: the class can hit it even if yield keeps sliding, and anything above it is upside.

**2. Volume is what drives revenue.**
- Fall 2026 had one of the lowest NTRs but the highest net revenue in eight years ($7.42M), because enrollment was 377.
- Reaching 400 would add $600K or more at ~$10,800 NTR, and leaves room to spend more aid per student.
- Caveats: 400 would be an 8-year high (the best year was 386). It depends on the planned jump in admits. In 2024, more students came with much lower NTR ($8,380). 80% of 400 is 320 new residents, so check bed capacity.

**3. $10,800 already moves the whole campus.** It's the highest-NTR class on campus, raises total NTR about $1.08M, and lifts the campus average about 11%. $11,800 adds only 3.4% more total NTR and carries much more enrollment risk. Retention is a bigger lever than the gap between the two goals.

**4. Recommendation:** Petition for $10,800 as the goal and treat Encoura's ~$11,470 first-year plan as upside. Aim high on enrollment, raise transfer NTR (the fewer-athletes option reaches ~$12,800), protect retention, and report NTR to the Board at each deposit milestone. Funded aid is already counted in the goal basis, so it isn't an extra lever.

---

## Good questions to ask your agent

- What NTR do we need at 360, 380 or 420 students to match the baseline?
- If residential share is 70% or 90%, how do the break-evens change?
- What if housing and food net only $5,000 per resident after costs?
- If yield drops 2 points for every 1-point cut in discount, what's the best discount rate?
- What happens if we take the fewer-athletes transfer option and use the baseline for first-years?
- Draft a one-page case to the Board for $10,800, with the three strongest numbers.
- How much would a 2-point gain in first-year retention be worth compared with the $11,800 goal?

## Limits of this analysis
- Housing and food are gross revenue, not net of cost.
- There's no price-sensitivity model. How much enrollment drops for each point of discount cut is a judgment call based on the yield trends.
- Continuing-student aid is held flat at 2026-27 unfunded amounts. Housing for continuing students isn't modeled because the FAN Plan has no residency data.
- Trend numbers were read from chart labels in the Encoura deck.
