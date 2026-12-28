# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** simplification of Core without changing results: unused Numba kernels
  removed, the study builder split by section, and the four Numba executors unified on
  shared modules (`_numba_results.py`, `_market_cache.py`, `_debt_execution.py`).
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Next step:** a separate session to review the architecture and plan how studies are
  persisted and with which technologies, SQLite included. Cards 003 to 005 in
  `improvements/` hold the verified defects and wait for that plan. The persistence layer
  has duplicated code that was left alone for the same reason: `_save_policy` repeats
  `_serialize_policy`, attempt validation is repeated three times, `serializers.py`
  repeats repository functions, and `load_execution_result` has its own unit-to-context
  translation next to `execution/_unit_context.py`.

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
