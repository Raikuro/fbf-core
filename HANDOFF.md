# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** `fbf-ui` 019 and `fbf-api` 016. The cards that were not approved were checked against the eight articles: 056, 057, and 058 are corrected, and 060 is new.
- **In progress:** `fbf-api` 015, in the worktrees `fbf-{api,cli,ui}_wt_api-015`; 060, in `fbf-core_wt_core-060`; `fbf-cli` 013, in `fbf-cli_wt_cli-013`.
- **Waiting for the owner:** 057, with a question about D053, and 059.
- **Approved, in this order:** 060, `fbf-cli` 013, 056, 058, `fbf-ui` 020, and `fbf-api` 014, after the other cards: the clients stop using Core, and then Core and the service may share a repository, as two packages.
- **Decided:** two percentile rules, one for the studies and one to compare with the articles (D050). A configurable
  maximum LTV, 100 % by default, and a run that exceeds it fails (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** finish `fbf-api` 015, the approved cards, and then step 56 of the [order of work](docs/ROADMAP.md#order-of-work).
  Steps 38 and 39 are deferred.

## Known test failures

None.

## Environment notes

- A checkout without the research data fails in `tests/integration` and `tests/functional`: run `tools/fetch_data.py`.
  `tools/create-worktree.sh` does it.
- The gate last passed on 2026-12-31. The full gated suite last passed on 2026-12-30, with the memory benchmark (`RUN_MEMORY_BENCH=1`). Time and memory are in
  [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- Ruff and mypy have a fixed version in `pyproject.toml`, the same in every repository. Change it in all of them at once.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
