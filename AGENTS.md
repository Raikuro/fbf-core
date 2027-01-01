# AGENTS.md — fbf-core Agent Guide

This repository is one package: the service `fbf-api`, in `fbf.api`, which runs studies in the background and stores their
results, and its simulation engine, in `fbf.core`. These documents call them "the service" and "Core". The code that only checks the articles is test support, in
`tests/support/ern/`. See [`README.md`](README.md) for project overview and
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for workflows.

---

## Package Identity

| Property | Value |
|----------|-------|
| Package name | `fbf-core` |
| Namespaces | `fbf.core`, the engine, and `fbf.api`, the service |
| Command | `fbf-api` |
| Runtime dependencies | NumPy and Numba in `fbf.core`; FastAPI, Uvicorn, and psycopg in `fbf.api` (see `pyproject.toml`) |
| Python requirement | ≥ 3.14, on Linux |

---

## Absolute Rules

1. **Never import a client** (`fbf.cli`, `fbf.ui`), and never import `fbf.api` from `fbf.core`.
2. **Never add another third-party runtime dependency** to `[project] dependencies`
   in `pyproject.toml` without the owner's approval.
   Dev dependencies are exempt.
3. **Monetary values use `decimal.Decimal`.** Never use `float` for `Money`
   objects or monetary domain operations. Derived statistical metrics may use
   other numeric representations where explicitly appropriate.
4. **The domain layer must remain pure.** `fbf.core.domain` must never import
   from `fbf.core.execution`, `fbf.core.study`, `fbf.core.optimization`, or
   the service.
5. **`fbf.core.execution` must never import `fbf.core.optimization`.**
6. **No legacy imports** (`engine.*`, `research.*`, `infrastructure.*`, old
   `cli.*`) may appear in any production source file.
7. **Do not add `argparse`, `sys.argv`, or presentation logic to Core.**
8. **Do not modify the ERN constants** of `tests/functional/ern/` and
   `tests/support/ern/constants.py` without updating the canonical ERN acceptance
   matrix and obtaining explicit user approval.
9. **Datasets are external to the wheel and Core repository.** Never embed
   datasets or hardcode dataset paths; discovery is explicit via `data_dir`
   (see `DATASETS.md`). Obtain this repository's pinned research data with
   `python tools/fetch_data.py`.
10. **No machine-specific absolute paths** (`/tmp/`, `/home/`, `/Users/`,
    `C:\`) in `src/` or `tests/`; tests use `tmp_path`.
11. **No test outside `tests/api/` uses the service.** They run studies through the Core API, and need no
    database. No test uses a client or another repository.

For the service:

1. **Import only the public API of Core**: Tier 1 and the Tier 2 modules that
   `tests/api/contract/test_boundaries.py` lists. If something is missing, add it to Core.
2. **No financial calculation.** It belongs to Core.
3. **No SQL in the HTTP routes.**
4. **Money is `numeric` in the database and a string in JSON.** Never `float`.
5. **Never store or log the database password.**

---

## Public API Tiers

| Tier | Modules | Who may import |
|------|---------|----------------|
| Tier 1 | `fbf.core` (root `__init__`) | The service |
| Tier 2 | `fbf.core.domain`, `fbf.core.domain.model`, `fbf.core.domain.policies`, `fbf.core.study`, `fbf.core.execution`, `fbf.core.optimization` | The service with explicit need, and Core |
| Tier 3 | All other submodules | Core tests only — never the service |

---

## Quality Gate

Run from the task's worktree before handing over a branch:

```bash
tools/check.sh                      # lint, types, then every test file (-j 2)
tools/check.sh tests/contract       # lint and types with selected tests
tools/run-tests.sh -j 4 tests/unit  # tests only
```

`tools/check.sh` runs `ruff check .`, `mypy --strict .`, and
`tools/run-tests.sh`, and stops at the first failure. The test runner writes one
log per file to `build/test-logs/` and retries failures once. Both scripts test
this checkout's `src/`, even though the shared `.venv` has an editable install
of the primary checkout. A bare `pytest` in a worktree would test the primary
checkout instead.

The tests of the service, in `tests/api/`, use a real PostgreSQL server, which starts empty and is removed at the end, so they need
Docker. The others do not.

The full suite skips heavyweight E2E by default. Routine validation must not
set `RUN_ERN_E2E`.

### Heavyweight ERN Workloads

Canonical E2E and research-validation tests are mostly in `tests/functional/ern/`,
with a few in `tests/integration/`. `RUN_ERN_E2E=1` enables them. They are
manual verification tools, not part of routine validation. Do not run them with
E2E variables during ordinary changes. Commands are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).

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
* When a change also needs a client,
  integrate this repository first, then test the client against it.
* The version is in `pyproject.toml` and in `__version__` of `fbf.core`; change
  both together.

### Language

Repository content is in English, including file and folder names, comments, and
commits. Talk to the owner in Spanish. Files are UTF-8.

### Prohibited

* Showing or copying secrets, or committing private data (`private_data/`,
  `.env_agents`).
* Killing processes or deleting files that are not yours.
* Weakening or deleting tests to make them pass. Code that production does not
  use has no tests: delete such code together with its tests. A test that checks
  production is never deleted; rewrite it against the production path.

### If the owner says STOP (or PARA)

Stop. Record the state in `HANDOFF.md` and do nothing else first.

---

## Adding a New Public Symbol

1. Implement in the appropriate subpackage.
2. Export from the subpackage `__init__.py`.
3. If Tier 1, add it to `src/fbf/core/__init__.py` and `__all__`.
4. Update `test_public_facade_symbols` in
   `tests/contract/test_core_boundaries.py`.
5. Run `mypy --strict .` and `ruff check .`.

## Adding a New Test

* Unit: `tests/unit/<layer>/test_<module>.py`
* Integration: `tests/integration/`
* Functional: `tests/functional/` (whole studies; canonical ERN scenarios in
  `tests/functional/ern/`)
* Contract: `tests/contract/`
* Service: `tests/api/`, with the same levels
* Benchmarks: `tests/benchmarks/`
* Unit and contract tests never need research data. Integration and functional
  tests may require it and fail clearly during collection if it is missing or
  does not match the pin.

---

## Breaking API Changes

Breaking changes to Tier 1 or Tier 2 API require a Core minor version increment.
The service changes with it, in the same commit.

---

## Documentation

| Question | Authority |
|---|---|
| Current behaviour | Code + tests |
| HTTP requests and answers | `/docs` of the running server |
| Installation and use of the service | `README.md` |
| Intended architecture and system invariants | `ARCHITECTURE.md` |
| Domain model, policies, and domain invariants | `docs/DOMAIN.md` |
| Design rationale, design-level rejected approaches, and non-goals | `docs/DESIGN.md` |
| Durable decisions, accepted limitations, and decision-specific rejected alternatives | `docs/DECISIONS.md` |
| ERN methodology, anchors, and acceptance categories | `docs/ERN_METHODOLOGY.md` |
| Dataset distribution, sources, provenance, and frozen artifacts | `DATASETS.md` |
| Articles reproduced, their author, and credits | `docs/REFERENCES.md` |
| Development, regeneration, and validation workflows | `docs/DEVELOPMENT.md` |
| Profiling and timing instrumentation | `docs/PROFILING.md` |
| Open work: ideas, tasks, and known defects | `improvements/` |
| Plan by version | `docs/ROADMAP.md` |
| Current state and next step | `HANDOFF.md` |
| Way of working and templates | `superagente-web` repository (private) |
| Project overview and documentation index | `README.md` |

Documentation describes only the current state. Git keeps the past. These rules
stop documents from growing without limit, and they win over the general guides:

* **Rewrite, do not append.** When something changes, edit the text that described
  it. Do not leave "formerly", "superseded", "retired", or "corrected" notes.
* **`docs/DECISIONS.md` holds only decisions in force.** Rewrite a changed decision
  in place, under the same number, and delete one that no longer applies.
* **`HANDOFF.md` holds one current state**, not a list of dated entries.
* **`improvements/` holds only open cards.** Delete a finished or discarded card.
* **One home per fact**, given by the table above. Everywhere else, link to it.
* **Evidence stays in fixtures, contracts in docstrings.** Documents state the
  conclusion and link to the file. Do not narrate what each test covers.
* **Do not add** audits, completed roadmaps, progress snapshots, implementation
  reports, session notes, or investigation diaries.
* **Tests must not check the wording of documents.**

A prohibition still in force, an accepted limitation, or a rejected alternative is
current information: keep it, in one sentence if possible.

---

## Engineering Rules

The full rules are in the shared `WORKFLOW.md`. In short:

* Inspect the files, tests, and Git state before changing anything.
* If the code and the documented intent disagree, stop and say so. Do not silently
  redefine the intent.
  A correction that closes the gap needs the owner's explicit approval.
* Do not add abstractions, extension points, or generic interfaces for
  hypothetical future needs.
* Run the affected tests and the quality gate before committing.
* `improvements/` is the only register of open work. Record a defect only when it is
  verified and specific enough for another contributor to act on.

---

## Past Failures

| What happened | Rule |
|---|---|
| A shared editable install makes a bare `pytest` in a worktree import the primary checkout | Run tests through `tools/run-tests.sh` |
