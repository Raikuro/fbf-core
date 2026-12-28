# Handoff

Where things stand, newest entry first. The coordinator updates this file at the
end of each block and always before stopping. The entry format is in
`../superagente-web/docs/TEMPLATES.md`.

## 2026-12-28: completed improvement cards deleted

- **Done:** the cards for improvements 001 and 002 are deleted; both were done. The
  result of 001 is in D042. No product code changed.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Environment notes:**
  - `superagente-web` must be cloned next to this repository.
  - Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
    implementer.
  - Two old `git stash` entries exist. Do not drop them without the owner.
  - The local branch `orquestacion-agnostica` has no commits of its own.
  - The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
  - The full suite takes about 4 minutes with `tools/run-tests.sh -j 6` and more than
    9 minutes serially. `test_part52_workbook_exact_optimizer.py` alone takes about 75 s.
- **Next step:** the owner chooses new work or prepares release 0.1.

## 2026-12-28: no open improvements

- **Done:** the exact global optimum of the recovered Part 52 instance is proved
  (D042), which closes improvement 001. No product code changed. The full suite passes.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Environment notes:** in the newest entry.
- **Next step:** the owner chooses new work or prepares release 0.1.

## 2026-12-28: general instructions moved out

- **Done:** the workflow, templates, and agent CLI guide now live only in the
  private repository `superagente-web` (D041). No product code changed.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Environment notes:** in the newest entry.
- **Next step:** done; see the entries above.
