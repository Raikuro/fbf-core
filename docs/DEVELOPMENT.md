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

Run from the worktree that holds the change:

```bash
tools/check.sh                      # lint, types, then every test file (-j 2)
tools/check.sh tests/contract       # lint and types with selected tests
tools/run-tests.sh -j 4 tests/unit  # tests only
```

The commands below that call `.venv/bin/pytest` directly assume the primary checkout. In
a worktree, pass the same files to `tools/run-tests.sh`, which tests that worktree's
`src/`.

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

### Published tables

`tools/ern/compare_published_tables.py` compares the published tables of Parts 1, 2, 19, 20, 42, and
49 with a calculation that does not use the engine, with current data and with the data of each
article. It takes about 10 seconds:

```bash
.venv/bin/python tools/ern/compare_published_tables.py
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
3. Replace only approved artifacts.
4. Re-derive structural populations and review published-anchor differences.
   Part 49.1 needs no recheck: it uses no canonical dataset.
5. Run focused unit, integration, contract, and functional tests.
6. Request authorization for final canonical E2E/research validation.
7. Record any acceptance exception rather than silently re-baselining anchors.
