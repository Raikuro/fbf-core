# 027 - Use the Peak of the Articles in Active Glidepaths

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 010; [methodology](../docs/ERN_METHODOLOGY.md#active-glidepath-ath)

## Motivation
An active glidepath buys equity only while the index is below its peak. We use the real index
and its peak since 1871. Parts 19 and 20 used the **nominal** total return index and its peak
**since the retirement**. Three independent checks, repeated on 2026-12-29, agree.

**1. The chart of active glidepaths of Part 19** (60 to 100 %, 0.4 %, January cohorts of 1965 to
1980). Mean vertical distance between its 16 curves and each rule, where one pixel is about
0.07 points of equity:

| Index | Peak since 1871 | Peak since the retirement |
|---|---:|---:|
| Real | 74 pixels (our rule) | 48 pixels |
| Nominal | 10 pixels | **1.5 pixels** |

In the chart the curves reach 100 % between months 121 and 165. With our rule they do it between
months 100 and 121.

**2. The withdrawal rates of tables 01 of Part 19 and 02, 03, and 06 of Part 20.** Values that
differ by at most 0.01 points before rounding, with data to 2017-07 and the 0.05 % fee:

| Strategies | Values | Our rule | Nominal, since the retirement |
|---|---:|---:|---:|
| Active | 504 | 192 (38 %) | 419 (83 %) |
| Passive, which have no peak | 760 | 659 (87 %) | The same |

**3. Table 02 of Part 19**, retirement of July 1949, whose 60 years need no future returns: the
article gives 7.770 %, the new rule 7.774 %, and ours 8.306 %. This needs a slope of 0.3 %: the
row says 0.4 %, but five of its six values fit 0.3 % within 0.01 points and none fits 0.4 %, so the
label is probably a mistake.

The text of the articles only says "below its all-time high". In a comment of 2025-01-10 the
author says that the peak is adjusted for inflation, which does not fit what was published in 2017.

## Proposal
Use the nominal index and the peak since the retirement for active glidepaths, in every executor.
Correct the methodology and the glidepath contract, and repeat the study of residual differences of
Parts 19 and 20. Part 52 keeps the real index, which its own evidence supports.

No new input is needed: the real returns multiplied by the CPI give the nominal index within
3e-10, with the same state in every month of every cohort.

## Risks
- It changes the result of every active glidepath.
- `is_underwater` belongs to a snapshot and is shared by all cohorts and by the other consumers.
  A peak since the retirement depends on the cohort, so it cannot be stored there.
- The caches of weights must not mix cohorts.

## Tests
- Active glidepaths against the published tables, with the limits used for the passive ones.
- A path whose real and nominal peaks differ, and one whose peak before the retirement is higher.
- The engine equals the independent calculation in every cell of Part 20.

## Acceptance criteria
- [x] At least 80 % of the 504 active withdrawal rates are within 0.01 points
- [x] Part 52 does not change
- [x] Automated test

## Resolution
Both executors take the peak of the nominal index since the first month of the cohort. Of the 504
active withdrawal rates, 419 (83 %) are within 0.01 points, and the engine equals the independent
calculation in the 320 cells of Part 20. Part 52 and the state of each snapshot keep the real index.
Levels closer than 1e-9 count as equal: the published index does not change from August to
September 1951, and rounding would make it fall. In the residual study the baseline is 22/5/19.
