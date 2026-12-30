# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** step 30, card 006: the third-party data is in the public repository `fbf-data`, and
  `tools/fetch_data.py` downloads the version that Core pins (D049). Results do not change.
- **In progress:** nothing.
- **Waiting for the owner:** permission to run the article tests with `RUN_ERN_E2E=1`, about 8 minutes, and a
  decision on the proposed card 036. `fbf-cli` 010 needs a review of the studies before the decision. The review of
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) is the last step of the
  roadmap; until then, add to it any difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** the article tests, and then step 31 of the [order of work](docs/ROADMAP.md#order-of-work).

## Known test failures

- The full suite has none.
- `test_materialized_residency_tracks_slice_not_total`, a manual benchmark (`RUN_MEMORY_BENCH=1`), fails: the peak is
  417 MB and its limit 388 MB. It failed in the same way before card 019. The peak does not grow with the study.

## Environment notes

- A checkout without the research data fails in `tests/integration` and `tests/functional`: run `tools/fetch_data.py`.
  `tools/create-worktree.sh` does it.
- The full gated suite last passed on 2026-12-29, on commit `b522c79`, with card 033 merged. Time and memory are in
  [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- In the primary checkout, `mypy` also reads the ignored `private_data/` and reports three errors
  there. In a worktree it passes.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
