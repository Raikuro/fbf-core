# AGENTS.md — fbf-core Agent Guide

This is the standalone `fbf-core` repository: simulation engine, research
library, and ERN oracle. See [`README.md`](README.md) for project overview and
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for workflows.

---

## Repository Identity

| Property | Value |
|----------|-------|
| Package name | `fbf-core` |
| Root namespace | `fbf.core` |
| Third-party runtime dependencies | **Zero** |
| Python requirement | ≥ 3.13 |

---

## Absolute Rules

1. **Never import from any CLI package.**
2. **Never add a third-party runtime dependency** to `[project] dependencies`
   in `pyproject.toml`. Dev dependencies are exempt.
3. **Monetary values use `decimal.Decimal`.** Never use `float` for `Money`
   objects or monetary domain operations. Derived statistical metrics may use
   other numeric representations where explicitly appropriate.
4. **The domain layer must remain pure.** `fbf.core.domain` must never import
   from `fbf.core.execution`, `fbf.core.study`, `fbf.core.optimization`,
   `fbf.core.persistence`, or any CLI package.
5. **`fbf.core.execution` must never import `fbf.core.optimization`.**
6. **No legacy imports** (`engine.*`, `research.*`, `infrastructure.*`, old
   `cli.*`) may appear in any production source file.
7. **Do not add `argparse`, `sys.argv`, or presentation logic to Core.**
8. **Do not modify `tests/functional/ern/` constants** without updating the
   canonical ERN acceptance matrix and obtaining explicit user approval.
9. **Datasets are external to the wheel.** Never embed datasets or hardcode
   dataset paths; discovery is explicit via `data_dir` (see `DATASETS.md`).
10. **No machine-specific absolute paths** (`/tmp/`, `/home/`, `/Users/`,
    `C:\`) in `src/` or `tests/`; tests use `tmp_path`.
11. **No Core test uses a consumer.** Tests run studies through the Core API, never
    through a CLI, an UI, or another repository.

---

## Public API Tiers

| Tier | Modules | Who may import |
|------|---------|----------------|
| Tier 1 | `fbf.core` (root `__init__`) | All consumers |
| Tier 2 | `fbf.core.domain`, `fbf.core.domain.model`, `fbf.core.domain.policies`, `fbf.core.study`, `fbf.core.execution`, `fbf.core.optimization`, `fbf.core.persistence`, `fbf.core.research` | CLI and Core |
| Tier 3 | All other submodules | Core tests only — never consumer production code. Consumer tests may use an explicitly documented allow-list. |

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

The full suite skips heavyweight E2E by default. Routine validation must not
set `RUN_ERN_E2E`.

### Heavyweight ERN Workloads

Canonical E2E and research-validation suites live in `tests/functional/ern/`
and are controlled by `RUN_ERN_E2E=1`. They are manual verification tools, not
part of routine validation. Do not run them with E2E variables during ordinary
changes. Commands are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).

---

## How Work Is Done

The general way of working is in the private repository
[`Raikuro/superagente-web`](https://github.com/Raikuro/superagente-web), cloned
next to this one:

* `../superagente-web/docs/WORKFLOW.md`: roles, work cycle, integration, releases
* `../superagente-web/docs/AGENT_CLIS.md`: external agent CLIs
* `../superagente-web/docs/TEMPLATES.md`: formats

If it is missing, run `gh repo clone Raikuro/superagente-web ../superagente-web`.
Without access, the rules in this file are enough to contribute. Read only the
document the task needs. This file wins where they differ. Read
[`HANDOFF.md`](HANDOFF.md) before starting.

### Worktrees and commits

* One worktree and branch per task: `tools/create-worktree.sh <task>`. `main` is
  only for integration and stays clean.
* Workers make small steps on their own branch. External CLI workers do not
  commit; the coordinator reviews and commits. Only the coordinator merges to
  `main` and pushes, once the owner has approved the task and the gate shows no
  new failures.
* Never amend, rebase, force-push, or otherwise rewrite shared history without
  the owner's explicit authorization. The same applies to tags and releases.
* Never use `git stash`.
* At most two or three agents build or test at once across all FBF
  repositories. Run the full suite alone.
* When a change spans repositories, integrate `fbf-core` first, then test each
  consumer against it.
* The version is in `pyproject.toml` and in the package's `__version__`; change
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
* Functional: `tests/functional/` (public Core API; canonical ERN scenarios in
  `tests/functional/ern/`)
* Contract: `tests/contract/`
* Benchmarks: `tests/benchmarks/`

---

## Breaking API Changes

Breaking changes to Tier 1 or Tier 2 API require a Core minor version increment
and corresponding consumer dependency-pin updates.

---

## Documentation

| Question | Authority |
|---|---|
| Current behaviour | Code + tests |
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

### Repository state

Inspect the actual repository before changing it. Do not rely on conversation
history in place of files, tests, Git state, or configuration.

### Specification divergence

If implementation conflicts with documented intent, stop and identify the
discrepancy. Do not silently redefine intended behaviour.

### Corrections

A correction that closes a specification/behaviour gap requires explicit
approval. After approval, reconcile the specification editorially; do not
rewrite history to erase the divergence.

### YAGNI

Do not add abstractions, extension points, hooks, strategies, callbacks, or
generic interfaces for hypothetical future consumers. A current requirement or
approved architectural need must justify them.

### Validation

Validate changes against the resulting repository state. Run the relevant tests
and quality gates before committing.

### Open work

`improvements/` is the only register of open work. Record the owner's ideas
immediately. Record a defect only when it is verified and specific enough for
another contributor to act on, with its source, current limitation, trigger, and
acceptance criteria.

Do not record session notes, environment incidents, permanent non-goals, or
accepted limitations as cards. Mark a card `done` only when its acceptance
criteria are met and reviewed. If work is cancelled, record why in
`docs/DECISIONS.md` and mark the card `discarded`. Then delete the card.

---

## Past Failures

| What happened | Rule |
|---|---|
| A shared editable install makes a bare `pytest` in a worktree import the primary checkout | Run tests through `tools/run-tests.sh` |
