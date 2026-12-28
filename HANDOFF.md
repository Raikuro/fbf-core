# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** redundant tests removed, and documentation reduced to the current state
  with rules against unbounded growth (`AGENTS.md`, Documentation). No product code
  changed.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Next step:** the owner chooses new work or prepares release 0.1.

## Known test failures

None.

## Environment notes

- `superagente-web` must be cloned next to this repository.
- Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
  implementer.
- Two old `git stash` entries exist. Do not drop them without the owner.
- The local branch `orquestacion-agnostica` has no commits of its own.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes about 4 minutes with `tools/run-tests.sh -j 6`.
  `test_part52_workbook_exact_optimizer.py` alone takes about 75 s.
