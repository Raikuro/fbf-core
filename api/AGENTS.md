# AGENTS.md — fbf-api Agent Guide

This folder is the package `fbf-api`: the service that runs studies in the background and stores
their results. The [guide of the repository](../AGENTS.md) applies here too; this file adds what only the service
needs, and wins for it where they differ. See [`README.md`](README.md) to install and use it, and
[`ARCHITECTURE.md`](ARCHITECTURE.md) for its design.

---

## Package Identity

| Property | Value |
|----------|-------|
| Package name | `fbf-api` |
| Root namespace | `fbf.api` |
| Runtime dependencies | `fbf-core`, `fastapi`, `uvicorn`, `psycopg[binary]`, `psycopg-pool` |
| Python requirement | ≥ 3.14, on Linux |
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
api/tools/check.sh                             # lint, types, then every test file (-j 2)
api/tools/check.sh tests/contract              # lint and types with selected tests
api/tools/run-tests.sh -j 4 tests/integration  # tests only
```

The paths of the tests are relative to `api/`. Both scripts test the `api/src/` and the `src/` of this checkout,
with the virtual environment `api/.venv` of this checkout or of the primary one. It is not the `.venv` of Core, whose
tests must pass without FastAPI, Docker, or PostgreSQL. The tests read the studies and the data of Core.

---

## Documentation

| Question | Authority |
|----------|-----------|
| Current code behavior | Code + tests |
| Intended architecture | `api/ARCHITECTURE.md` |
| Decisions and rejected alternatives | `api/docs/DECISIONS.md`, with their own numbers |
| Installation and use | `api/README.md` |
| HTTP requests and answers | `/docs` of the running server |

The plan, the handoff, and the cards are those of the repository.
