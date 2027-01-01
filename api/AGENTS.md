# AGENTS.md — fbf-api Agent Guide

This is the standalone `fbf-api` repository: the service that runs studies in the background and stores
their results. See [`README.md`](README.md) to install and use it, and
[`ARCHITECTURE.md`](ARCHITECTURE.md) for its design.

---

## Repository Identity

| Property | Value |
|----------|-------|
| Package name | `fbf-api` |
| Root namespace | `fbf.api` |
| Runtime dependencies | `fbf-core`, `fastapi`, `uvicorn`, `psycopg[binary]`, `psycopg-pool` |
| Python requirement | ≥ 3.13, on Linux |
| Console entry point | `fbf-api` |

---

## Absolute Rules

1. **Never import a client** (`fbf.cli`, `fbf.ui`).
2. **Import only the public API of Core**: Tier 1 and the Tier 2 modules that
   `tests/contract/test_boundaries.py` lists. If something is missing, add it to Core.
3. **No financial calculation here.** It belongs to `fbf-core`.
4. **No SQL in the HTTP routes.**
5. **Money is `Decimal`**, `numeric` in the database, and a string in JSON. Never `float`.
6. **Never store or log the database password.**
7. **No machine-specific absolute paths** in `src/` or `tests/`.

---

## Quality Gate

Run from the task's worktree before handing over a branch. It needs Docker, because the tests use a real
PostgreSQL server, which starts empty and is removed at the end:

```bash
tools/check.sh                             # lint, types, then every test file (-j 2)
tools/check.sh tests/contract              # lint and types with selected tests
tools/run-tests.sh -j 4 tests/integration  # tests only
```

Both scripts test this checkout's `src/`, even though the shared `.venv` has an editable install of the
primary checkout. The tests read the studies and the data of `fbf-core`, which must be next to this
repository. If the data is missing, run `../fbf-core/tools/fetch_data.py` with Python.

---

## How Work Is Done

The general way of working is in the private repository
[`Raikuro/superagente-web`](https://github.com/Raikuro/superagente-web), which
`~/.superagente` links to:

* `~/.superagente/docs/WORKFLOW.md`: roles, work cycle, integration, releases
* `~/.superagente/docs/AGENT_CLIS.md`: subagents and external agent CLIs
* `~/.superagente/docs/TEMPLATES.md`: formats

If it is missing, follow "Set Up a Computer" in that repository's `README.md`.
Without access, the rules in this file are enough to contribute. Read only the
document the task needs. This file wins where they differ. Read
[`HANDOFF.md`](HANDOFF.md) before starting.

### Worktrees and commits

* One worktree and branch per task: `tools/create-worktree.sh <task>`. `main` is
  only for integration and stays clean.
* A change is merged to `main` only once the owner has approved the task and the
  gate shows no new failures.
* Never amend, rebase, force-push, or otherwise rewrite shared history without
  the owner's explicit authorization. The same applies to tags and releases.
* Never use `git stash`.
* When a change spans repositories, integrate `fbf-core` first, then test each
  consumer against it.
* The version is in `pyproject.toml` and in the package's `__version__`; change
  both together.
* Consumers test against the primary Core checkout by default. To test against
  a Core worktree, set `FBF_CORE_SRC=../fbf-core_wt_<task>/src`.

### Language

Repository content is in English, including file and folder names, comments, and
commits. Talk to the owner in Spanish. Files are UTF-8.

### Prohibited

* Showing or copying secrets, or committing private data (`private_data/`,
  `.env_agents`).
* Killing processes or deleting files that are not yours.
* Weakening or deleting tests to make them pass.

### If the owner says STOP (or PARA)

Stop. Record the state in `HANDOFF.md` and do nothing else first.

---

## Documentation

| Question | Authority |
|----------|-----------|
| Current code behavior | Code + tests |
| Intended architecture | `ARCHITECTURE.md` |
| Decisions and rejected alternatives | `docs/DECISIONS.md` |
| Plan by version | `docs/ROADMAP.md` |
| Current state and next step | `HANDOFF.md` |
| Open work: ideas, tasks, and known defects | `improvements/` |
| Installation and use | `README.md` |
| HTTP requests and answers | `/docs` of the running server |
| Way of working and templates | `superagente-web` repository (private) |

Documentation describes only the current state. Git keeps the past.

* **Rewrite, do not append.** When something changes, edit the text that described it.
* **`HANDOFF.md` holds one current state**, not a list of dated entries.
* **`improvements/` holds only open cards.** Delete a finished or discarded card.
* **One home per fact**, given by the table above. Everywhere else, link to it.
* **Do not add** reports, audits, progress snapshots, or session notes.
* **Tests must not check the wording of documents.**

---

## Past Failures

| What happened | Rule |
|---|---|
| A shared editable install makes a bare `pytest` in a worktree import the primary checkout | Run tests through `tools/run-tests.sh` |
