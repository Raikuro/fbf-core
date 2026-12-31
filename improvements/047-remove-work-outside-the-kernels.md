# 047 - Remove the Work Outside the Kernels

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** D045, D046, `docs/PROFILING.md`, `fbf-api` 008

## Motivation

The compiled kernels take 1 to 2 % of the time of a batch. The rest is Python: building the plan, validating, and
converting numbers. Measured on 2026-12-31 on a Ryzen 7 5800X3D, with one batch in one process and the kernels compiled:

| Study | Simulations | Plan | Execution | Of it, compiled kernels |
|---|---:|---:|---:|---:|
| `ern_grid` | 20,160 | 0.36 s | 0.91 s | 0.027 s |
| `ern_part49` | 10,434 | 0.44 s | 4.26 s | 0.051 s |
| `ern_part52` | 10,434 | 2.87 s | 4.13 s | 0.065 s |

A graphics card could only replace the kernels, so it could not save more than that 2 %.

## Proposal

Two changes were tried together in a prototype, which gave equal statistics in every simulation:

1. `simulated_debt_path` converts each monthly loan draw to `Decimal` through text, and only the timeline uses them. Do
   it only when the timeline is requested.
2. The same series of interest rates is validated again for each unit and each context. Validate it once.

| Study | Plan and execution before | With both |
|---|---:|---:|
| `ern_part49` | 4.8 s | 2.7 s |
| `ern_part52` | 7.0 s | 4.9 s |

Then measure again, and look at the next ones: `build_interest_rate_schedule` (about half of the plan of `ern_part52`),
the monthly rates of Part 49 and Part 52, `build_initial_portfolio` for each unit, and `_materialize_price_float`.

## Risks

- A validation that no longer covers some path. The prototype recognised a series by its identity in memory, which is not
  safe for production.
- The memory estimate (D046) may need new measurements.

## Tests

The current suite, which compares the results with the reference engine, and a comparison of outcomes before and after.

## Acceptance criteria

- [x] The outcomes of every shipped study are equal before and after
- [x] Both studies improve at least as much as in the prototype
- [x] The remaining time is measured again and recorded here or in a new card

## Resolution

Done on 2026-12-31. The loan draws are not converted at all in a normal run: they stay floats, and only the timeline makes
them `Decimal`. The type `RateSeries` proves that a series was validated. Each price is converted once for all the
cohorts that share it, and a fixed rate is divided once.

The 10,832,780 outcomes of the 14 shipped studies are equal before and after, and so are the monthly values of 12
paths or fewer of each study. The memory estimate stays at least 24 % above the measured peak.

| Study | Plan before | Plan now | Execution before | Execution now |
|---|---:|---:|---:|---:|
| `ern_grid` | 0.34 s | 0.34 s | 0.86 s | 0.80 s |
| `ern_part49` | 0.40 s | 0.40 s | 4.16 s | 1.21 s |
| `ern_part52` | 2.76 s | 1.29 s | 3.95 s | 1.53 s |

What is left is spread over many small steps. The largest are building the schedule and the monthly rates of Part 52,
and validating each slice of the data again. Each unit keeps its own portfolio, which is an invariant of the plan.
