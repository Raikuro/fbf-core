# 013 - Credit the Articles and Remove Spreadsheet References

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvement 006; `DATASETS.md`

## Motivation
The author's spreadsheets are a private methodological check. They are not part of the
project and must not be referenced, but about 50 files of this repository name them, among
them documents, provenance files, tools, docstrings, and tests. The articles must be
credited, and Parts 2, 42, and 49 have no link.

## Proposal
Add `docs/REFERENCES.md` with the author and the links to the eight articles, and link it
from the README. Remove the names, hashes, and cell references of the spreadsheets, and
rename the files that mention them. Keep the detailed provenance outside Git. Describe the
data by its content and by the article it supports.

Decide what happens to the extraction and comparison tools that read those files.

## Risks
- Tests that check hashes or provenance fields need a replacement, not deletion.
- Without provenance, nobody else can check where the data comes from. State it as a limit.
- The Git history keeps the old mentions. Rewriting it needs the owner's explicit authorization.

## Tests
- A contract test rejects the spreadsheet names in tracked files.

## Acceptance criteria
- [x] No tracked file names or cites the spreadsheets
- [x] `docs/REFERENCES.md` credits the author and links the eight articles
- [x] Data integrity is still checked by hash
- [x] D015 and D038, which are about the spreadsheets, are rewritten or deleted

## Resolution
The extraction tools and the detailed provenance left Git. The SWR grid oracle and the cohort
manifest stay, because they read only the CSV files. The Experiment E workbook stays, because the project
generates it from the article. D015 and D038 are rewritten.
