# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** a fixed real rate also runs with annual withdrawals, except with buy and hold, which is refused
  ([why](docs/DOMAIN.md#withdrawalpolicy)).
- **In progress:** nothing.
- **Waiting for the owner:** the decisions of card [045](improvements/045-one-set-of-rules-for-every-policy.md), and if it
  goes before 042, as proposed.
- **Decided:** two percentile rules, one for the studies and one to compare with the articles (D050). A configurable
  maximum LTV, 100 % by default, and a run that exceeds it fails (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** step 44 of the [order of work](docs/ROADMAP.md#order-of-work), card 044, and then 42 and 43. Step 35,
  card 010 of `fbf-cli`, does not depend on them.

## Known test failures

None.

## Environment notes

- A checkout without the research data fails in `tests/integration` and `tests/functional`: run `tools/fetch_data.py`.
  `tools/create-worktree.sh` does it.
- The full gated suite last passed on 2026-12-30, with the memory benchmark (`RUN_MEMORY_BENCH=1`). Time and memory are in
  [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- In the primary checkout, `mypy` also reads the ignored `private_data/` and reports three errors
  there. In a worktree it passes.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes from 40 seconds to 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
