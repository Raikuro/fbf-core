# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** the service and the engine are one package, with one environment, gate, and set of documents (D055).
- **In progress:** nothing.
- **Waiting for the owner:** whether to publish `v2` of `fbf-data` with the data of the articles (064).
- **After this update:** start `fbf-api` from the root, with `.venv` and `.env`. `api/` no longer exists. Runs made before card 060 have no states at the start.
- **Decided:** two percentile rules, one for the studies and one to compare with the articles (D050). A configurable
  maximum LTV, 100 % by default, and a run that exceeds it fails (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** [064](improvements/064-own-data-files-in-a-study.md), approved. Then 038, which uses the same data; its findings are in the branch `v0.1-038-unexplained`,
  from before the service moved, so merge `main` into it first. The [order of work](docs/ROADMAP.md#order-of-work) has the deferred steps.

## Known test failures

None that repeats. If the gate prints `FLAKY`, look for the `SystemError` of [062](improvements/062-rare-systemerror-of-numba.md)
before another run deletes the logs.

## Environment notes

- A checkout without the research data fails in `tests/integration` and `tests/functional`: run `tools/fetch_data.py`.
  `tools/create-worktree.sh` does it.
- The gate last passed on 2027-01-01. The full gated suite last passed on 2027-01-01, with the memory benchmark (`RUN_MEMORY_BENCH=1`). Time and memory are in
  [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- Ruff and mypy have a fixed version in `pyproject.toml`, the same in every repository. Change it in all of them at once.
- The `.venv` and CI use Python 3.14, the only version that is tested. CI runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
- On the owner's computer `.env` puts the database in a directory of the SATA SSD (D064). It is empty, and stopped.
- On the owner's computer a VPN takes the route to the ports that Docker publishes. This is why PostgreSQL uses
  the network of the computer and listens on 127.0.0.1.
- The version of Core does not change during development, so a run does not notice a change in its code. The
  comparison of outcomes in a trajectory does (D057). After changing Core, do not resume a run: run the study again.
