# Roadmap

One row per version. Open work is in [`improvements/`](../improvements/README.md);
the owner decides which version each card enters.

| Version | Contents | Status |
|---|---|---|
| 0.1 | Current development version (`0.1.0.dev0`); not published | in progress |

## Order of Work

The owner decides the order. Start a step only when the ones it needs are closed. Steps of
different repositories that do not depend on each other can run at the same time.

### Block 2: Prepare

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 15 | [Core 015](../improvements/015-cohort-batches.md) | Allows a run to stop and resume | - |
| 16 | [Core 016](../improvements/016-estimate-memory.md) | Sets batches and workers | 015 |
| 17 | [Core 011](../improvements/011-shared-success-grid.md) | First real test of the batches | 015 |
| 18 | [Core 032](../improvements/032-withdrawal-frequency-ignored.md) | Changes the stored definition, so it goes before anything stores one | - |

### Block 3: Service

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 19 | [Core 018](../improvements/018-store-runs-postgresql.md) | Tables for runs, batches, and results | 032 |
| 20 | [Core 017](../improvements/017-create-fbf-api.md) | Queue, workers, states, and resume | 015, 016, 018 |

### Block 4: Consumers

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 21 | CLI 008 | The simplest client proves the API | Core 017 |
| 22 | CLI 007 | Only what is left after 008 | CLI 008 |
| 23 | UI 007 | The UI stops running and storing studies | Core 017 |
| 24 | UI 006 | Board of runs | UI 007 |
| 25 | UI 003 | Check first whether it still applies | UI 007 |
| 26 | UI 004 | Page texts | UI 006 |
| 27 | UI 005 | Charts read from the new API | UI 007 |

### Block 5: Clean up

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 28 | [Core 019](../improvements/019-remove-core-persistence.md) | Closes 003 to 005 | CLI 008, UI 007 |
| 29 | [Core 020](../improvements/020-split-study-builder.md) | Easier when nothing else changes it | - |
| 30 | [Core 006](../improvements/006-separate-research-data.md) | Not urgent | - |

### Block 6: Last review

| Step | Work | Why here | Needs |
|---:|---|---|---|
| 31 | Go through [`UNEXPLAINED_DIFFERENCES.md`](UNEXPLAINED_DIFFERENCES.md) again, then the owner reviews what is left | The earlier steps may explain some of them | All the others |

Steps 19 and 20 are done together: creating the repository is the first part of 017.

The [article tests](DEVELOPMENT.md#5-functional-validation) run again after blocks 2 and 5, because both change how studies
are built. Core 003 to 005 have no step: 019 closes them.
