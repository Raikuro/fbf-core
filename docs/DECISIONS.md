# Architectural Decisions

The decisions, accepted limitations, and scope exclusions in force today. Each
record states the choice, why it was made, and what a maintainer must respect.

This document does not grow with history:

- When a decision changes, rewrite its record in place. When it no longer applies,
  delete it. Git keeps the old text.
- Keep a record short. Methodology, results, and evidence belong in
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) or in the fixtures, and unfinished work
  in [`improvements/`](../improvements/README.md).

---

## Decision Index

Cite decisions by number. A new decision takes the next number, D071, with the heading
`## Dnnn. <Title>` and a row here. Numbers of deleted decisions are not reused.

| No. | Decision |
|---|---|
| D001 | [Identity of a Study, Its Data, and Its Runs](#d001-identity-of-a-study-its-data-and-its-runs) |
| D002 | [Optional Maximum Drawdown](#optional-maximum-drawdown) |
| D004 | [Arrays-Only Configuration Model](#arrays-only-configuration-model) |
| D005 | [Multi-Horizon Execution](#multi-horizon-execution) |
| D006 | [Policy Instance Sharing](#policy-instance-sharing) |
| D007 | [Changes in Results Need Approval and Evidence](#changes-in-results-need-approval-and-evidence) |
| D008 | [ERN Oracle as Canonical Ground Truth](#ern-oracle-as-canonical-ground-truth) |
| D009 | [Evaluation Dimensions vs Simulation Dimensions](#evaluation-dimensions-vs-simulation-dimensions) |
| D011 | [Binary CAPE Classification for Part 20](#binary-cape-classification-for-part-20) |
| D015 | [Where the Data Comes From, and What the Repository Says of It](#d015-where-the-data-comes-from-and-what-the-repository-says-of-it) |
| D016 | [Differences from Published Values Are Expected and Classified](#d016-differences-from-published-values-are-expected-and-classified) |
| D023 | [Maximum LTV and Debt Failure](#maximum-ltv-and-debt-failure) |
| D025 | [Part 52: Index-Level Drawdown and Repayment Triggers](#part-52-index-level-drawdown-and-repayment-triggers) |
| D028 | [Part 52: Borrow% Budget Base](#part-52-borrow-budget-base) |
| D035 | [Debt Known-Answer Cases Live with the Independent Recurrence Reference](#debt-known-answer-cases-live-with-the-independent-recurrence-reference) |
| D036 | [Execution Engine: Numba-only](#execution-engine-numba-only) |
| D040 | [CI Trigger and Development Version](#d040-ci-trigger-and-development-version) |
| D043 | [One Public Builder for Every Study](#d043-one-public-builder-for-every-study) |
| D045 | [Split a Study by Cohorts, in Batches of 20,000 Simulations](#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations) |
| D046 | [Estimate Memory from Fitted Costs](#d046-estimate-memory-from-fitted-costs) |
| D047 | [One Success Grid for Parts 1, 2, and 3](#d047-one-success-grid-for-parts-1-2-and-3) |
| D048 | [One Rate for Every Cohort Is a Study](#d048-one-rate-for-every-cohort-is-a-study) |
| D049 | [Research Data Lives in Its Own Repository](#d049-research-data-lives-in-its-own-repository) |
| D050 | [Two Percentile Rules: One for Studies, One to Compare with the Articles](#d050-two-percentile-rules-one-for-studies-one-to-compare-with-the-articles) |
| D051 | [Loans to Invest](#d051-loans-to-invest) |
| D052 | [Loans with a Variable Rate](#d052-loans-with-a-variable-rate) |
| D053 | [Separate Engines, One Package](#d053-separate-engines-one-package) |
| D054 | [What Stays Repeated](#d054-what-stays-repeated) |
| D055 | [One Package: the Service and Its Engine](#d055-one-package-the-service-and-its-engine) |
| D056 | [PostgreSQL for the data and the queue](#d056-postgresql-for-the-data-and-the-queue) |
| D057 | [Store outcomes and calculate trajectories](#d057-store-outcomes-and-calculate-trajectories) |
| D058 | [One supervisor, and workers for one run](#d058-one-supervisor-and-workers-for-one-run) |
| D059 | [Pause, cancel, and resume](#d059-pause-cancel-and-resume) |
| D060 | [Only this computer](#d060-only-this-computer) |
| D061 | [A rate search is a study](#d061-a-rate-search-is-a-study) |
| D062 | [At most 10,000 configurations](#d062-at-most-10000-configurations) |
| D063 | [Settings in one file](#d063-settings-in-one-file) |
| D064 | [The directory of the database](#d064-the-directory-of-the-database) |
| D065 | [Only PostgreSQL in Docker](#d065-only-postgresql-in-docker) |
| D066 | [One worker for each core](#d066-one-worker-for-each-core) |
| D067 | [The service writes the CSV](#d067-the-service-writes-the-csv) |
| D068 | [Groups by the market at the start](#d068-groups-by-the-market-at-the-start) |
| D069 | [The service reads the studies](#d069-the-service-reads-the-studies) |
| D070 | [A study can bring its data](#d070-a-study-can-bring-its-data) |

---

## D001. Identity of a Study, Its Data, and Its Runs

**Decision:** Three things are identified separately:

- **Study:** `StudyDefinition`, versioned canonical JSON with every parameter, the initial
  wealth, and the hashes of the data files that the study brings (D070). Its identity is the SHA-256 of that text, including the
  name and description.
- **Inputs:** the SHA-256 of the list of source files that the study reads, its own included, with their hashes, and the Core version.
  Every result of a repeatable study carries them in `provenance`, with the study hash.
- **Run:** a UUID assigned by whoever owns the run, not by Core. One study may have many runs, and
  one run many Core calls.

What the definition cannot represent has no definition and no provenance: a cohort filter function,
a dataset passed by the caller, and a plan built directly. Store such a study only after expressing
it as configuration, for example with cohort dates.

**Why:** A plan stored piece by piece loses the parameters that nobody remembered to store, and two
different studies can look equal. The definition is small, complete, and rebuilds the same plan. The
same definition may give other results in another Core version, so the version belongs to the inputs.

**Consequence:** A new, removed, or renamed field in a serialized class needs a new
`format_version` now that `fbf-api` stores definitions; a test pins the fields of the
current one. The data hash leaves out the federal funds rate when the study does not read it, so a change in
that file stops no other run. Every study reads the other files: the returns, the CPI, and the CAPE, which groups its results.

---

## Optional Maximum Drawdown

**Decision:** Maximum drawdown and per-month drawdown are optional values.
`None` denotes unavailable; `0.0` denotes a measured path with no decline.
Core does not aggregate it. Whoever aggregates, as `fbf-api` does, leaves out the
unavailable values and returns `None` when there is none.

**Why:** Some paths, such as a path of one month, cannot
establish a drawdown. Reporting them as zero would fabricate a measured value
and distort cross-strategy comparisons.

**Consequence:** Storage and presentation code must preserve `None`.

---

## Arrays-Only Configuration Model

**Decision:** Parameter arrays form a Cartesian product. Alternatively,
`allocation_policy.configurations` lists constrained policy tuples, each crossed
with the remaining study axes. Each tuple may declare its own policy type and
otherwise inherits `allocation_policy.type`. The two forms are mutually exclusive.
There is no base/fallback configuration or `parameters` section.

**Why:** Part 19/20 glidepaths require constrained `(start, end, slope, mode)`
tuples so each slope matches its spread.

**Consequence:** Single-value axes use one-element arrays.

**Public API:** The parameter-configuration and sweep surface exposed at Tier 1
is `StudyConfiguration`, `ParameterConfiguration`, `ParameterAxis`, and
`ParameterSweepEngine` (all re-exported from `fbf.core.study`). The study
mapping, from a YAML file or from JSON, is the sole source of study-definition
parameters: `StudyConfiguration` interprets it, and `build_study_plan` turns
that into a `ResearchPlan` of `PlannedSimulationUnit` values.

---

## Multi-Horizon Execution

**Decision:** The generic executor simulates only the longest horizon of each path and cuts the
shorter ones, with their drawdown, from it. The debt executor (Parts 49 and 52, and loans to invest)
runs the kernel once for each horizon, but prepares the market data and the interest rates once. A
Numba kernel calculates the drawdown from flows that each path already holds as floats, and its
monthly values become Python objects only when the timeline is requested. A caller can run a study
in parts of whole cohorts ([D045](#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations));
the results keep the plan order.

**Why:** In the generic families a shorter horizon is an exact prefix of the longest one. In the
debt families it is not: the last month of each horizon has no withdrawal, loan draw, or
repayment. Their kernel takes microseconds, so cutting its result would save nothing; the
expensive part is preparing the rates. Seconds for 60 cohorts, with equal results
(2026-12-29):

| Executor | Horizons | Every horizon simulated | Work shared | And compiled drawdown | And float flows |
|---|---:|---:|---:|---:|---:|
| Constant | 4 | 5.66 | 2.69 | 1.75 | 1.31 |
| Glidepath | 2 | 4.30 | 3.44 | 2.32 | 1.67 |
| Part 49 | 2 | 1.28 | 0.88 | 0.66 | 0.52 |
| Part 49, buy and hold | 2 | 1.26 | 0.88 | 0.64 | 0.51 |
| Part 52 | 2 | 3.72 | 1.31 | 1.12 | 0.99 |
| Percentile search | 1 | 5.10 | 5.14 | 2.67 | 1.29 |

The percentile search of the articles has a single horizon, so it gains only from the drawdown.
Converting the `Decimal` withdrawals month by month cost more than the drawdown itself. Nominal
withdrawals and external cash flows still do it, because their amounts are calculated in `Decimal`.
Monthly values are much larger than the rest ([D046](#d046-estimate-memory-from-fitted-costs)), so a
study with them runs in small parts.

**Consequence:** Each Core call executes sequentially in one process. The service
may run multiple calls in separate processes.

---

## Policy Instance Sharing

**Decision:** Reuse one policy instance per distinct parameter value rather
than creating a fresh object per simulation unit.

**Why:** Parameterized studies repeat policy values across units. In an ERN grid of
313,020 simulations (5 equity shares, 9 rates, 4 horizons), sharing replaces 626,040
objects with 14, and building the plan takes 338 MiB instead of 473 (2027-01-01).

**Consequence:** Policies must remain stateless for sharing to be safe.

---

## Changes in Results Need Approval and Evidence

**Decision:** Code may be cleaned up and corrected freely while simulation
results stay equal. A change that alters results needs the owner's approval and
evidence from an oracle, a source, or a test showing why the new result is right.

---

## ERN Oracle as Canonical Ground Truth

**Decision:** The independent ERN oracles are canonical ground
truth for their respective methodologies. Production conformance is validated
against independent `Decimal` or hand-calculated oracles, not by routing
production through a second engine.

**Why:** SWR research requires exact expected values. A discrepancy between
production and an independent oracle is a defect. A difference from a published
article value is classified under [D016](#d016-differences-from-published-values-are-expected-and-classified).

**Consequence:** ERN E2E gates are opt-in. The comparisons of the float kernels with the
Decimal references allow a small difference in the final value, and one month in the
failure month. A comparison based on T+1 terms and a multiplicative fee
is not a validation target and must not determine production expected values.

---

## Evaluation Dimensions vs Simulation Dimensions

**Decision:** `final_value_target` is an evaluation dimension, not a simulation
dimension. It must not participate in trajectory identity and must not cause
additional trajectory execution.

**Why:** A trajectory is defined by start cohort/date, allocation and
withdrawal parameters, initial wealth, initial portfolio, and other
state-affecting inputs. `final_value_target` is a post-simulation
classification check; it does not affect monthly state.

The executor deduplicates contexts that share trajectory parameters but differ
only in target. The final-value check runs per target after path evaluation.
`run_cohort_batch`, which the service uses, goes further: it plans and runs one
configuration for each path, and then judges its end for each target. Processor time
with equal results (2027-01-01), against one plan and one result for each target:

| Study | Simulations | One for each target | One for each path |
|---|---:|---:|---:|
| `ern_grid`, one target | 313,020 | 19.3 s | 18.7 s |
| `ern_grid`, five targets | 1,565,100 | 59.8 s | 20.0 s |
| `ern_part49`, three targets | 31,302 | 2.3 s | 1.8 s |

**Alternatives rejected:** Separating `TrajectoryPlan` from `EvaluationPlan` in the
public API. `execute_study_plan` keeps one unit and one result for each target, because
its callers pair them, and the tests compare the batches with it.

**Consequence:** Future evaluation-only dimensions must follow the same
pattern. The generic Numba fixed-real path uses the withdrawal-first recurrence for
every context regardless of target.

---

## D016. Differences from Published Values Are Expected and Classified

**Decision:** Different data, cutoffs, and unstated conventions give different
results in every article, so a difference is expected. Classify each difference
with its evidence; `unattributed` is a valid class. Never change an anchor, a
threshold, or data to remove a difference. A controlled comparison does not
prove cause. A closed difference may be investigated again at any time. Values
from a small analytical reconstruction or diagnostic run are not acceptance.
See [ERN methodology](ERN_METHODOLOGY.md#part-1920-residual-differences).

## Binary CAPE Classification for Part 20

**Decision:** Part 20 uses a binary CAPE classification (HIGH/LOW) that differs
from the four-level model at the `CAPE=20` boundary.

**Why:** Part 20 splits cohorts into `HIGH: CAPE > 20` and `LOW: CAPE <= 20`.
The four-level model classifies `CAPE=20` as HIGH, while the binary model
classifies it as LOW. The difference is intentional.

**Consequence:** `CapeBinary`/`classify_cape_binary()` and
`CapeRegime`/`classify_cape_regime()` coexist independently. Both take a CAPE
value: a cohort without one gets no regime, never a default one.

---

## D015. Where the Data Comes From, and What the Repository Says of It

**Decision:** The repository credits the articles and their author in
[`REFERENCES.md`](REFERENCES.md), and describes each data file by its content and by the article it
supports. It does not name the author's working files or cite their cells. The detailed
provenance and the tools that extracted the data are kept outside Git.
`tests/contract/test_no_private_sources.py` enforces it.

**Why:** Those files are the author's working material, not part of this project. The articles are the
published reference.

**Alternatives rejected:** Keeping the extraction tools without the names, because they cannot run
without those files. Presenting the data as if its origin were unknown, or taken directly from
Shiller or FRED, because that is not true.

**Consequence:** Nobody else can trace the values to their source, and
[`DATASETS.md`](../DATASETS.md#3-canonical-source-policy) says so. Integrity is still checked by
hash. The Git history keeps the earlier mentions. The same holds for `fbf-data`
([D049](#d049-research-data-lives-in-its-own-repository)).

---

## Maximum LTV and Debt Failure

**Decision:** Each loan has two separate settings for its maximum LTV (loan divided by portfolio, after the
flows of each month): `ltv_enforcement`, if passing it forces a sale, and `ltv_is_failure`, if it counts as a
failure. For the loan for spending of Parts 49 and 52, the maximum is 100% and both settings are true unless the
study says otherwise. The canonical Part 49 does not force a sale.

| Forced sale | Counts as a failure | Above the maximum LTV |
|---|---|---|
| No | No | Nothing; the debt can be above the portfolio |
| No | Yes | The path is calculated to the end, but it is a failure (`ltv_exceeded`), dated at the first such month |
| Yes | No | What is needed to return to the maximum is sold, and the path goes on if capital is left |
| Yes | Yes | The same sale, and the path ends as a failure (`margin_call_terminal`) |

**Why:** Part 49 says of a loan that passes the portfolio that "you would have wiped out your
portfolio" and that the later recovery "is irrelevant". It simulates no forced sale: its
charts continue for 30 years, and 75% is only the example of one broker. A mortgage never forces a sale and a
margin loan does, and neither of them says if the study must count it as a failure.

**Consequence:** The failure month of `ltv_exceeded` can be earlier than the last calculated month, even if the
portfolio recovers later. With a maximum of 100%, a sale leaves nothing, so the path ends as `depleted`. Without
`ltv_is_failure`, a debt above the portfolio at the end is still a failure, `debt_not_covered`. In the shipped
studies, 39 of the 10,434 runs of Part 49 fail, and none of Part 52. The 50% loan limit of the article of Part 52 is
a condition on its results, not this setting.

---

## Part 52: Index-Level Drawdown and Repayment Triggers

**Decision:** Both the drawdown trigger and the fresh-ATH repayment trigger use
the real S&P 500 TR index, not the simulated portfolio.

**Why:** ERN defines the triggers against the real S&P 500 TR ATH.

**Consequence:** No portfolio-peak state is needed. The kernel compounds the drawdown
from the equity index levels, starting at zero in the first month of each trajectory, and
repays when it returns to zero. It does not read `MarketSnapshot.running_ath`,
so a peak before retirement does not count.

---

## Part 52: Borrow% Budget Base

**Decision:** Borrow% is the share of the monthly budget funded by the loan,
where `budget = initial_wealth × withdrawal_rate / 12`.

**Why:** ERN calibrates the withdrawal rate against the initial portfolio and
looks for the highest rate that meets his constraints, which requires a fixed
budget base.

**Consequence:** Budget is computed from initial wealth, not current portfolio
value, so it stays constant across periods.

---

## Debt Known-Answer Cases Live with the Independent Recurrence Reference

**Decision:** The independent Decimal recurrences of Parts 49 and 52 are in
`tests/unit/execution/debt_recurrence_reference.py`, and executor tests compare
the production kernels against them or against a hand calculation.

**Why:** A test that never calls production proves nothing about it. The reference uses the
kernel's monthly order, so it checks the arithmetic, not whether the order is right. For
Part 52, `test_part52_author_trajectory.py` checks the order against the author's own
monthly balances.

**Consequence:** Check a new debt case against that reference or by hand. The
reference is maintained independently and is never derived from production code.

---

## Execution Engine: Numba-only

**Decision:** Numba is the sole production execution engine. There is no `Decimal`
engine, backend or strategy selector, worker-count option, or parallel executor
inside Core. Consumers may run separate processes over cohort batches.

**Why:** Two engines mean divergent recurrences, different fee and timing semantics,
and ambiguous fallbacks. Numba plus independent oracles avoids that and makes
unsupported configurations fail explicitly.

**Alternatives rejected:** Deprecated selector aliases, an automatic fallback that
hides capability gaps, and silent approximation of unsupported workloads.

**Consequence:** One fail-closed dispatcher selects a Numba executor for the complete
plan. Unsupported configurations raise `UnsupportedConfigurationError`.

---

## D040. CI Trigger and Development Version

**Decision:** H003 of `superagente-web` applies: `.github/workflows/ci.yml` runs only on `v*` tags and by
manual start. The FBF packages stay at `0.1.0.dev0` until the owner releases 0.1.0.

---

## D043. One Public Builder for Every Study

**Decision:** A study declares its kind through its sections, including `omy`; there is no
kind field. `build_study_plan` builds every kind from its configuration, and `open_study`
and `run_cohort_batch` do it from its definition with the same code, so the service never
detects the study kind. The CAPE of a cohort comes from the state of the market at its
start (`cohort_start_states`) and is used only to group results. The articles label a
cohort with its retirement month, one month after the start date that the builder gives to
it.

**Why:** Simulation inputs can be derived from the study configuration and
market data; the CAPE of a cohort does not change windows, portfolios, or results.

**Consequence:** An `omy` study uses its own original wealth, also as the withdrawal
base, instead of the `initial_wealth` argument. A setting that an `omy` study does not
support, such as debt, raises `ValueError`.

---

## D045. Split a Study by Cohorts, in Batches of 20,000 Simulations

**Decision:** A study is divided only by cohort. A batch takes whole cohorts, with all their
parameters, until it has about 20,000 simulations. A worker process runs many batches; it is not
started again for each one.

**Why:** A split by cohort repeats no simulated month and no growth series in any executor, and it
gives equal results. Measured on 2027-01-01 with `tools/benchmark_split.py --cohorts 60`, as time
against the whole study:

| Split | Constant | Glidepath | Part 49 | Part 49, buy and hold | Part 52 | Percentile search |
|---|---|---|---|---|---|---|
| 1 cohort | 1.12 | 1.13 | 1.68 | 1.74 | 2.04 | 2.00 |
| 10 cohorts | 0.97 | 0.99 | 1.05 | 1.04 | 1.04 | 1.06 |
| 30 cohorts | 0.96 | 0.99 | 1.00 | 0.99 | 0.96 | 1.01 |
| Allocation, glidepath, or strategy | 1.19 | 1.58 | 1.23 | 1.21 | - | 1.63 |
| Withdrawal rate | 1.43 | 1.52 | 1.22 | 1.22 | 1.41 | - |
| Horizon | 1.19 | 1.29 | 1.04 | 1.03 | 0.97 | - |
| Final target | 1.35 | 2.24 | 1.54 | 1.58 | 1.64 | - |
| Debt parameters | - | - | 1.28 | 1.28 | 1.41 to 1.83 | - |
| Search iteration | - | - | - | - | - | 3.76 |

A batch of 20,000 simulations takes from 0.8 seconds (constant) to about 6.5 (Part 52), so
stopping a run loses little work. With 108,000 constant simulations, these batches took 11 % less
time than the whole study and lowered the peak memory from 347 to 210 MB, of which about 160 MB
are the process itself. Batches of half or double the size differed by about 7 % or less, and those of
Part 52 by 2 %. A new worker costs about 0.35 seconds, about 40 % of the shortest batch.

**Alternatives rejected:** Splitting by horizon, because it repeats the work that
[D005](#multi-horizon-execution) saves and gives very few batches. One cohort for each batch,
because it takes up to twice as much time.

**Consequence:** The size applies to results without monthly trajectories; those need a
smaller batch, of 500 ([D046](#d046-estimate-memory-from-fitted-costs)). A study with fewer
simulations is one batch.
`open_study`, `split_cohorts`, and `run_cohort_batch` apply the split to a study definition. Every shipped
study gives in batches exactly the results of the whole one, and the peak memory follows the batch: 782,550
simulations of Part 2 need 178 MiB instead of 630. Combining refuses missing, repeated, or incomplete
batches, and those of another study, data, or Core version, because a partial result would look complete. The
percentile search of the articles has no study definition: it splits by passing part of the cohort dates to
`run_percentile_search`.

---

## D046. Estimate Memory from Fitted Costs

**Decision:** `estimate_memory` calculates the peak memory of a study from fixed costs fitted to
measured peaks, without building the plan. The peak is a fixed part plus an equal amount for each
cohort, which depends on:

- the simulations, and the distinct paths: a different final target adds no path;
- the distinct growth series and horizons, for each month; with the on-track rule of Part 52, each
  horizon has its own series;
- in the debt executor, the distinct interest rates of each horizon, for each month, kept as
  floats;
- the federal funds schedule of each horizon, for each month, in any study that asks for it;
- with monthly values, from 2.3 to 3.1 KB for each month of each path, much more than the rest.

The result has a 10 % margin. `plan_workers` keeps the default batch if one worker with it fits in
the limit, and otherwise takes the largest batch that fits. The caller gives the limit and also
limits the workers to its processors, because Core does not inspect the computer.

**Why:** The bytes for each simulation go from about 2 KB to 16 KB between the shipped studies, so one average is
useless. An estimate that is too low stops a worker that has a hard limit, and one that is too high
only uses fewer workers, so every doubt is resolved upwards. One of them is the fixed part: the kernel
and the file system decide how much of the libraries stays resident. `libllvmlite.so` takes 70 MiB on
the owner's computer and 108 on those of GitHub, and the rest of the process takes the same on both. The
fixed part covers the higher one. Measured on 2027-01-01 on the owner's computer with
`tools/measure_memory.py`, which always starts without compiled kernels, as MiB estimated and measured,
and the error:

| Study | Default batch | | Whole study | | Monthly values, 500 simulations | |
|---|---|---|---|---|---|---|
| Part 1 grid | 272 / 214 | +28 % | 1,033 / 914 | +13 % | 929 / 719 | +29 % |
| Part 2 | 259 / 178 | +45 % | 1,732 / 630 | +175 % | 458 / 351 | +31 % |
| Part 3 | 285 / 218 | +31 % | 1,157 / 939 | +23 % | 717 / 554 | +30 % |
| Part 19 | 375 / 269 | +39 % | 1,384 / 916 | +51 % | 597 / 458 | +30 % |
| Part 20 | 341 / 270 | +26 % | 1,958 / 1,769 | +11 % | 1,121 / 870 | +29 % |
| Part 42 | 278 / 217 | +28 % | 492 / 419 | +17 % | 678 / 521 | +30 % |
| Part 49 | 303 / 234 | +29 % | 303 / 235 | +29 % | 825 / 647 | +28 % |
| Part 52 | 377 / 300 | +26 % | 377 / 299 | +26 % | 674 / 543 | +24 % |

Parts 2, 3, and 19 have several final targets, which share one simulation (D009). The estimate still counts one for
each target, so it is higher there; their batches already fit, and the costs were not fitted again.

The studies with the data of each article's date differ by less than 1 % from these, except that of Part
42, which has fewer cohorts: 445 / 371 whole.

**Consequence:** The first run of an installation compiles the kernels, which takes about 10 MiB, and 60
with glidepaths. The estimate always includes it, so it is higher than needed in later runs, most of all
for Parts 19 and 20. A worker that runs many batches needs no more than for one, but a process that keeps
the outcomes of many batches needs memory for them that the estimate does not count. A change in an
executor or in the Python or Numba version can change the costs: run the tool again. The estimate needs
an open study, because the number of cohorts depends on the data. The percentile search of the articles
has no study definition, and so no estimate.

**Alternatives rejected:** Measuring a small batch of each study before running it, because it takes
seconds and the fixed part hides the rest.

---

## D047. One Success Grid for Parts 1, 2, and 3

**Decision:** `ern_success_grid_2016.yaml` holds every success rate of the three articles: 21 equity
shares, 9 rates, 4 horizons, 5 targets, and 1,739 cohorts, which is 6,573,420 simulations. It uses the
data and the future returns of Part 1. The CAPE groups of Part 3 are applied to its results. The
separate studies stay, and so do the withdrawal rate of each cohort, the constant return of Part 2, and
its updated table, which uses other data.

**Why:** One run answers for the three articles and also gives the cells that none of them has. It
equals the separate studies in every common cell and cohort. Measured on 2027-01-01, in batches of
22,680 simulations:

| Run | Simulations | Processor time | Time with 4 workers | Peak of a worker |
|---|---:|---:|---:|---:|
| Success grid | 6,573,420 | 81 s | 21 s | 182 MiB, estimated 261 |
| The three separate studies | 1,387,722 | 47 s | 14 s | 220 MiB |

**Consequence:** The cells that no separate study has, 3,112 of 3,780, have no other check.
The grid does not replace a separate study to save time: for the cells of the articles
alone, the three studies take about 60 % of the time. Whole, it would need about 12 GiB, so it
runs in [batches](#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations). The outcomes of all
the simulations do not fit in most computers either, so each worker must return only what its reader
needs, such as the successes.

**Alternatives rejected:** The same for Parts 19 and 20. They share only 24 of their 205 paths of one
strategy and rate, and a grid of all their strategies and rates needs 265.

---

## D048. One Rate for Every Cohort Is a Study

**Decision:** The highest withdrawal rate that a share of all the cohorts survives is read from a study
with a grid of rates, by `highest_withdrawal_rates`. It is the highest tested rate for which it and every
lower one reach the target. When a client asks for a search, `fbf-api` gives the study the rates from
0 to 10 % in steps of 0.001.

**Why:** Each attempt of a search needs every cohort, so it cannot be split by cohorts. The study can, and
it has a definition, a memory estimate, and batches, which a search has not. One study answers every target
and also gives the whole curve. Compared on 2026-12-29 with a binary search, in one process, for depletion and
preservation, with targets of 95 % and 100 %, the rates of the 11 cases differ by less than the precision:

| Portfolio, horizon, step | Simulations | Study | One search |
|---|---:|---:|---:|
| 75 %, 30 years, 0.001 | 211,999 | 16 s | 15 s |
| 50 %, 60 years, 0.001 | 175,639 | 14 s | 21 s |
| 75 %, 30 years, 0.0001 | 2,101,099 | 147 s | 19 s |

**Consequence:** The rate is a multiple of the step, such as 0.043 instead of 0.042969. The best rate and
borrowed share of one cohort of Part 52 are also read from a study, with a grid of both. The percentile search of
Parts 19 and 20, which finds a rate for each cohort, is another.

**Alternatives rejected:** A definition, an estimate, and results only for searches. A second study with
steps of 0.0001 around the answer: the owner decided that 0.001 is enough.

---

## D049. Research Data Lives in Its Own Repository

**Decision:** Third-party research data lives in the public `fbf-data`
repository, with versions published as tags. Core pins the required tag in
`data/VERSION` and every file hash in `data/SHA256SUMS`; the data keeps the
same relative paths in both repositories. Project-generated data and values
published in articles stay in Core because they are expected values of its
tests and change with the code.

**Why:** A pinned public source makes the research data available to every
contributor while keeping source files and project outputs distinct.

**Alternatives rejected:** A private repository would require a secret in
every CI job and prevent other contributors from running tests, while the
research files already exist in public history. A Git submodule would require
every consumer to initialize it and cannot provide the current paths in two
directories. Always using the latest version would let expected values drift
away from the code.

**Limit:** Core's Git history retains the earlier copies of the research data.

---

## D050. Two Percentile Rules: One for Studies, One to Compare with the Articles

**Decision:** The percentile of a study is the largest withdrawal rate that fails in at most that share of the cohorts.
`highest_withdrawal_rates` gives it from a grid of rates, for a target of one minus that share, and `percentile_swrs`,
in `tests/support/ern/`, from the rates of the percentile search of the articles. The interpolated percentile of the
articles is only in `tools/ern/compare_published_tables.py`, which compares with their tables.

**Why:** The purpose of the project is what its engine can do, not to copy the articles; their studies are its natural
end-to-end tests. The rule of the studies answers the question of a user, and its limit on failures is exact for the
historical cohorts. An interpolated rate can fail in one cohort more. The
[published percentiles](ERN_METHODOLOGY.md#parts-19-and-20-with-article-data) still need the other rule. The two differ
by at most 0.058 points in Parts 19 and 20.

**Alternatives rejected:** Interpolate in the studies, which loses the limit. An option in the engine to choose the rule,
which no study needs.

## D051. Loans to Invest

**Decision:** A study declares the money that it borrows to invest in a list, `loans`. The list is the permission: the
weights must add up to 100% plus the loans, and without loans to 100%.

- A loan is taken at the start and is not adjusted to keep the leverage constant. The assets are rebalanced among
  themselves.
- Its repayment is `at_end`, where the interest is added to the debt, or `instalments`, a constant payment each month
  that the portfolio pays. A forced sale repays part of the debt and lowers the later instalments.
- Its LTV counts only that loan, because its lender sees only its own debt. A forced sale repays that loan and not the
  others. The two settings of [D023](#maximum-ltv-and-debt-failure) have no default here: the study must give them.
- At the end, a portfolio that does not cover the debts is a failure, `debt_not_covered`. If it does,
  `final_value_target` is compared with the net worth, the portfolio minus all debts, also with a loan for spending.
- `final_wealth` is the net worth in a study with loans to invest. With a loan for spending it is the portfolio, as
  the articles publish it.
- These loans are only for a constant allocation with withdrawals at a fixed real rate, and not with a loan for spending.

**Why:** 150% of equity is a valid study: 100% of own money and 50% borrowed. The bond weight is `1 - equity`, so
without a loan it would hold -50% of bonds: a loan at the return of the bond, without its own interest or LTV.

**Consequence:** A study definition with loans, or with `debt.ltv_is_failure: false`, has `format_version` 2, or 3 if the
rate of a loan is [variable](#d052-loans-with-a-variable-rate). Any other one has version 1, so its hash does not depend
on these settings. The property bought with a mortgage is not in the portfolio: the study models a mortgage whose money
is invested.

## D052. Loans with a Variable Rate

**Decision:** A loan can have a `variable_rate` instead of a fixed `interest_rate`: a reference rate plus a spread above
-100%. The spread may be negative. The loans to invest and the loan for spending use the same format; only the loan
for spending also accepts `inflation_adjustment`.

- The study names the reference, and there is no default. `federal_funds` is the only one with data; another one needs
  its file.
- The interest of a month uses the rate published in the month before it, as Part 52 does. The debt is converted to real
  money as with a fixed nominal rate, so `interest_rate_is_real` is refused.
- If the reference plus the spread is below 0, that rate is applied as it is and the debt goes down; there is no floor.
  With `inflation_adjustment`, the rate of the loan for spending is `max(0, reference - inflation_adjustment) + spread`.
- Without instalments, the rate changes each month. With instalments, the study says every how many months the loan is
  reviewed, `review_months`. A review takes the last published rate and calculates the instalment again over the months
  that are left. Between reviews, both stay the same, except that a forced sale lowers the instalment.
- `dataset.projection.ffr` decides the rate of the months after the last observation.

**Why:** Many real loans charge a risk-free rate plus a spread, and which rate that is changes the result. Their lenders
review the instalment every so often, not each month. Some charge less than the reference, and the result must follow the
contract that the study states. A spread of -100 % or less is a mistake, such as -5 for -5 %.

**Consequence:** A study definition with a variable loan to invest has `format_version` 3. The loan for spending keeps the
same definition: its field, `ffr_spread`, already names the reference.

**Limit:** Before July 1954, `ffr.csv` is not the federal funds rate but a short-term yield whose source is not documented.

## D053. Separate Engines, One Package

**Decision:** One kernel, `_simulate_spending`, runs every study whose portfolio pays for spending, with or without a
loan. The engine for loans to invest does not replace it. The code that only checks the articles is not part of the
package: it is test support, in `tests/support/ern/`.

**Why:** All the studies that spend repeat the same month, and one kernel has the rule of the maximum LTV and of failure
once. An option that a study does not use is `None`, and Numba leaves its code out. What is left is the start of the
call, of about 0.03 microseconds for each argument. The engine for loans takes all the debt at the start and invests it.
It has no monthly draw, no borrowing during a fall, no repayment at a peak, no on-track rule, and no weights that drift,
and its final wealth is the net worth (D051). Adding them would join two models, not remove one. Only tests and tools
use the code of the articles, so the package does not have it, and another package for it would add work and remove nothing.

**Alternatives rejected:**

- Default values in the kernel: Numba takes about 80 microseconds more to start a call that omits an argument.
- One argument for each value, instead of tuples: with 25 arguments, Part 42 took 2 to 3 % longer. Named tuples or passing
  the arguments by name: each adds 0.3 to 0.8 microseconds to a call. A call with a tuple failed once, on 2027-01-01, with
  `SystemError: tupleobject.c: bad argument to internal function` (Python 3.14.10, Numba 0.68.1), and never again in 68 million
  calls. It stops the run and gives no wrong figure, so the tuples stay. If it returns, pass the values separately or as
  arrays, whatever it costs: correctness goes before speed.
- One function for the forced sale of both kernels, or calculating the withdrawal of Part 49 from its whole spending:
  the order of the operations changes the last digits.
- Splitting `study/configuration.py` and `_encode` for their size. They are one sequence of sections or cases,
  without a defect that the split would prevent.

---

## D054. What Stays Repeated

**Decision:** This code is similar, or looks unused, and stays as it is:

- **The HTTP clients of `fbf-cli` and `fbf-ui`,** with their types and their readers of settings. Joining them would save about 250
  lines, and needs one more package with its own version. Their errors, retries, and checks of the address differ.
- **The recurrences of `tools/ern/compare_published_tables.py` and `swr_grid_oracle.py`.** They check the engine, so they must not use it.
- **The amount of a fixed withdrawal, for loans and for the generic kernel.** `own * rate * 12 / 12` and `base * rate` differ in the
  last digit.
- **`_simulate_loans` and `_portfolio_after_forced_sales`,** next to `_simulate_spending` and `_sell_to_ltv_limit`,
  for the reasons of [D053](#d053-separate-engines-one-package).
- **The percentile search of the articles (`run_percentile_search`, in `tests/support/ern/`),** next to
  `highest_withdrawal_rates`. It finds the largest rate of each cohort to 0.001 points. Through `open_study`, a grid
  with that step takes about a minute for each strategy and 0.5 points of rates, and the whole check of the 45
  strategies of Part 19 takes under three minutes.
- **A CAPE of exactly 20,** which is high in Part 3 and low in Part 20, because the articles define it so.
- **The policies with equal constructors** (`FixedReal`, `Constant`, and `Part49`). Their type chooses how the study runs.

**Why:** A review of every module of the four packages, on 2026-12-31, found them. In each one, the copies change for different
reasons, or joining them changes a result.

---

## D055. One Package: the Service and Its Engine

**Decision:** This repository has one package, `fbf-core`: the service `fbf-api`, in `fbf.api`, and its engine, in
`fbf.core`. They share the environment, the gate, and the documents. `fbf-cli` and `fbf-ui` send the studies to the service
over HTTP ([D069](#d069-the-service-reads-the-studies)), and nothing else uses the engine. The engine never imports the
service, and the service uses only the public API of the engine. Contract tests check both.

**Why:** A client with its own engine could read a study differently from the one that runs it, and had to install NumPy
and Numba without using them. With one user, a change of the engine and its effect on the service are one commit, tested
together. The import rules keep the engine testable alone, without a database, and one package needs no second
environment, version, or set of documents.

**Alternatives rejected:**

- Two packages, for whoever uses the engine as a library. Nobody does.
- One namespace for both. It would break the rule that keeps SQL and HTTP out of the calculations, and would rename every import
  without changing anything else.

**Consequence:** Installing the engine also installs FastAPI and a PostgreSQL driver, and the whole gate needs Docker. The tests
outside `tests/api/` do not.

---

## D056. PostgreSQL for the Data and the Queue

**Decision:** PostgreSQL holds the studies, the runs, the queue of batches, and the results. Only
`fbf-api` uses it. The code uses SQL through `psycopg`, without an ORM. `compose.yaml` fixes its version.

**Why:** Several workers take batches and write at once, and a batch and its state must be saved in one
transaction. Progress is a few writes for each batch, which the database can hold.

**Alternatives rejected:** SQLite, because it allows one writer at a time. DuckDB and Parquet, because
they do not suit a queue or frequent small writes. Redis and Airflow, because they add services that
this volume does not need.

**Consequence:** A PostgreSQL server must be running, also for the tests, which start an empty one and
remove it.

---

## D057. Store Outcomes and Calculate Trajectories

**Decision:** Each simulation is one row with its outcome. Monthly values are calculated when somebody
asks, for one configuration and a limited number of cohorts, and only if their outcomes are equal to
those stored.

**Why:** What took space was what was stored, not the engine: 415 KB for each simulation of 30 years with
its monthly values, or about 195 GB for the grid of 313,020 simulations. With this decision, that grid takes
37 MB: 23 MB of rows and 14 MB of their index. With 8 workers it is run and stored in 3.7 seconds (measured
on 2026-12-29).

A row holds the internal number of its run, and the indexes of its configuration and its cohort, which are
the only key. The run holds what is equal in all its rows, such as the currency.

The database calculates the figures of each configuration from those rows, and saves them when the run is
completed. The means are exact sums divided once, to 28 digits, so they equal those that a client calculates from
the simulations. For the 6,573,420 simulations of the largest study, calculating them takes 6 seconds, and reading
them 0.04. They need 600 kB, next to 759 MB in all (measured on 2026-12-31, with the database on disk). Adding the
drawdowns as floating point would save 1.2 seconds, but their last digits would depend on the order of the rows.

The last worker saves them just after it completes the run, in another transaction. In the same one, it would keep
the run locked for those seconds, which stops the supervisor and a cancellation, and an error would lose a
finished batch. If that worker dies, the first reader saves them. A run that is not completed is always calculated.

A run that has ended can be deleted, which takes 3 seconds for the largest one. PostgreSQL uses the space again for
other runs. A vacuum gives back to the disk only the empty end of the table, and nothing of the index. The deletion locks the run, so the supervisor waits for it if a worker of that run
has just ended. A client that lists the runs gets a 404 if the last one of its page is deleted, and starts again. The
study stays, because another run may share it.

**Alternatives rejected** (measured on 2026-12-31 with 400,000 simulations): binary `COPY` saves less than 0.5 %
of the time of a run. `double precision` for the wealth saves 7 % of the space, and the sums would not be exact.
The primary key stays, although the token already stops a batch from being saved twice: its index serves the pages
of the outcomes, and it is a second guard.

A run stores the version of Core that it was created with, and no other version runs its batches or its trajectories. It
also stores a hash of the source files of Core, and a worker with other code runs none of its batches: during development the
version is always `0.1.0.dev0`, and a run would mix the results of two codes. Each process calculates the hash when it starts, in
about 3 ms. Trajectories do not need the same code, because their outcomes are compared with the stored ones.

**Consequence:** After a change of data or of Core, the trajectories of an old run may be refused. Run the
study again. Any change in a source file of Core, even in a comment, stops the unfinished runs, and a server that was running
during the change must be restarted, or its new runs fail too. A run saved without the hash cannot be continued,
and, if its study does not read the federal funds rate, its data hash followed another rule and its trajectories are refused.

---

## D058. One Supervisor, and Workers for One Run

**Decision:** One permanent supervisor starts the workers. A worker is a process that runs many batches
of a single run and ends when none is left. Runs are served in order of arrival: a later run gets
workers only when the earlier ones that are not paused have no batch waiting. The number of workers follows from the memory
estimate of the run, the memory limit of the service, and the cores (D066).

Each worker has a hard memory limit, which is its estimate, applied to its private memory with
`RLIMIT_DATA`. It runs with one thread. An allocation over the limit fails, and the run fails saying that
the worker ran out of memory.

**Why:** A process keeps memory after it runs a study, so a worker shared by different runs would need the
limit of the largest one, and idle workers would hold about 160 MB each. A new worker costs about 0.35
seconds, once for each run. With a single supervisor, a batch is interrupted if its worker is not one of
those that this supervisor has alive, so it returns it to the queue without waiting for a timeout. It
looks for them at its start and in each round.

A worker also shows about 120 MiB of resident file pages, almost all of them libraries. All the workers
share them and Linux can discard them, so they are not part of the limit. The estimate of Core includes
them, which leaves a margin. In MiB, the largest of all the workers of each study, which ran up to 40
batches, and started without the compiled kernels (2026-12-29):

| Study | Estimate and limit | `VmData`, which is limited | Peak resident, with files |
|---|---:|---:|---:|
| `ern_grid` | 272 | 182 | 250 |
| `ern_part2` | 259 | 172 | 231 |
| `ern_part3_replication` | 285 | 192 | 255 |
| `ern_part19` | 375 | 257 | 331 |
| `ern_part20` | 341 | 157 | 253 |
| `ern_part42` | 278 | 166 | 247 |
| `ern_part49` | 303 | 210 | 273 |
| `ern_part52` | 377 | 243 | 343 |
| `ern_success_grid_2016` | 261 | 167 | 236 |

With the default threads, `VmData` is about 550 MiB larger on a computer with 16 processors, because each
thread reserves memory that it does not use. This is why a worker has one thread.

**Limits:** Nothing starts the supervisor again if it dies. `/health` says that there is none, no result is lost, and the
next start continues the runs. A
worker that hangs keeps its run active until somebody cancels it.

**Alternatives rejected:** Permanent workers shared by all runs, for the reason above. A time limit for a batch,
because no batch is known to hang, and a wrong limit would stop a correct one. Leases with a
heartbeat, which are needed only with several supervisors. For the memory limit: polling the resident
memory, which counts the shared files, that are not memory of the worker, and would miss a peak between
two polls. A cgroup through `systemd-run --user`, which needs a user session of systemd, and kills the worker
without a message.

---

## D059. Pause, Cancel, and Resume

**Decision:** Pausing lets the running batches end and starts no more. Cancelling is final. A run can be
resumed when it is paused or failed.

**Why:** Stopping for a while and giving up are different requests, and `cancelled` would mean nothing if
the run could continue.

---

## D060. Only This Computer

**Decision:** The server listens only on the loopback address, with no setting to change it, and has no
authentication. It refuses a request whose `Host` is not local, a change whose `Origin` is not local,
and a study that is not sent as `application/json`.

**Why:** Without authentication, another computer must not reach it. A web page open in the browser of the
same computer could, and those checks stop it.

---

## D061. A Rate Search Is a Study

**Decision:** To search for a withdrawal rate, the study runs a grid of rates, from 0 to 10 % in
steps of 0.001. A client asks for the grid with `search_rates` in `POST /definitions`, and sends the definition that it
gets. When the run is completed, `/runs/{uuid}/highest-rates` gives the highest rate for which it and
every lower one reach a target. Core calculates it, and D048 has the reasons and the measurements.

**Why:** A study already has a definition, an estimate, a queue, pause, and resume. One run answers any target.

**Alternative rejected:** A new kind of run, with its own definition, tables, and results.

---

## D062. At Most 10,000 Configurations

**Decision:** A study with more configurations than `max_configurations` is refused with 422 by `/estimates` and `/runs`,
before they are built. `/definitions` only counts them. The default is 10,000, which the owner chose. A configuration is one combination of the parameters;
cohorts and simulations are not limited. Core also limits the size of the texts in a configuration. A run that was accepted is not checked again.

**Why:** Core builds every configuration to open a study, so a mistake could use all the memory: 11 million,
from a definition of 54 KB, need more than 3 GiB. The largest article study has 3,780. A search for a rate has
101 for each combination of its other parameters.

**Consequence:** A larger study needs a higher limit. Measured on 2027-01-01, opening one of 252,000 takes
about 500 MiB. With 1,739 cohorts, each 10,000 configurations also take about 2 GB in the database (D057).

---

## D063. Settings in One File

**Decision:** `fbf-api.toml` holds every setting except the database URL, which is only in the environment. An
unknown name in the file is an error.

**Why:** The owner wants the limits in one clear place. The URL holds the password, which must not be in a
file that Git keeps. A wrong name would otherwise leave a default in use without saying so.

**Alternative rejected:** Environment variables for the other settings too, because two places for the same
value need an order between them.

---

## D064. The Directory of the Database

**Decision:** PostgreSQL keeps its data in a volume of Docker, unless `.env` sets a directory and adds `compose.directory.yaml`.
PostgreSQL does not start if that directory is missing. There is no backup: the data is public, and the studies can be run
again.

**Why:** The owner prefers the SATA SSD of the computer to its NVMe, which showed errors in the kernel log and high
temperatures. The cost is small. The largest study, of 6,573,420 simulations, was run twice on each disk with 8 workers, on
2026-12-31, from sending it until it was completed:

| | NVMe | SATA SSD |
|---|---:|---:|
| Time of the run | 42.6 and 42.1 s | 43.5 and 42.9 s |
| Waiting for the disk, added over all the workers | 1.5 and 1.5 s | 3.7 and 3.2 s |

**Limit:** The directory must be inside the disk, not its mount point ([README](../README.md#database)).

**Alternatives rejected:** The short form of a volume in `compose.yaml`, with one setting, because Docker then creates a
missing directory: without the disk mounted, it would start an empty database on another one. The option that prevents it, in
`compose.yaml` itself, makes Compose print a warning for whoever uses the volume.

---

## D065. Only PostgreSQL in Docker

**Decision:** The server, the supervisor, and the clients run directly on the computer. The engine is part of them, and has no image.

**Why:** In a container, the same studies took 9 to 18 % longer, with equal results. Measured on 2026-12-31 with the same versions of
Python and of the packages, and the database outside both. Seconds, mean of two runs, except the largest study with one worker, run once:

| Study | Workers | Computer | Container | Processors in use | Memory of the workers and the supervisor, MiB |
|---|---:|---:|---:|---:|---:|
| `ern_grid`, 313,020 simulations | 1 | 20.6 | 24.0 | 0.96 and 0.96 | 174 and 171 |
| | 16 | 4.1 | 4.5 | 12.8 and 13.0 | 1,847 and 1,806 |
| `ern_success_grid_2016`, 6,573,420 simulations | 1 | 272.4 | 315.2 | 0.96 and 0.97 | 169 and 166 |
| | 8 | 43.3 | 49.5 | 7.4 and 7.5 | 964 and 939 |
| | 16 | 42.3 | 47.5 | 13.6 and 13.8 | 1,860 and 1,790 |

With 8 workers, `ern_grid` took 3.8 and 4.4 seconds, once each. Compiling the kernels on the first run adds about half a second in both.

The container does not lose processors. The cause is its Python: that of the official image is built for any x86-64 processor, and
that of the system for x86-64-v3. The Python of the system inside a container is as fast as outside it, and that of the image takes 19 %
longer for one batch. Turning off the filter of system calls changes nothing.

**If this changes,** the image needs these:

- `cpuset`, not `--cpus`. With `--cpus 4`, the service still counts the 8 cores of the computer, and would start 8 workers.
- `memory_limit_mb` in its settings: the default is half of the memory of the computer, not of the limit of the container.
- `network_mode: host`, because the server listens only on 127.0.0.1 (D060).
- `NUMBA_CACHE_DIR` in a volume, and a base image of Debian, because Numba has no packages for Alpine.

The supervisor works as process 1, and ends in less than half a second with `docker stop`.

---

## D066. One Worker for Each Core

**Decision:** By default, the service starts at most one worker for each core that the process may use, even if a core has two threads.
Without the topology of the processor in `/sys`, it counts threads. `max_workers` sets another number.

**Why:** On 8 cores with two threads each, more than 8 workers save at most 1 second in the largest study, and nothing in the
other. Fewer are clearly slower. Measured on 2027-01-01, mean of two runs, with equal results in all of them:

| Workers | `ern_grid`, 313,020 simulations | `ern_success_grid_2016`, 6,573,420 simulations | Memory of the workers and the supervisor in the second, MiB |
|---:|---:|---:|---:|
| 4 | 5.9 s | 26.0 s | 415 |
| 6 | 4.7 s | 18.6 s | 596 |
| 8 | 3.7 s | 15.8 s | 780 |
| 10 | 4.0 s | 14.9 s | 954 |
| 12 | 4.1 s | 14.8 s | 1,134 |
| 16 | 3.9 s | 15.8 s | 1,511 |

The processor is the limit, and not the disk. In the second study with 8 workers, they use 6.4 processors and PostgreSQL 1.4, so
the 8 cores are busy, and on average 0.1 connections wait for the disk. PostgreSQL uses 18 % of the processor time. With 16 workers, about two
connections at a time wait for its internal locks. The engine alone, in processes without the service, takes 10.9 seconds with 8 and 10.2 with 12 or 16.

**Alternative rejected:** 10 or 12 workers, 6 % faster in the largest study, with 22 or 45 % more memory, and 6 or 9 % slower in
`ern_grid`. They are numbers of this computer, and not a rule.

---

## D067. The Service Writes the CSV

**Decision:** `/runs/{uuid}/summary.csv` and `/runs/{uuid}/outcomes.csv` give a completed run as CSV, and the clients save
those bytes. The simulations are read a page at a time, from one snapshot, and sent in chunks. A body that cannot be sent
whole ends without its last chunk. At most 4 answers of `outcomes.csv` are sent at once by one server, and one more gets 503 with
`Retry-After`.

**Why:** With one writer, both clients give the same file. A run can have millions of simulations, which do not fit in
memory. The snapshot and its connection of the pool, of 10, are taken until the client has received the body, so without
a limit slow clients could leave none for the other requests. A run deleted while it is sent gives the whole file.

**Alternatives rejected:** A connection for each page, because the pages could then come from different states. A file in
the server that is downloaded when it is ready, because it would have to be kept and removed.

---

## D068. Groups by the Market at the Start

**Decision:** A run saves the CAPE and the distance from the peak of each cohort when it is created. A question
for its results or highest rates gives its own conditions on them, and the service calculates the figures of the
chosen cohorts from the outcomes, without saving them. A database without these columns is upgraded when it is opened.

**Why:** The limits belong to the question: a CAPE of exactly 20 is high in one article and low in another
(D054), so the service has no named groups. Upgrading a database only adds what it lacks, columns or a
table, and keeps the saved runs, which cost time to run again; those runs have no states, and answer only for all their cohorts. There
are too many possible groups to save them all, and one takes seconds at most: on 2027-01-01, with 6,573,420
simulations, 1.6 s for 416 cohorts and 6.2 s for all 1,739, with the database in memory. Comparisons are of
`Decimal`, in the service, so a value at a limit is not moved by `float`.

**Alternatives rejected:** Named groups, and saving the figures of each group. Calculating the states when a
group is asked, which needs the data and the version of Core with which the run was created.

---

## D069. The Service Reads the Studies

**Decision:** The clients do not interpret studies. They turn a study file into JSON and send it to
`POST /definitions`, which gives back the definition that `/estimates` and `/runs` take, and the study as
Core understood it. `GET /runs/{uuid}/study` gives the study of a run. The decimal settings of Core are
texts in these answers, as money is in the others ([README](../README.md#studies)). Only the service has the list
of the rates of a search ([D061](#d061-a-rate-search-is-a-study)).

**Why:** A client with its own Core could read a study differently from the Core that runs it, and had to
install NumPy and Numba, which it did not use. A client needs what Core understood before it runs
anything, to show, edit, and export a study.

**Alternative rejected:** `/runs` and `/estimates` taking a study or a definition. Their body is the
definition text as it is, and the hash of its canonical form identifies the study; two kinds of body would
need a rule to tell them apart, and a client would still need another route to read a study without running it.

**Consequences:** Loading a study needs the service running, but neither its database nor its data.

**Tests:** `tests/integration/test_definitions.py`.

---

## D070. A Study Can Bring Its Data

**Decision:** `dataset.files` of a study names its own files for `equity`, `bonds`, `cpi`, `cape`, or `ffr`. Each one
replaces the whole series, and what the study does not name comes from the current data. A study file has paths; the
client sends the files to `POST /files` and writes their SHA-256 in their place, so a definition has only hashes. The
service keeps the files in PostgreSQL and never deletes them.

When a study replaces the CPI, the real returns that it does not bring are deflated again with the new CPI. Those that it
brings are used as they are ([rules](../DATASETS.md#data-that-a-study-brings)).

**Why:** A study of the past needs the data that existed then, and later revisions change results. With the hashes in the
definition and in the data hash, two runs with other data never look equal. The stored returns are already real,
and the engine reads the CPI only for the nominal index of active glidepaths and for loans, so without deflating again a new CPI
would change almost nothing. The files are in the database because a run must be resumed, and its study exported, in
a computer that no longer has the original files.

**Alternatives rejected:** A named set of data for each date, chosen by the study: each new one would need a change of the
engine or its data directory. Files that replace only some months, because where two sources join is a decision of whoever prepares the data.
Deleting a file with its last run: files are small and shared, and a study that was just sent may be about to use one.

**Consequences:** Only a definition with files has format version 4, so the other studies keep their hashes. A change in the
data directory still changes the data hash of a study with files, if only in a series that it does not read (D001): its results are
the same, but an unfinished run fails and must be sent again. The federal funds rate is the exception (D001).

**Tests:** `tests/integration/test_article_data_studies.py` and `tests/api/integration/test_data_files.py`.
