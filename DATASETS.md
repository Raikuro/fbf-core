# Dataset Distribution and Provenance

This document is authoritative for dataset distribution, canonical status, and
provenance. Methodology and acceptance anchors are in
[`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md); extraction and
regeneration commands are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

The canonical ERN production data and third-party test fixtures are published
in the public [`fbf-data`](https://github.com/Raikuro/fbf-data) repository.
`python tools/fetch_data.py` downloads the pinned version into this checkout at
the paths listed below. Generated outputs belong in the gitignored
`data/outputs/` directory.

---

## 1. Distribution Model

1. Datasets are **not** part of the Core wheel. The wheel ships code and type
   information only.
2. A data directory is an external local directory supplied explicitly through
   the CLI `--data-dir` option or the `data_dir` Core API parameter. Core owns
   dataset loading; consumers only supply the path.
3. The canonical ERN loader expects the fixed CSV filenames listed in
   [§2](#2-ern-dataset-files). Persisted market/CPI series are historical-only;
   the loader reconstructs an immutable `Dataset` and generates any required
   forward projection in memory under explicit cutoff and projection rules.
4. There is no generic JSON dataset discovery, identifier/version resolver, or
   process-local dataset cache. `build_study_plan` calls
   `prepare_ern_dataset(Path(data_dir), ...)` directly unless the caller
   supplies an already-loaded `Dataset`; `load_canonical_dataset()` is a thin
   wrapper around that same preparation function. The `data_dir` parameter is
   still required for auxiliary series such as FFR when the configuration
   requests them.
5. The Core library does not fetch or materialize datasets. This repository's
   `tools/fetch_data.py` obtains the pinned files for development and tests;
   installed-only consumers must obtain and supply their own files explicitly.
6. There is no environment-variable or well-known-path fallback.

The required data version is recorded in `data/VERSION`; `data/SHA256SUMS`
pins every external file by SHA-256. Run `python tools/fetch_data.py` to
download missing or changed files, or `python tools/fetch_data.py --check` to
verify them without network access. The script never updates the pin
automatically. To publish and adopt new data, update `fbf-data`, create a
version tag there, then update `data/VERSION` and `data/SHA256SUMS` here and
review `tests/integration/test_ern_data_provenance.py` with the new expected
values.

For research and experiment use, `build_prescribed_dataset(seq)` constructs a
`Dataset` from a prescribed `ReturnSequence` of 120 monthly equity and bond
returns (default initial index levels 100). It produces 120 monthly snapshots
ready for engine consumption and is the programmatic alternative to loading
canonical CSVs. See [`fbf.core.datasets.build_prescribed_dataset`] for the API.

`Dataset` requires at least one snapshot, chronological order, unique dates, and
the same AssetClass index levels in every snapshot. Consistently empty asset
sets are structurally valid. The loaded dataset is immutable and shared across
simulations. `Dataset` supports monthly frequency only; construction rejects any
`frequency` value other than `"monthly"`. Calendar spacing is not validated by
the generic model. Builders that promise monthly snapshots enforce one calendar
month between consecutive observations; callers that construct `Dataset`
directly remain responsible for calendar spacing.

Canonical CSV headers are validated explicitly rather than with `assert`, so
malformed headers are rejected under optimized Python as well. Equity, bond, and
CPI source dates must be strictly increasing; duplicate or out-of-order rows are
rejected. The default historical cutoff is the earliest latest observation
across the validated source series, not the final physical row of any file.

The canonical loader validates its own invariants after construction:
historical return dates are strictly increasing and monthly-contiguous through
the cutoff; projected dates are monthly-contiguous through the effective end;
every historical return month has a CPI observation; the synthetic `1871-01-31`
base snapshot has the CPI observation dated `1871-01-01`; ATH/underwater fields
after the base snapshot match the real equity running maximum; and the asset
universe is exactly `equity` and `bond`. The base snapshot remains outside the
ATH consistency check. These canonical asset,
CPI, and ATH checks are not applied by `Dataset`, `MarketSnapshot`, or the
prescribed builder. Monthly calendar contiguity is enforced by both the canonical
loader and `build_prescribed_dataset`; generic `Dataset` construction and custom
builders remain unvalidated for spacing. The prescribed builder advances dates
by one calendar month, clamping days that do not exist in the next month (for
example, January 31 -> February 28/29), and validates the resulting sequence.
Explicit projection `end_date` and `required_through` values must be first-of-month
dates; non-month-start values are rejected rather than silently normalized.

Historical snapshots store `inflation = 0` because the canonical equity and bond
series are real returns; `inflation_cumulative` carries the observed CPI level
used for nominal-rate deflation. Projected snapshots store the configured
forward inflation assumption in `inflation` and compound
`inflation_cumulative` from the last historical CPI observation.

### Working-tree data layout

| Location | Contents | Status |
|---|---|---|
| `data/inputs/ern/` | Five canonical simulation CSVs and provenance sidecars from the pinned `fbf-data` version | Production inputs |
| `data/inputs/ern/extraction/` | `spx_tr.csv`, `bm10.csv`, `FEDFUNDS.csv` and sidecars from `fbf-data` | Auxiliary extraction inputs; not loader inputs |
| `tests/fixtures/ern/` | The files listed in `data/SHA256SUMS` come from `fbf-data`; the rest are tracked in Core | Test fixtures and pinned oracles |
| `data/outputs/` | Generated run artifacts | Gitignored scratch output; never canonical input |

After fetching, canonical files are the five series consumed by the production
loader in `data/inputs/ern/`. Auxiliary extraction files support provenance and
regeneration but are not production loader inputs. Research fixtures under
`tests/fixtures/ern/` are test-only; the files tracked in Core there
are results generated by the project, such as `swr_grid_oracle.csv`, and values published in the articles.

---

## 2. ERN Dataset Files

Canonical filenames define each series' semantic role. Study YAML does not
repeat this mapping.

| File | Role | Location | Loader |
|---|---|---|---|
| `spx_tr_real.csv` | S&P 500 total-return real returns | `data/inputs/ern/` | `fbf.core.datasets.ern` → equity asset |
| `bond_10y_tr_real.csv` | 10-year bond total-return real returns | `data/inputs/ern/` | `fbf.core.datasets.ern` → bond asset |
| `spx_tr.csv` | S&P 500 total-return nominal index | `data/inputs/ern/extraction/` | auxiliary |
| `bm10.csv` | 10-year bond cumulative nominal index | `data/inputs/ern/extraction/` | auxiliary |
| `cpi.csv` | CPI index level | `data/inputs/ern/` | `fbf.core.datasets.ern` |
| `cape_shiller.csv` | Canonical Shiller CAPE used for runtime cohort conditioning | `data/inputs/ern/` | research manifest only |
| `ffr.csv` | Federal Funds Rate time series | `data/inputs/ern/` | `fbf.core.study.interest_rates.load_ffr_rates` |
| `reference_returns.csv` | Exact combined oracle fixture | `tests/fixtures/ern/` | test fixtures only |

Equity and bond CSV roles are fixed by the canonical loader: weight `w` means
`w` equity and `1 - w` bond. Equity-derived state (ATH, underwater, drawdown)
follows the semantic equity role. Do not derive `spx_tr_real.csv` or
`bond_10y_tr_real.csv` from nominal indices and CPI: the real returns are
canonical, and derivation changes exact oracle values.

---

## 3. Canonical Source Policy

The author of the [ERN articles](docs/REFERENCES.md) compiled the market, CPI, and CAPE series and the
federal funds rate to 2021-12. The project uses those values exactly: nothing is rounded,
normalized, reconstructed, or filled in. Other datasets, Shiller raw archives, and external series
must not fill, extend, correct, or replace them. The FFR extension below is the only exception.

**Limit:** the detailed provenance of these series is not public, neither here nor in `fbf-data`. A
reader can check that the files have not changed, but cannot trace their values to the original source.

| Output | Observations | Meaning |
|---|---|---|
| `spx_tr_real.csv` | 1,865, `1871-02..2026-06` | S&P 500 total-return real return |
| `bond_10y_tr_real.csv` | 1,865, `1871-02..2026-06` | 10-year bond total-return real return |
| `spx_tr.csv` | 1,866, `1871-01..2026-06` | S&P 500 total-return nominal index |
| `bm10.csv` | 1,866, `1871-01..2026-06` | 10-year bond cumulative nominal index |
| `cpi.csv` | 1,866, `1871-01..2026-06` | CPI level |
| `cape_shiller.csv` | 1,866, `1871-01..2026-06` | Shiller CAPE; canonical CAPE source |
| `reference_returns.csv` | 1,865, `1871-02..2026-06` | Both real returns in one file, for the oracle |

Raw Shiller files and merged series are not canonical CAPE sources. The exact 2016 Shiller vintage
and the origin of the `1871-1880` values cannot be established. The archived 2016 snapshot is not
proven identical to the data the author used; Shiller's files omit pre-1881 CAPE, which cannot be
reconstructed without undocumented earnings history.

Each file has a sibling `<name>.provenance.json` with its description, observation count, date
range, and SHA-256. `tests/integration/test_ern_data_provenance.py` pins the same values, so a file
cannot change together with its sidecar without a failure.

### FFR frozen exception

`ffr.csv` is a separate canonical rate series. Its historical segment (`1871-01..2021-12`, 1,812
observations) was compiled by the author for Part 52: the Federal Funds Rate where available, and
otherwise a short-term yield.

The `2022-01..2026-08` extension comes from the frozen FRED `FEDFUNDS`
snapshot at `data/inputs/ern/extraction/FEDFUNDS.csv`, recorded separately in
`data/inputs/ern/ffr.provenance.json`. This extension is admissible only as the
documented Part 52 historical-diagnostic exception. It does not permit using
external sources for new canonical datasets, and it must not be refreshed
during a run.

`ffr.csv` is frozen by SHA-256
`98591457d5d03867bd81992d43b57a6cabc4ce967f3ec9324676216abbf2f5f1`.
The historical segment matches the raw FRED series after `/100` for all 810 overlapping
months (`1954-07..2021-12`). The short-term yield used before 1954-07 has no documented
upstream vintage. This is a fidelity limitation; external reconstruction must not replace it.
Part 52 and the [loans with a variable rate](docs/DECISIONS.md#d052-loans-with-a-variable-rate) read this series.

A T-bill total-return series is not a federal funds rate. It must not be used as an FFR
source, fallback, or extension.

### Non-canonical and research-only artifacts

- `tests/fixtures/ern/part52_author_scenarios.json` and `part52_author_*.csv` hold the
  author's own market data, monthly balances, and results for Part 52. They are only for
  comparison. No tool regenerates them.
- Projected cohort manifests are built at runtime and must not be committed.
- `tests/fixtures/ern/cape_vintages/` holds research-only extracts of two 2017 Wayback
  Shiller `ie_data.xls` snapshots (`part1920_20170821` and `part1920_20171013`), with
  their `provenance.json`. They must not replace `data/inputs/ern/cape_shiller.csv`.
- Other Shiller files and reconstructed FFR series are not kept in the repository. Raw
  daily FFH series are available from FRED category 33951 (Anbil et al., 1928–1954).

---

## 4. Certification Target

The production E2E compares the engine only with the matrix
`tests/fixtures/ern/swr_grid_oracle.csv` (T terms, additive fee), which
`tools/ern/swr_grid_oracle.py` generates from `reference_returns.csv` without the engine.
Changing production data requires re-certifying that oracle; it never re-baselines published anchors.

---

## 5. Frozen Artifacts

Do not modify without separate explicit authorization:

- `data/inputs/ern/ffr.csv`
- `data/inputs/ern/ffr.provenance.json`
- `data/inputs/ern/extraction/FEDFUNDS.csv`
- `tests/fixtures/ern/reference_returns.csv`
- `tests/fixtures/ern/reference_returns.provenance.json`
- `tests/fixtures/ern/swr_grid_oracle.csv`
- `tests/support/ern/constants.py`
- published anchors in tests and YAML
- any remaining pinned Part 49/Part 52 test constant
