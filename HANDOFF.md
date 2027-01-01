# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** 057, one executor for the debt studies; 058, the code that nothing used; `fbf-api` 014: the service reads the studies, and the clients do not install Core (D055); 059, 056, 060; `fbf-ui` 019 and 020, `fbf-api` 015 and 016, and `fbf-cli` 013.
- **In progress:** 055. Done in `fbf-api` and `fbf-data`; in branches `v0.1-docs-055` of `fbf-cli` and `fbf-ui`, to integrate; the documents of Core
  are in the worktrees `fbf-core_wt_docs-055*`, one for the articles. Then the second reviewer and the sample of 30.
- **Waiting for the owner:**
  - Join `fbf-core` and `fbf-api` in one GitHub repository, as two packages? It changes the repositories in GitHub, so it was not done. Only the service uses Core now.
  - Delete `CpuProfiler` and `MemoryProfiler`, which nothing uses? It was asked to ask first.
- **Approved:** 055.
- **After this update:** a running `fbf-api` must be restarted for the new routes. Runs made before card 060 have no states at the start.
- **Decided:** two percentile rules, one for the studies and one to compare with the articles (D050). A configurable
  maximum LTV, 100 % by default, and a run that exceeds it fails (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** the approved cards, and then step 56 of the [order of work](docs/ROADMAP.md#order-of-work).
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
