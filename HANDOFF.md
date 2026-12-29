# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** card 033. The debt executors keep the monthly rates as float arrays. The peak of
  Part 49 fell from 468 to 231 MiB and that of Part 52 from 374 to 298, with equal results, and the
  memory costs are fitted again ([D046](docs/DECISIONS.md#d046-estimate-memory-from-fitted-costs)).
- **In progress:** nothing.
- **Waiting for the owner:** permission to run the gated article tests, which the
  [roadmap](docs/ROADMAP.md#order-of-work) puts before block 3 (about 34 minutes, alone). The review of
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) is the last step of the
  roadmap; until then, add to it any difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** steps 19 and 20 of the [order of work](docs/ROADMAP.md#order-of-work), done
  together: cards [018](improvements/018-store-runs-postgresql.md) and
  [017](improvements/017-create-fbf-api.md). Do not fix cards 003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
  removes it: `_save_policy` repeats `_serialize_policy`, attempt validation is repeated
  three times, `serializers.py` repeats repository functions, and `load_execution_result`
  has its own unit-to-context translation next to `execution/_unit_context.py`.

## Known test failures

None.

## Environment notes

- The full gated suite last passed on 2026-12-29, before cards 010, 013, 007, 029, 030,
  031, and 014 were merged. Cards 013, 007, and 014 changed no calculation. Card 011 added only a study and tests, and its
  gated tests pass. Cards 029 to 031 changed the executors:
  the normal suite passes, and the full results of the benchmark studies are bit-for-bit equal to
  those of the old code, but the gated tests were not run. The same holds for card 033. Card 015 split the
  loading, cohort, and plan steps of the builder: the 13 shipped studies, complete, give the same
  results as before. Time and memory are in
  [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- In the primary checkout, `mypy` also reads the ignored `private_data/` and reports three errors
  there. In a worktree it passes.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
