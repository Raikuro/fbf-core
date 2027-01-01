# Dataset Distribution and Provenance

This document is authoritative for dataset distribution, canonical status, and
provenance. Methodology and acceptance anchors are in
[`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md); the commands that
regenerate derived files are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

The canonical ERN production data and third-party test fixtures are published
in the public [`fbf-data`](https://github.com/Raikuro/fbf-data) repository.
`python tools/fetch_data.py` downloads the pinned version into this checkout at
the paths listed below. Generated outputs belong in the gitignored
`data/outputs/` directory.

---

## 1. Distribution Model

1. Datasets are **not** part of the wheel. The wheel ships code and type
   information only.
2. A data directory is an external local directory supplied explicitly through
   the `data_dir` Core API parameter; the service takes it from its `data_dir`
   setting. Core owns dataset loading; the service only supplies the path.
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
5. Core does not fetch or materialize datasets. This repository's
   `tools/fetch_data.py` obtains the pinned files.
6. There is no environment-variable or well-known-path fallback.

The required data version is recorded in `data/VERSION`; `data/SHA256SUMS`
pins every external file by SHA-256. Run `python tools/fetch_data.py` to
download missing or changed files, or `python tools/fetch_data.py --check` to
verify them without network access. The script never updates the pin
automatically. To publish and adopt new data, update `fbf-data`, create a
version tag there, then update `data/VERSION` and `data/SHA256SUMS` here and
review `tests/integration/test_ern_data_provenance.py` with the new expected
values.

The canonical loader
([`datasets/ern.py`](src/fbf/core/datasets/ern.py)) rejects malformed headers, dates that are not
strictly increasing, and gaps in the months. Its assets are `equity` and `bond`. The default
historical cutoff is the earliest latest observation of the source series, not the last row of a
file. Explicit projection `end_date` and `required_through` values must be the
first day of a month; other dates are rejected, not silently changed. The generic `Dataset` model
checks neither the assets nor the calendar spacing: that is up to whoever builds one.

The canonical equity and bond series are real returns. `inflation_cumulative` carries the observed
CPI level used for nominal-rate deflation. Projected snapshots compound it from the last historical
CPI observation with the configured forward inflation.

### Data that a study brings

A study can replace any series with its own file ([D070](docs/DECISIONS.md#d070-a-study-can-bring-its-data)). Paths are
relative to the study file:

```yaml
dataset:
  files:
    cpi: data_2017/cpi.csv
```

| Series | Values |
|---|---|
| `equity`, `bonds` | Real monthly return as a fraction, above -1 |
| `cpi` | Index level, above 0 |
| `cape` | Shiller CAPE |
| `ffr` | Yearly rate as a fraction |

- Each file is a UTF-8 CSV of at most 1 MiB, with the header `date,value` and one row for each month, such as `1871-02-01,-0.0115`.
- It replaces the whole series: nothing is joined with the current data. The same checks apply as to the current files.
- If the study replaces `cpi`, each return series that it does not bring is deflated again. With the current CPI `P` and the
  new one `Q`, the return `r` of month `t` becomes `(1 + r) * (P[t] / P[t-1]) / (Q[t] / Q[t-1]) - 1`. Months after the end of the new CPI are left out.
- Returns that the study brings are used as they are, with any CPI. Deflate them before.
- The default historical cutoff is the earliest last month of equity, bonds, and CPI, also with these files.

### Working-tree data layout

| Location | Contents | Status |
|---|---|---|
| `data/inputs/ern/` | Five canonical simulation CSVs and provenance sidecars from the pinned `fbf-data` version | Production inputs |
| `data/inputs/articles/<cutoff>/` | Returns and CPI with which the studies of some articles run, from `fbf-data` ([origin](#data-of-the-articles)) | Brought by those studies; not canonical |
| `data/inputs/ern/extraction/` | `spx_tr.csv`, `bm10.csv`, `FEDFUNDS.csv` and sidecars from `fbf-data` | Auxiliary extraction inputs; not loader inputs |
| `tests/fixtures/ern/` | The files listed in `data/SHA256SUMS` come from `fbf-data`; the rest are tracked in Core | Test fixtures and pinned oracles |
| `data/outputs/` | Generated run artifacts | Gitignored scratch output; never canonical input |

The files that Core tracks in `tests/fixtures/ern/` are results generated by the project, such as
`swr_grid_oracle.csv`, and values published in the articles.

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
| `cape_shiller.csv` | Canonical Shiller CAPE used for runtime cohort conditioning | `data/inputs/ern/` | `fbf.core.datasets.ern` → CAPE of each snapshot; research manifest |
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

Raw Shiller files and merged series are not canonical CAPE sources. Shiller's files omit CAPE before
1881, which cannot be reconstructed without undocumented earnings history, so the origin of the
`1871-1880` values cannot be established. Nor can the vintage that the author used in 2016
([comparison](docs/ERN_METHODOLOGY.md#historical-cape-provenance-and-2016-vintage)).

Each file of the table has a sibling `<name>.provenance.json` with its description, observation count, date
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

`ffr.csv` is frozen: its SHA-256 is pinned in `ffr.provenance.json`.
The historical segment matches the raw FRED series after `/100` for all 810 overlapping
months (`1954-07..2021-12`). The short-term yield used before 1954-07 has no documented
upstream vintage. This is a fidelity limitation; external reconstruction must not replace it.
Part 52 and the [loans with a variable rate](docs/DECISIONS.md#d052-loans-with-a-variable-rate) read this series.

A T-bill total-return series is not a federal funds rate. It must not be used as an FFR
source, fallback, or extension.

### Data of the articles

The author published articles over years, with the data of each date. The studies of these parts bring a reconstruction of it:

| Folder | Parts | CPI |
|---|---|---|
| `data/inputs/articles/2016-09/` | 1, 2, and 3 | `CPIAUCNS`, without seasonal adjustment |
| `data/inputs/articles/2017-07/` | 19 and 20 | The same |
| `data/inputs/articles/2020-12/` | 42 | The canonical one, with `CPIAUCSL` as published on 2021-01-12 from 2019-05 on, and no inflation in 2020-12 |

Each folder has `equity.csv`, `bonds.csv`, and `cpi.csv`, with a provenance file each. The returns are those of the author of 2022,
deflated again with that CPI. They are not the original files, which are not available, and they must not replace the canonical ones.
[`ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md) says how closely they give the published tables, and
`tests/integration/test_ern_data_provenance.py` calculates them again.

### Non-canonical and research-only artifacts

- `tests/fixtures/ern/part52_author_scenarios.json` and `part52_author_*.csv` hold the
  author's own market data, monthly balances, and results for Part 52, and
  `author_returns_2022.csv` the returns of the author that differ from the canonical ones.
  They are only for comparison. No tool regenerates them.
- Projected cohort manifests are built at runtime and must not be committed.
- `tests/fixtures/ern/cape_vintages/` holds research-only extracts of two 2017 Wayback
  Shiller `ie_data.xls` snapshots (`part1920_20170821` and `part1920_20171013`), with
  their `provenance.json`. They must not replace `data/inputs/ern/cape_shiller.csv`.
- Other Shiller files and reconstructed FFR series are not kept in the repository. Raw
  daily FFH series are available from FRED category 33951 (Anbil et al., 1928–1954).

---

## 4. Certification Target

The E2E of the SWR grid compares the engine with the matrix
`tests/fixtures/ern/swr_grid_oracle.csv`, which
[`tools/ern/swr_grid_oracle.py`](tools/ern/swr_grid_oracle.py) generates from
`reference_returns.csv` without the engine. Changing production data requires re-certifying that
oracle; it never re-baselines published anchors.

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
