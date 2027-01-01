# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** studies with a pension or contributions run about ten times faster, with equal results. Before that, 20 more studies show what Parts 20, 42, 49, and 52 conclude; the [methodology](docs/ERN_METHODOLOGY.md#4-article-experiments)
  says which one shows each experiment. Final targets share one simulation (D009), a run is not continued with other code of Core (D057),
  and the data hash leaves out the federal funds rate when a study does not read it (D001). 2,826 of 3,143
  published values are reproduced, and the rest have a [probable cause](docs/ERN_METHODOLOGY.md#what-is-left-and-why).
- **In progress:** nothing.
- **Waiting for the owner:** if [070](improvements/070-measure-the-workers-again.md), which measures the number of workers again, is approved.
- **After this update:** run `tools/fetch_data.py` for `v2` of the data. A database of an older version is upgraded when it is opened. Do not
  resume runs of the studies of the articles: run them again.
- **Decided:** two percentile rules, one for the studies and one to compare with the articles (D050). A configurable
  maximum LTV, 100 % by default, and a run that exceeds it fails (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** none is open. The [order of work](docs/ROADMAP.md#order-of-work) has the deferred ones.

## Known test failures

None that repeats. If the gate prints `FLAKY`, look for the `SystemError` of
[D053](docs/DECISIONS.md#d053-separate-engines-one-package) before another run deletes the logs.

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
- After changing Core, restart `fbf-api` and run the unfinished studies again: a run is not continued with other code (D057).
