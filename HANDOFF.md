# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** card 013. The articles and their author are credited in
  [`docs/REFERENCES.md`](docs/REFERENCES.md), and the data is described by its content (D015). The
  detailed provenance and the extraction tools are only in the ignored `private_data/ern-provenance/`
  of the primary checkout, and in the Git history. The Experiment E workbook was also removed: the
  tests in `tests/unit/research/test_part20_experiment_e.py` check the same 18 values.
- **In progress:** nothing.
- **Waiting for the owner:** nothing. The review of
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) is the last step of the
  roadmap; until then, add to it any difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** step 13 of the [order of work](docs/ROADMAP.md#order-of-work): card
  [007](improvements/007-profile-split-execution.md). Do not fix cards 003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
  removes it: `_save_policy` repeats `_serialize_policy`, attempt validation is repeated
  three times, `serializers.py` repeats repository functions, and `load_execution_result`
  has its own unit-to-context translation next to `execution/_unit_context.py`.

## Known test failures

None.

## Environment notes

- The full gated suite last passed on 2026-12-29, before cards 010 and 013 were merged. Card 013
  changed no calculation and passed the normal suite, but its gated tests were only collected, not
  run. Time and memory are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- `superagente-web` must be cloned next to this repository.
- Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
  implementer.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
