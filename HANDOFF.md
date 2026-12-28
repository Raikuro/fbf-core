# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** steps 6 and 6b. `fbf-cli` builds every study through `build_study_plan`, and
  the default cohorts cover the same retirements as ERN, from 1871-02 (card 025). `ern_grid.yaml`
  now matches the 180 cells of the workbook oracle.
- **In progress:** nothing.
- **Waiting for the owner:** nothing. Every open card is approved. The owner will review
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) later; add to it any
  difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). Not in the code yet: card 024 does it. PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** step 7 of the [order of work](docs/ROADMAP.md#order-of-work), card
  [008](improvements/008-article-experiment-matrix.md). Do not fix cards
  003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
  removes it: `_save_policy` repeats `_serialize_policy`, attempt validation is repeated
  three times, `serializers.py` repeats repository functions, and `load_execution_result`
  has its own unit-to-context translation next to `execution/_unit_context.py`.

## Known test failures

None.

## Environment notes

- `superagente-web` must be cloned next to this repository.
- Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
  implementer.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes about 4 minutes with `tools/run-tests.sh -j 6`.
  `test_part52_workbook_exact_optimizer.py` alone takes about 75 s.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
