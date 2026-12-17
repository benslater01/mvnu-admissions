# Agent Brief: MVNU 2027-28 NTR Target and Net Revenue

**How to use this:** Paste this whole file into your AI agent (Claude, ChatGPT, Copilot) as the first message, or attach it with `NTR_Housing_Model.xlsx`. Then ask your questions. The brief has all the data, the method, and the conclusions so far.

---

## Instructions for the agent

You are helping Mount Vernon Nazarene University leadership set a net tuition revenue (NTR) target for the 2027-28 new-student class. Use only the data in this brief and the attached workbook unless the user gives you more. When you calculate:

1. Always include housing and food revenue. Leaving it out understates what each student is worth and makes cutting enrollment look cheaper than it is.
2. Show the math in a short table and state your assumptions.
3. Test any proposed NTR against the 8-year trends below. Say whether it is realistic, not just what it would produce on paper.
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
| $9,628 (Fall 2026 actual) @ 400 | 75.6% | $3,851,200 | $3,676,800 | $7,528,000 | +$121,639 |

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
| **Avg NTR** | **$11,415** | $11,197 | $11,286 | $10,465 | $10,388 | $8,380 | $9,843 | **$9,628** |
| Net revenue per student | $18,640 | $18,285 | $18,865 | $18,288 | $18,230 | $17,195 | $18,573 | $19,691 |
| Total rev. minus unfunded gift | $6.97M | $7.06M | $6.47M | $5.83M | $5.52M | $6.29M | $5.98M | **$7.42M** |

### First-year only

| | F22 | F23 | F24 | F25 | F26 |
|---|---|---|---|---|---|
| Enrolled | 288 | 272 | 300 | 279 | 333 |
| Yield | 32.3% | 28.5% | 28.3% | 27.3% | 25.1% |
| Avg NTR | $10,010 | $9,991 | $8,522 | $9,421 | $9,674 |
| T&F discount rate | 70.8% | 71.9% | 77.9% | 76.0% | 74.6% |
| Avg need (needy filers) | $37,254 | $39,423 | $40,754 | $41,899 | $42,910 |
| Avg EFC/SAI (needy filers) | $10,258 | $11,676 | $12,396 | $13,253 | $13,127 |

### Encoura 2027-28 plan
- **First-year:** 1,765 admits (up 436), 350 enrolled, 19.8% yield, avg NTR $10,581, discount 73.2%. Counting $311K of funded aid lifts avg NTR to $11,470.
- **Segment yields planned:** Nazarene 30.5%, non-Nazarene 10.2%, athletes 65.0%.
- **Transfer/readmit:** 45 students at $12,806 NTR (fewer athletes, 15 → 10) or 50 at $11,092 (same athletes).
- **Blended plan:** about 395–400 new students at roughly $10,650–$10,850 NTR.

---

## Conclusions so far

**1. $11,800 NTR is not recommended.**
- No year in the deck was that high. The peak was $11,415 (2019), and Fall 2026 was $9,628, so it would take a 23% jump in one year.
- It needs about a 70% discount rate, down from 74.6% now and below Encoura's 73.2% plan. Average gift would have to drop about $1,090 while tuition rises $1,190.
- Yield has fallen every few years (35.6% → 26.9%), the plan already assumes 10.2% non-Nazarene yield, and need is rising faster than what families can pay. Cutting aid would likely cost students.
- With housing counted, the higher NTR only pays off if the class shrinks by fewer than 18 students (under 5%).

**2. Volume is what drives revenue.**
- Fall 2026 had one of the lowest NTRs but the highest net revenue in eight years ($7.42M), because enrollment was 377.
- Reaching 400 would add $600K or more at ~$10,800 NTR, and leaves room to spend more aid per student.
- Caveats: 400 would be an 8-year high (the best year was 386). It depends on the planned jump in admits. In 2024, more students came with much lower NTR ($8,380). 80% of 400 is 320 new residents, so check bed capacity.

**3. Recommendation:** Hold NTR around $10,000–$11,000, aim high on enrollment, and get NTR gains from transfers (the fewer-athletes option) and from counting funded aid, not from an across-the-board discount cut.

---

## Good questions to ask your agent

- What NTR do we need at 360, 380 or 420 students to match the baseline?
- If residential share is 70% or 90%, how do the break-evens change?
- What if housing and food net only $5,000 per resident after costs?
- If yield drops 2 points for every 1-point cut in discount, what's the best discount rate?
- What happens if we take the fewer-athletes transfer option and use the baseline for first-years?
- How much funded aid would close the gap to $11,000 NTR?

## Limits of this analysis
- Housing and food are gross revenue, not net of cost.
- There's no price-sensitivity model. How much enrollment drops for each point of discount cut is a judgment call based on the yield trends.
- Continuing-student figures come from the original scenario workbook and are held constant.
- Trend numbers were read from chart labels in the Encoura deck.
