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
python tools/fetch_data.py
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

## 3. Canonical Data

The canonical CSV files are pinned to a tagged version of the public
[`fbf-data`](https://github.com/Raikuro/fbf-data) repository.
`python tools/fetch_data.py --check` verifies the files without network access;
`data/VERSION` and `data/SHA256SUMS` hold the version and hashes.
[`DATASETS.md`](../DATASETS.md#3-canonical-source-policy) describes the source
policy, and `tests/integration/test_ern_data_provenance.py` checks the expected
values. Adopt a new version only by reviewing both the new pins and expected
values together.

---

## 4. Derived Artifacts

### Cohort manifest

`tools/ern/build_cohort_manifest.py` builds the runtime effective Part 3/19/20
manifest from canonical historical CAPE, market, and CPI artifacts. It checks
each input against its provenance sidecar and uses the same preparation pipeline as production. The
manifest is projection-dependent and must not be committed; `--output` is for
temporary inspection only:

```bash
.venv/bin/python tools/ern/build_cohort_manifest.py \
  --output /tmp/effective_manifest.json
```

### SWR grid oracle

`tools/ern/swr_grid_oracle.py` regenerates the independent conformance
matrix from `reference_returns.csv` in `tests/fixtures/ern/`:

```bash
.venv/bin/python tools/ern/swr_grid_oracle.py
.venv/bin/python tools/ern/swr_grid_oracle.py --validate
```

### Published tables

`tools/ern/compare_published_tables.py` compares the published tables of Parts 1, 2, 19, 20, 42, and
49 with a calculation that does not use the engine, with current data and with the data of each
article. It takes about 10 seconds:

```bash
.venv/bin/python tools/ern/compare_published_tables.py
```

---

## 5. Functional Validation

Functional scenarios are defined as YAML studies in `examples/studies/` and
`tests/fixtures/` when stored as files, or built directly as
`StudyConfiguration` objects in test code. They run through the Core API, never
through a consumer. `tests/functional/ern/` compares the results with the articles; the list
of experiments and their tests is in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#4-article-experiments).

```bash
# Everything, with the heavyweight tests (manual only, alone, under a memory limit)
RUN_ERN_E2E=1 systemd-run --user --scope -p MemoryMax=9G tools/run-tests.sh -j 6

# One file
RUN_ERN_E2E=1 tools/run-tests.sh tests/functional/ern/test_part42_published_tables.py
```

`RUN_ERN_E2E=1` is the only gate for heavyweight ERN workloads. The first command, with
`-j 6`, took 7.5 minutes and up to 4.0 GB on 2026-12-29. It last passed on 2026-12-30, with 183 test files. The
slowest files are `test_article_rates.py`, which takes almost all that time, and
`test_part20_e2e_audit.py`.

Expected results are either published anchors, structural invariants, or
canonical regression results. See
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#3-acceptance-categories) before
changing any expected value.

---

## 6. Canonical Data Replacement Order

Only after explicit authorization:

1. Prepare the new files and their provenance sidecars in a temporary directory and review them.
2. Build the runtime effective manifest to a temporary path and review it.
3. Replace only approved artifacts.
4. Re-derive structural populations and review published-anchor differences.
   Part 49.1 needs no recheck: it uses no canonical dataset.
5. Run focused unit, integration, contract, and functional tests.
6. Request authorization for final canonical E2E/research validation.
7. Record any acceptance exception rather than silently re-baselining anchors.
