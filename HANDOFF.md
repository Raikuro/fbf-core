# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** card 032. The withdrawal frequency that a study declares is a field of
  `StudyConfiguration` and reaches every unit. An annual study is refused when it runs, because no
  executor supports it ([`DOMAIN.md`](docs/DOMAIN.md#withdrawalpolicy)).
- **In progress:** nothing.
- **Waiting for the owner:** nothing now. The review of
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) is the last step of the
  roadmap; until then, add to it any difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** first, card 008 of `fbf-ui`, approved and more urgent. Then step 18 of the [order of work](docs/ROADMAP.md#order-of-work): card
  [033](improvements/033-debt-rates-as-floats.md), which goes before 018. Do not fix cards 003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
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
  those of the old code, but the gated tests were not run. Card 015 split the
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
