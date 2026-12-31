# 050 - Use One Kernel for Every Study That Spends

- **Status:** approved
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** 048, 051, D007, D023, D053

## Motivation

`numba_kernel.py` has seven kernels for a portfolio that pays for spending: fixed real, with external flows,
constant nominal, buy and hold, Part 49, Part 49 with buy and hold, and Part 52. All repeat the same month: withdraw, then
grow. The rule of the maximum LTV and of failure is copied in three of them, and each of its last three changes had to edit
all three. The owner asked on 2026-12-31 to join them, without a noticeable loss of speed.

A prototype of one kernel, of about 60 lines, was compared with the seven on 2026-12-31: 3,000 random paths of 480 months
in each of ten cases, with between 0 and 56 % of failures. The result, the failure month, the monthly values, and the loan
were equal to the last bit in all of them. Time of one path, in microseconds, with the monthly values:

| Case | Today | One kernel |
|---|---:|---:|
| Fixed real | 1.31 | 1.57 |
| External flows | 1.43 | 1.62 |
| Constant nominal | 1.53 | 1.96 |
| Buy and hold | 3.02 | 3.12 |
| Part 49 | 1.92 | 1.95 |
| Part 49, buy and hold | 3.16 | 2.93 |
| Part 52 | 3.45 | 3.56 |

The simulation itself is not slower. Measured again on 2026-12-31 with 1 to 480 months, in microseconds for each path:

| Case | 1 month | 480 months | Each month more, in nanoseconds |
|---|---:|---:|---:|
| Fixed real, today | 0.51 | 1.23 | 1.55 |
| Fixed real, one kernel | 0.89 | 1.59 | 1.48 |
| Constant nominal, today | 0.43 | 1.46 | 2.16 |
| Constant nominal, one kernel | 0.93 | 1.94 | 2.16 |

The difference is a fixed 0.4 to 0.5 microseconds for each call, the likely cause being its 23 arguments instead of 5 or 6.
It is 28 % of constant nominal only because that kernel is so short. A simulation of a study takes about 75 microseconds
in all (D048), so it is about 0.6 % of the run.

## Proposal

Write one kernel with one function for the forced sale, and delete the seven. How it keeps the speed: a study without debt
passes `None` for the rates, and Numba then compiles a version without that code. The same applies to the external flow, the
weights that drift, and the trigger of Part 52.

- `horizon` means the same for every study: the number of monthly rows, the first one before retirement. The results already
  have the same rows with and without debt; only the kernels without debt receive one less, and count the failure month
  from 0 instead of 1. Their executors correct both, and that code goes. The prototype already works this way.
- Part 49 passes its sale and its draw separately. Calculating one from the other changes the last digits.
- Pass every argument. When one is omitted, Numba takes 80 microseconds to start each call.

`_simulate_loans` stays: it has several loans with instalments and takes them at the start (D053). So does
`deterministic_kernel.py`.

The prototype did not have the outputs of weights, repayments, draws, and LTV, nor the choice of not enforcing the LTV. Do
051 first, because only the optimizer of Part 52 uses `out_metrics`.

## Risks

- One kernel with many options can be harder to read than seven short ones. If it needs more than about 100 lines of code,
  stop and ask the owner.
- Each combination of options is compiled once, so the first run after installing may take longer.
- If any digit changes, D007 applies.

## Acceptance criteria

- [ ] The outcomes of the 14 studies, and a sample of their monthly values, are equal before and after
- [ ] The time of each study is not more than 2 % longer, measured with the kernels already compiled
- [ ] The time of compiling everything is measured before and after, and written here
- [ ] The rule of the LTV and of failure for spending is written once
