# Handoff

Where things stand, newest entry first. The coordinator updates this file at the
end of each block and always before stopping. The entry format is in
`../superagente-web/docs/TEMPLATES.md`.

## 2026-12-28: completed improvement cards deleted

- **Done:** the cards for improvements 001 and 002 are deleted; both were done. The
  result of 001 is in D042. No product code changed.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Environment notes:** as in the entries below.
- **Next step:** the owner chooses new work or prepares release 0.1.

## 2026-12-28: no open improvements

- **Done:** the exact global optimum of the recovered Part 52 instance is proved
  (D042), which closes improvement 001. No product code changed. The full suite passes.
- **In progress:** nothing.
- **Waiting for the owner:** nothing.
- **Environment notes:** the notes in the entries below still apply. The new test file
  takes about 75 s on its own; the full suite with `-j 6` still takes under 4 minutes.
- **Next step:** the owner chooses new work or prepares release 0.1.

## 2026-12-28: general instructions moved out

- **Done:** the workflow, templates, and agent CLI guide now live only in the
  private repository `superagente-web` (D041). No product code changed.
- **In progress:** nothing.
- **Waiting for the owner:** as in the entry below.
- **Environment notes:** `superagente-web` must be cloned next to this repository.
- **Next step:** as in the entry below.

## 2026-12-27: implementation moves to external agent CLIs

- **Done:** Claude Code coordinates and free-tier CLIs implement (D039). Routing,
  commands, and limits are in `../superagente-web/docs/AGENT_CLIS.md`. GitHub
  Discussions are enabled. No product code changed.
- **In progress:** nothing.
- **Waiting for the owner:** whether to approve improvement 001.
- **Environment notes:** quotas are in `../AGENT_AVAILABILITY.md`, outside Git.
  Read it before calling any implementer. The notes in the entry below still
  apply.
- **Next step:** as in the entry below.

## 2026-12-27: workflow adopted, gate passing on `main`

- **Done:** the shared agent workflow (D037), the Part 19/20 closure test
  (improvement 002), and the Part 52 stage 0 research records in `research/part52_global_optimality/`. No
  product code changed. LibreOffice is no longer needed (D038). The full gate
  passes.
- **CI:** runs only for releases (D040). The version is `0.1.0.dev0`.
- **In progress:** nothing.
- **Waiting for the owner:** whether to approve improvement 001.
- **Environment notes:**
  - Git still lists the worktree `fbf-core_wt_orquestacion-agnostica`, but its
    directory no longer exists. The local branch `orquestacion-agnostica` has no
    commits of its own.
  - Two old `git stash` entries exist. Do not drop them without the owner.
  - The `.venv` uses Python 3.14, while CI uses 3.13.
  - The full suite takes about 4 minutes with `tools/run-tests.sh -j 6` and more
    than 9 minutes serially.
- **Next step:** the owner chooses the next improvement.
