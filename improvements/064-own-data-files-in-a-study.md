# 064 - Own Data Files in a Study

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2027-01-01
- **Related:** [038](038-break-down-unexplained-differences.md), [D001](../docs/DECISIONS.md#d001-identity-of-a-study-its-data-and-its-runs)

## Motivation
Every study reads the current data. The owner wants two uses: current studies with the current data, and historical
ones with the data that existed on a date. The studies of the articles must use the data of their date.
Today a study can only change its cutoff and its future returns, and keeps later revisions of the older data.

## Proposal
A study may name its own files, and each one replaces a whole series. What it does not name comes from the current data:

```yaml
dataset:
  files:
    equity: data_2017/equity.csv
    bonds: data_2017/bonds.csv
    cpi: data_2017/cpi.csv
```

1. **Client:** reads each file, with a path relative to the study, and sends it to the service, which checks and stores it once by its SHA-256.
   The definition of the study holds the hashes, not the paths.
2. **Engine:** takes the named series from those files, with the same checks as the current ones. The hashes are in the
   definition and in `data_hash`, so two runs with other data are never taken as equal.
3. **Service:** keeps the files in PostgreSQL, next to the studies, so a run can be resumed, and its study exported with its data.
4. **Studies of the articles:** those of Parts 1, 2, 3, 19, 20, and 42 with the data of each article name their files.

## Decided by the owner on 2027-01-01
- **Only the CPI is replaced:** the real returns are calculated again with the new CPI. The stored returns are already real, and the
  engine reads the CPI only for the nominal index of active glidepaths and for loans, so otherwise the change would do almost nothing.
  Returns that the study brings are used as they are.
- **The data of the articles is kept in sight,** as files and not only in the database, because the E2E tests use it. The owner suggested `fbf-data`.

## Data of the articles
Proposed place: `data/inputs/articles/<cutoff>/` in `fbf-data`, with `equity.csv`, `bonds.csv`, `cpi.csv`, and their provenance. It is not a
folder of tests because the studies in `examples/studies/` also read it. `tools/fetch_data.py` already puts each file in the same path here.

| Folder | Parts | CPI |
|---|---|---|
| `2016-09` | 1, 2, and 3 | `CPIAUCNS`, without seasonal adjustment |
| `2017-07` | 19 and 20 | The same |
| `2020-12` | 42 | `CPIAUCSL` as published on 2021-01-12 from 2019-05 on, and no inflation in 2020-12 |

The returns are those of the author of 2022, deflated again with that CPI. They are a reconstruction: the original files are not available. The
evidence, and how to repeat it, is in card 038, in the branch `v0.1-038-unexplained`.

`fetch_data.py` downloads a tag of `fbf-data` and checks every hash, so Core needs a new tag, `v2`, to get these files. Ask the owner
before publishing it: on 2027-01-01 the owner saw no need for a `v2`, before asking for these files to be kept there.

## Risks
- The results of the studies of the articles change ([D007](../docs/DECISIONS.md#changes-in-results-need-approval-and-evidence)).
- It changes the study format, the tables of the database, and the two clients.

## Acceptance criteria
- [x] A study without files gives the same results and the same hash as before
- [x] A study with files gives the same results after the current data changes
- [x] `fbf-cli` and `fbf-ui` can run and export a study with files
- [x] The studies of the articles use the data of their date
- [x] A study that replaces only the CPI gives the returns deflated with it
- [x] The files of the articles are in the repository of data, with their origin

## Resolution
Done on 2027-01-01, in `fbf-core`, `fbf-cli`, `fbf-ui`, and `fbf-data` `v2`. The rules are in
[D070](../docs/DECISIONS.md#d070-a-study-can-bring-its-data) and [`DATASETS.md`](../DATASETS.md#data-that-a-study-brings).

- The package of a run in `fbf-ui` has the study and its files. `fbf export` of `fbf-cli` saves the results, as for any run.
- Three counts of the 2016 study of Part 3 change by one cohort: 320, 317, and 1,722 instead of 321, 318, and 1,723. All stay within a point of the article.
- Only the returns and the CPI have a version for each article. The CAPE is the current one.
