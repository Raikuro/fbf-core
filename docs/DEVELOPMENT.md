# Development, Extraction, and Validation

This document lists the supported contributor workflow. Methodology, published
anchors, and acceptance categories are in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md). Dataset identity and frozen
artifacts are in [`DATASETS.md`](../DATASETS.md).

---

## 1. Environment

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

To refresh an existing environment from the declared development dependencies,
including unpinned tools such as Numba:

```bash
pip install --upgrade --upgrade-strategy eager -e ".[dev]"
```

The repository uses Python `>= 3.13`, `ruff`, `mypy --strict`, and `pytest`.

---

## 2. Quality Gate

Run from a clean checkout before committing:

```bash
.venv/bin/ruff check .
.venv/bin/mypy --strict .
.venv/bin/pytest -p no:cacheprovider
.venv/bin/pytest tests/contract/ -p no:cacheprovider
```

Heavyweight ERN replication and research-validation workloads are skipped by
default. Do not enable them as part of routine changes.

---

## 3. Canonical Extraction

### Market, CPI, and CAPE

`tools/ern/extract_workbook_returns.py` verifies the authorized workbook hash,
reads cached values only, and writes the canonical CSVs plus provenance:

```bash
.venv/bin/python tools/ern/extract_workbook_returns.py \
  --workbook /path/to/SWR_Toolbox_v2.0.xlsx \
  --output-dir /tmp/ern-canonical-review
```

The default output is a gitignored review bundle under
`data/outputs/ern-extraction/`. After review and explicit authorization, place
the five canonical CSVs and their sidecars in `data/inputs/ern/`, auxiliary
nominal inputs in `data/inputs/ern/extraction/`, and fixture/oracle files in
`tests/fixtures/ern/`. Do not overwrite datasets as part of routine
development.

### Historical FFR

`tools/ern/extract_ffr_from_workbook.py` extracts the workbook-native
historical segment and appends the frozen FRED extension:

```bash
.venv/bin/python tools/ern/extract_ffr_from_workbook.py \
  --workbook /path/to/Timing-Leverage-Calc.xlsx
```

`data/inputs/ern/ffr.csv` is frozen. Do not regenerate it without explicit
authorization.

### Part 52 workbook Solver specification and evidence

`tools/ern/extract_part52_solver_spec.py` extracts the recovered Solver
configuration, active cached workbook trajectory, 1929 cohort input,
case-study trajectories, cached scenario blocks, historical Store Results
summaries, and workbook evidence manifest into test fixtures:

```bash
.venv/bin/python tools/ern/extract_part52_solver_spec.py \
  --workbook /path/to/Timing-Leverage-Calc.xlsx
```

`--validate-only` validates the committed specification, trajectory, 1929
cohort input and provenance, case-study trajectory fixtures, and workbook
evidence manifest without writing, but it still requires `--workbook`; it does
not make the operation independent of the original workbook. See
[section 7](#7-part-52-solver-reproduction) for both the fixture-based
reproduction procedure and the workbook-dependent validation procedure.

This tool is test-evidence extraction; it is not part of the production runtime.
Numeric values are preserved as binary doubles but serialized through Python's
shortest round-trip float representation, so some cells may differ textually
from the workbook's cached strings without changing their numeric values. Raw
XML cached text is also retained in the evidence manifest for scenario cells.
Legitimate GRG research metadata that cannot be derived from the workbook is
preserved separately in
`tests/fixtures/ern/part52_solver_grg_research_metadata.json`; it is not part of
the generated specification.

---

## 4. Derived Artifacts

### Cohort manifest

`tools/ern/build_cohort_manifest.py` builds the runtime effective Part 3/19/20
manifest from canonical historical CAPE, market, and CPI artifacts. It requires
workbook provenance and uses the same preparation pipeline as production. The
manifest is projection-dependent and must not be committed; `--output` is for
temporary inspection only:

```bash
.venv/bin/python tools/ern/build_cohort_manifest.py \
  --data-dir /tmp/ern-canonical-review \
  --output /tmp/ern-canonical-review/effective_manifest.json
```

### Workbook conformance oracle

`tools/ern/workbook_oracle.py` regenerates the workbook-derived conformance
matrix from `workbook_returns.csv` in `tests/fixtures/ern/`:

```bash
.venv/bin/python tools/ern/workbook_oracle.py
.venv/bin/python tools/ern/workbook_oracle.py --validate
```

### Experiment E on-demand verification workbook

`tools/ern/build_part20_experiment_e_workbook.py` generates the transient
formula-driven Experiment E verification workbook and provenance manifest under
the ignored default location `build/ern/part20_experiment_e/`. It uses openpyxl
(development dependency) and needs no spreadsheet application: formulas are
calculated when the workbook is opened. The
workbook is not a repository deliverable and is not required for normal project
operation; explicit `--output`/`--workbook` and `--manifest` paths remain
supported. Do not modify the original SWR Toolbox or Timing workbooks:

```bash
.venv/bin/python tools/ern/build_part20_experiment_e_workbook.py
.venv/bin/python tools/ern/validate_part20_experiment_e_workbook.py
```

The workbook test suite generates its own temporary workbook and manifest under
`tmp_path_factory` instead of reading a repository artifact:

```bash
.venv/bin/pytest -p no:cacheprovider tests/unit/scripts/test_part20_experiment_e_workbook.py
```

To check the calculated values too, open the workbook in a spreadsheet
application, save a copy, and pass it to the validator with `--recalculated`.

See [`EXPERIMENT_E_WORKBOOK.md`](EXPERIMENT_E_WORKBOOK.md) for workbook
structure, shared-source provenance, and validation scope.

### Retired validation artifacts

The published-ERN p49 oracle and the production-derived Part 2 regression
fixture are retired and have been removed. Do not recreate either artifact or
reinstate a generator for them. See [`DATASETS.md`](../DATASETS.md) for frozen
and retired artifacts and [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) for the
historical T+1/multiplicative-fee distinction.

---

## 5. Functional Validation

Functional scenarios are defined as YAML studies in `examples/studies/` and
`tests/fixtures/` when stored as files, or built directly as
`StudyConfiguration` objects in test code. They are executed through the public
application boundary (`fbf.core.application.run_study`) or the `sim-retire`
CLI, never through private simulation functions.

The `sim-retire` console script is provided by the sibling `fbf-cli`
repository, not by `fbf-core` itself; binary resolution (via `SIM_RETIRE_BIN`,
the interpreter directory, a sibling `fbf-cli/.venv/bin/sim-retire`, or `PATH`)
depends on that repository being present. `fbf-core` does not contain or
independently guarantee `sim-retire` behavior. CLI-binary use is confined to
the `tests/functional/` suite (see `tests/functional/cli_harness.py`).

```bash
# Fast functional/supporting tests
.venv/bin/pytest tests/functional/ -p no:cacheprovider

# Full canonical and research validation (manual only)
RUN_ERN_E2E=1 .venv/bin/pytest tests/functional/ -v

```

`RUN_ERN_E2E=1` is the only gate for heavyweight ERN workloads.

Expected results are either published anchors, structural invariants, or
canonical regression results. See
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#3-acceptance-categories) before
changing any expected value.

---

## 6. Canonical Data Replacement Order

Only after explicit authorization:

1. Extract to a temporary directory and review CSV/provenance output.
2. Build the runtime effective manifest to a temporary path and review it.
3. Replace only approved artifacts. Do not delete legacy/research artifacts.
4. Re-derive structural populations and review published-anchor differences.
   Part 49.1 uses hardcoded analytical inputs with no canonical dataset
   dependency, so the current design requires no canonical-regeneration
   recheck; a future change to its inputs or approved scope may justify
   reassessment.
5. Run focused unit, integration, contract, and functional tests.
6. Request authorization for final canonical E2E/research validation.
7. Record any acceptance exception rather than silently re-baselining anchors.

---

## 7. Part 52 Solver Reproduction

Two distinct procedures validate the Part 52 Solver reproduction:

1. **Fixture-based reproduction** runs from a clean checkout using committed
   fixtures and does not require the original workbook.
2. **Workbook-dependent extraction validation** checks the committed
   specification, trajectory, and workbook evidence fixtures against the
   original workbook and requires a local copy of that workbook.

Neither procedure changes production behaviour, canonical ERN anchors, fixture
classifications, or acceptance criteria. Neither proves global optimality or
replays Excel Solver/GRG iterations. Fixture-based and manual validation for
the Phase D2/B5 certified optimizer is documented separately below.

### Fixture-based reproduction

Prerequisites: the Python environment from [section 1](#1-environment) with the
declared development dependencies installed, including Numba for the
production-kernel comparison. No workbook, network access, or `data_dir` is
required.

Required committed fixtures:

- `tests/fixtures/ern/part52_solver_workbook_spec.json`
- `tests/fixtures/ern/part52_solver_workbook_1965_10.csv`
- `tests/fixtures/ern/part52_solver_workbook_1965_10.provenance.json`
- `tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08.provenance.json`
- `tests/fixtures/ern/part52_solver_workbook_1965_10_case_study.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08_case_study.csv`
- `tests/fixtures/ern/part52_solver_workbook_evidence.json`
- `tests/fixtures/ern/part52_solver_grg_research_metadata.json`

Run the five integration test modules from the repository root:

```bash
.venv/bin/pytest -p no:cacheprovider -q \
  tests/integration/ern/test_part52_workbook_formula_evaluator.py \
  tests/integration/ern/test_part52_workbook_optimizer.py \
  tests/integration/ern/test_part52_workbook_solver_reproduction.py \
  tests/integration/ern/test_part52_workbook_grg_replay.py \
  tests/integration/ern/test_part52_workbook_evidence_reproduction.py
```

Execution order does not matter because the modules do not share mutable state.
Recommended order is formula evaluator, optimizer, production-kernel comparison,
GRG replay, then workbook evidence reproduction.

Expected results and acceptance criteria:

- All tests pass. The independent formula evaluator reproduces the 361-row
  cached active workbook trajectory within its cash (`1e-6`), LTV (`1e-9`), and
  rate (`1e-12`) tolerances, and reproduces the active point's recorded
  constraint residuals without claiming strict feasibility.
- **Recorded workbook optimum** (source:
  `tests/integration/ern/test_part52_workbook_solver_reproduction.py`): WR
  `0.039083138465484564`, Borrow% `0.41077504950778576`, monthly consumption
  `3256.9282054570467`. This is the active workbook `Calc` point; it is not
  strictly feasible (terminal-net-worth shortfall `0.22429620166`,
  maximum-LTV excess `2.0153e-7`), and residuals are reported independently.
- **Strictly feasible scan-and-refine point** (source:
  `tests/functional/ern/test_part52_workbook_certified_adversarial_research.py`):
  WR `0.0390831346512`, Borrow% `0.4107749409173`. The monthly consumption for
  this point is not pinned in the cited test source and is not reproduced here
  as a confirmed constant; the two points are distinct and must not be treated
  as identical. Draw/repayment months are `125`/`47`.
- The production-kernel comparison reproduces the recorded optimum within `1e-6`
  for WR and Borrow%, matches `125` draw months and `47` repayment months, and
  validates fixture provenance, feasibility/leverage boundary transitions, and
  coarse-grid dominance.
- **GRG-style reproduction** (source: `tests/integration/ern/test_part52_workbook_grg_replay.py`):
  The deterministic GRG-style solver reproduces the recorded workbook optimum
  within WR `1e-06`, Borrow% `1e-06`, and monthly consumption `1e-03` from its
  default configuration and from materially different feasible starts
  (including zero, moderate, and high Borrow% away from the recorded point),
  returning a strictly feasible point and tracing every iteration for
  comparison with the original Solver run. The requested high start
  `(WR=0.05, Borrow%=0.8)` is infeasible and is explicitly repaired to
  `(0.03, 0.8)` before iteration 0; the high feasible-start case uses
  `(0.03, 0.8)`. KKT certification is separate from approximate activity and
  only `kkt_certified` sets `converged`; tests cover false-KKT improving
  directions, `active_tolerance` values `1e-6`, `1e-10`, and `1e-12`, normalized
  constraint scales, multiple/degenerate active gradients, curved-boundary
  restoration, and distinct restoration, line-search, minimum-step, budget,
  and infeasible-start failures. KKT certification additionally checks explicit
  variable bounds and complementary slackness, and uses stationarity/dual/
  complementarity tolerances independent of `active_tolerance` as specified in
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-52-grg-style-solver-reproduction).
  The scan-and-refine optimizer is algorithmically independent of the GRG
  solver but shares `part52_workbook_formula`; it is not an independently
  implemented mathematical model and no golden-section oracle exists. Additional
  GRG characterization tests record selected finite-difference step estimates,
  distinguish linear objective behavior from path-dependent piecewise-envelope
  constraint gradients, exercise `precision`/`min_step`/objective-floor/
  direction-floor and line-search-threshold interactions, cover restoration
  exact-feasibility rechecking and discrete solvency-branch recomputation, and
  pin the naturally occurring default `B25=4`/`M36=0,1` `restoration_failed`
  limitation. These selected values are point-specific deterministic checks,
  not universal step-size or branch guarantees. Exact
  Frontline Systems GRG iteration-by-iteration replay is not reproducible from
  available evidence (no iteration trail in the workbook, unknown starting
  point, proprietary algorithm internals) and is an accepted limitation.
- **Additional workbook evidence** (source:
  `tests/integration/ern/test_part52_workbook_evidence_reproduction.py`):
  The independent formula evaluator reproduces both recovered 361-row
  case-study trajectories (1929-08..1959-08 and 1965-10..1995-10) across the
  four rate assumptions within cash `1e-6` and LTV `1e-9` tolerances. It
  reproduces the supported formula rows (`10`, `12`, `13`, `14`, `15`, `16`,
  `17`, `18`, `26`, `27`, and `29` where present) of all 19 recovered scenario
  summaries (8 1965, 8 1929, 3 loan alternatives) at their recorded WR/Borrow%
  inputs within cash `1e-6`, rate `1e-12`, and LTV `1e-9` tolerances; row `27`
  is absent only where the workbook scenario cell is blank. Baseline SWR (`row
  10`) and real IRR (`row 18`) reproduce the workbook `Calc!B10` cumulative
  real-return and `Calc!B18` Excel `RATE` formulas. This is formula
  reproduction, not Solver optimization reproduction. The manifest also records
  four unnamed historical Store Results summary blocks (`Calc` rows `2:29`,
  26 columns) as `historical_cached_summary`, `unnamed`, `non_authoritative`,
  and `not_a_solver_target`: cached values/configuration, no summary-row
  formulas, no formula, defined-name, or chart references to summary cells,
  distinctness and no exact matches to named scenarios. Only `U` and `V` fully reproduce all
  available formula rows under the current evaluator; the other 24 columns
  reproduce some rows but diverge on others and remain cached evidence only.
  The manifest records scenario label columns and complete case-study formula
  provenance (1,444 formula cells per sheet through shared-formula masters and
  dependent ranges). Exact Frontline GRG iteration replay is not reproducible
  from available evidence, and no additional Solver target is evidenced by the
  workbook.

What the procedure verifies:

- Fixture provenance metadata and fixture integrity hashes.
- Recovered Solver specification, formula semantics, and the separation between
  workbook constraints and implementation search bounds.
- The independent formula evaluator reproduces the cached active workbook
  trajectory and active point without importing the production Part 52 kernel.
- Recovered workbook evidence includes the 1929-08..1959-08 cohort, both
  case-study sheets, all cached scenario blocks and loan alternatives, four
  classification-checked historical Store Results blocks, and one active Solver
  target with no additional Solver target evidenced.
- Supported formula rows of cached scenario summaries reproduce at recorded
  WR/Borrow% inputs, including baseline SWR (`Calc!B10`) and real IRR
  (`Calc!B18`) via Decimal formula helpers; scenario optimization and exact
  Frontline GRG iteration replay are not claimed. Historical Store Results are
  validated as non-authoritative cached summaries, with only `U`/`V` fully
  reproduced and the remaining columns partially reproduced as evidence only.
- Recovered workbook-dependent D1 coverage checks `M34`/`M35`/`M36` model
  semantics (including `M36=1`), `B25` values `1` through `4` with
  OFFSET-selected draw/repay columns, nominal SPX drawdown and repayment,
  SPX-TR and real branches, alternate solvency/on-track formulas, and
  initial-row semantics including recovered branches.
- Workbook-independent D1 coverage checks exact cash/debt/LTV/trigger/recurrence
  identities on every pair in the documented `121 x 41` WR/Borrow grid,
  `AB40` zero/negative-portfolio fallback, and invalid/missing/synthetic
  evaluator cases. The full-grid test is marked slow and takes tens of seconds;
  it does not assert global LTV monotonicity.
- The deterministic optimizer reproduces the recorded active and secondary
  Solver points within established tolerances and is not dominated on the full
  documented Borrow% grid above the returned WR (bounded grid evidence only).
- The production Part 52 kernel reproduces the same cohort's recorded point,
  loan activity, and boundary behavior.
- The GRG-style solver deterministically reproduces the recorded optimum with
  full iteration tracing from the default and materially different feasible
  starts, diagnosing the infeasible requested high start before iteration 0,
  retaining the recovered workbook Solver settings as configuration inputs and
  separating approximate active-set normalization, strict feasibility,
  explicit variable bounds and complementary slackness, independent KKT
  certification, and non-KKT failure statuses as documented in
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-52-grg-style-solver-reproduction).
  Adversarial replay tests validate tolerance sensitivity, false-KKT rejection,
  scale normalization, degenerate active gradients, restoration, and failure
  classification; the numerical characterization limits remain as stated in
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md), and the
  [exact global optimum](ERN_METHODOLOGY.md#part-52-exact-global-optimum) is proved
  separately by
  `tests/integration/ern/test_part52_workbook_exact_optimizer.py`.

What the procedure does not verify:

- It does not access the original workbook or prove that committed fixtures
  match that workbook; it checks recorded metadata hashes and local fixture
  consistency only.
- It does not run or validate workbook extraction.
- It does not establish the canonical A2/A3/A10 published-anchor feasibility
  surface; that remains separate canonical acceptance.
- It does not prove global optimality, certified scan resolution, exact GRG
  iteration replay, or general behavior outside the recovered workbook model
  (`B25` values `1` through `4`, `M34`/`M35`/`M36`, nominal/SPX-TR/real/portfolio
  branches, and alternate solvency). No additional workbook target is evidenced.
  D2/B5 provides certified bounds and validation for the documented
  `B25=1..4`/`M36=0..1`, configured-domain scope; the exact global optimum (proved
  separately for `B25=3`/`M36=0`), guarantees outside that scope, and exact Frontline GRG iteration replay (an
  accepted limitation) remain outside this procedure.
- The production-kernel comparison uses a bounded scan-and-refine search over
  WR `[0, 0.06]` (120 intervals) and Borrow% `[0, 1]` (40 intervals), plus a
  coarse-grid dominance check. It preserves represented disconnected Borrow%
  regions and includes high-Borrow% non-monotone regression coverage; the
  coarse-grid check asserts non-decrease only at its sampled Borrow% points.
  These are bounded diagnostics, not general monotonicity or global-optimality
  proofs. See
   [`ERN_METHODOLOGY.md#part-52--timing-leverage-in-retirement`](ERN_METHODOLOGY.md#part-52--timing-leverage-in-retirement)
  for the effective cohort, search assumptions, and non-monotonicity evidence.

### Certified optimization validation

Prerequisites: the Python environment from [section 1](#1-environment) with the
declared development dependencies installed. The deterministic D2.1/D2.2/D2.3
and B5 tests use committed fixtures and require no workbook or `data_dir`. Run
them from the repository root:

```bash
# D2.1/B5 interval arithmetic and recovered-branch interval evaluator
.venv/bin/pytest -p no:cacheprovider -q \
  tests/unit/ern/test_part52_workbook_interval_arithmetic.py \
  tests/unit/ern/test_part52_workbook_interval_evaluator.py \
  tests/integration/ern/test_part52_workbook_interval_evaluator.py

# D2.2/B5 certified branch-and-bound optimizer
.venv/bin/pytest -p no:cacheprovider -q \
  tests/unit/ern/test_part52_workbook_certified_optimizer.py \
  tests/integration/ern/test_part52_workbook_certified_optimizer.py

# D2.3/B5 deterministic adversarial and regression validation
.venv/bin/pytest -p no:cacheprovider -q \
  tests/unit/ern/test_part52_workbook_certified_adversarial.py \
  tests/integration/ern/test_part52_workbook_certified_adversarial.py

# Contract boundary checks
.venv/bin/pytest -p no:cacheprovider -q tests/contract/
```

The deterministic validation covers `B25=1..4` branches, `M36=0,1` modes,
default WR `[0, 0.06]`/Borrow% `[0, 1]` with tolerance `1e-3` and budgets
`256/256/1024`, explicitly selected expanded WR `[0, 0.10]` and tight `1e-4`
tolerance, initial `8/8` steps (9 x 9 grid), configured-domain metadata,
point-interval verification consuming the interval budget, one-sided LTV
handling, failure/status precedence, and deterministic budget accounting. The
primary certified-validation cohort is `1965-10`; the recovered `1929-08` cohort
remains containment/branching evidence only. AF35 coverage includes the
interval-weighted annual rate, context independence, negative-one and
below-negative-one boundaries, nonzero-width intervals through the evaluator,
shared validation/branch construction, pre-cache resource-limit validation for
numerically equivalent representations, and precision-2 scalar
candidate-discovery variability for `B25=3`. The accepted contract and
limitations, including the distinction from interval-based point verification,
are documented in
[`DECISIONS.md`](DECISIONS.md#af35-interval-construction-and-accepted-limitations).

The two expensive manual validation runs in
`tests/functional/ern/test_part52_workbook_certified_adversarial_research.py`
are marked `research_validation` and are skipped by default. `tests/conftest.py`
skips both `ern_e2e` and `research_validation` items unless `RUN_ERN_E2E=1`, so
the default suite reports these two tests as skipped. Run them only as an
approved manual workload:

```bash
RUN_ERN_E2E=1 .venv/bin/pytest -p no:cacheprovider -q \
  tests/functional/ern/test_part52_workbook_certified_adversarial_research.py
```

The manual command is excluded from routine validation; do not set
`RUN_ERN_E2E=1` for routine changes. These tests provide adversarial regression
evidence and certificate-bound coverage for the configured domain and recovered
models; they do not prove global optimality or change canonical anchors,
production behavior, or the D2/B5 optimizer. The focused deterministic commands
and research-module collection are verified without running the manual workload
with `RUN_ERN_E2E=1`. The exact global optimum is outside this validation;
see [D042](DECISIONS.md#d042-exact-global-optimum-of-the-recovered-part-52-instance); GRG-style numerical
characterization remains bounded to the active workbook model and tested edge
cases as documented in `ERN_METHODOLOGY.md` and `DECISIONS.md`.

### Workbook-dependent extraction validation

This path requires the original workbook. It validates the committed extraction
artifacts; it is not a substitute for fixture-based reproduction, and
`--validate-only` does not make it independent of the workbook.

Required inputs:

- A local copy of `Timing-Leverage-Calc.xlsx` with the authorized SHA-256
  `e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38`.
- The existing committed input fixture
  `tests/fixtures/ern/part52_solver_workbook_1965_10.csv` (including the
  appended nominal `spx` column from `Return Data` column `D`). The tool reads
  it, compares it with the workbook's cached-value slice, and does not write it.
- The development environment from [section 1](#1-environment).

Replace `/path/to/Timing-Leverage-Calc.xlsx` with the local workbook path:

```bash
.venv/bin/python tools/ern/extract_part52_solver_spec.py \
  --workbook /path/to/Timing-Leverage-Calc.xlsx \
  --validate-only
```

What it validates:

- The workbook content hash matches the authorized SHA-256.
- The specification and cached trajectory rebuilt from workbook XML match
  `tests/fixtures/ern/part52_solver_workbook_spec.json` and
  `tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv`
  byte-for-byte, including the recovered model semantics, inputs, and
  branch/solvency trajectory columns.
- The 1929 cohort input fixture and provenance, both case-study trajectory
  fixtures, and the workbook evidence manifest match their workbook-derived
  content byte-for-byte. The evidence manifest records source cells, formulas
  where present, cached values, cohort ranges, scenario blocks, loan
  alternatives, Solver defined names/constraints/objective/decision variables,
  and reproduction boundaries.
- The extractor resolves workbook shared strings, records the actual `C25`
  model label, and derives the `B25` model names from it.
- The committed 1965 input CSV matches the workbook's cached `Return Data`
  slice, including the appended nominal `spx` column; a mismatch raises an
  error.
- On success the tool prints a `PASS` line for each validated artifact and exits
  `0`; missing or differing artifacts exit nonzero.

Without `--validate-only`, the tool overwrites the specification, active
trajectory, 1929 cohort input and provenance, both case-study trajectory
fixtures, and the workbook evidence manifest from the workbook and prints their
output paths. It does not write the existing 1965 input CSV.

Expected artifacts:

- `tests/fixtures/ern/part52_solver_workbook_spec.json`
- `tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08.provenance.json`
- `tests/fixtures/ern/part52_solver_workbook_1965_10_case_study.csv`
- `tests/fixtures/ern/part52_solver_workbook_1929_08_case_study.csv`
- `tests/fixtures/ern/part52_solver_workbook_evidence.json`

Limitations:

- Validation cannot run without the original workbook. Passing `--validate-only`
  without `--workbook` fails with a required-argument error.
- The tool does not re-evaluate workbook formulas, replay Excel Solver/GRG
  iterations, or validate
  `tests/fixtures/ern/part52_solver_workbook_1965_10.provenance.json`;
  provenance and fixture consistency are checked by the fixture-based tests.
- The tool does not write or regenerate the existing 1965 input CSV; that file
  must already be present and match the workbook cached slice.
- Legitimate GRG research metadata is preserved separately in
  `tests/fixtures/ern/part52_solver_grg_research_metadata.json` and is not
  regenerated from the workbook.

Optional focused extractor tests use `ERN_TIMING_WORKBOOK` and skip when it is
unset or points to a missing file:

```bash
ERN_TIMING_WORKBOOK=/path/to/Timing-Leverage-Calc.xlsx \
  .venv/bin/pytest -p no:cacheprovider \
  tests/unit/scripts/test_extract_part52_solver_spec.py
```
