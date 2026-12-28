# 018 - Store Runs in PostgreSQL

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 003 to 005, 014, 017, 019

## Motivation
The size problem is what we store, not the engine. Measured on 2026-12-28, a stored
30-year unit takes about 415 KB, because each month repeats the market data as JSON. The
313,020-unit grid would take about 195 GB. A synthetic table with only the outcome of each
of those units took 15 MB in SQLite.

## Proposal
Store the study definition, the run, its batches, and one compact row of outcomes for each
unit. Calculate monthly trajectories again when somebody asks for them, for one
configuration at a time.

Use PostgreSQL, owned only by `fbf-api`, for the data and the queue. Several workers can take
batches and write at once.

Alternatives rejected: SQLite, which is enough for the volume but allows one writer at a
time; DuckDB and Parquet, which do not suit a queue or frequent small writes.

## Risks
- PostgreSQL needs a running service. Provide a Docker configuration with fixed versions.
- Trajectories took about 0.7 s for 100 units of 30 years, so large requests must be limited or run in the background.
- A trajectory calculated by another Core version may differ. Check its final wealth against the stored one.
- Existing databases are not migrated: studies must be run again. Never delete the old files.

## Tests
- Round trip of every article study.
- Two workers never take the same batch.
- A recalculated trajectory matches its stored outcome.

## Acceptance criteria
- [ ] The choice of PostgreSQL is recorded in a decision of `fbf-api`
- [ ] The complete grid is stored, with its size recorded
- [ ] Integration tests run against PostgreSQL

## Notes
The owner chose PostgreSQL on 2026-12-28.
