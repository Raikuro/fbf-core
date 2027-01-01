# 064 - Own Data Files in a Study

- **Status:** proposed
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

## To decide
The stored returns are already real. The engine reads the CPI only for the nominal index of active glidepaths and for loans, so replacing
only the CPI does not change the real returns. Proposed: a study that replaces the CPI, and not the returns, recalculates them with the new CPI.

## Risks
- The results of the studies of the articles change ([D007](../docs/DECISIONS.md#changes-in-results-need-approval-and-evidence)).
- It changes the study format, the tables of the database, and the two clients.

## Acceptance criteria
- [ ] A study without files gives the same results and the same hash as before
- [ ] A study with files gives the same results after the current data changes
- [ ] `fbf-cli` and `fbf-ui` can run and export a study with files
- [ ] The studies of the articles use the data of their date
