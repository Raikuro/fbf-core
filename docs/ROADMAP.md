# Roadmap

One row per version. Open work is in [`improvements/`](../improvements/README.md);
the owner decides which version each card enters.

| Version | Contents | Status |
|---|---|---|
| 0.1 | Current development version (`0.1.0.dev0`); not published | in progress |

## Order of Work

The owner decides the order. Start a step only when the ones it needs are closed. Steps of
different repositories that do not depend on each other can run at the same time.

### Block 4: Consumers

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 24 | UI 006 | Board of runs | - |
| 25 | UI 003 | It no longer applies: the UI has no data directory. The owner discards it | - |
| 26 | UI 004 | Page texts | UI 006 |
| 27 | UI 005 | Charts read from the new API | - |

### Block 5: Clean up

| Step | Card | Why here | Needs |
|---:|---|---|---|
| 28 | [Core 019](../improvements/019-remove-core-persistence.md) | Closes 003 to 005 | - |
| 29 | [Core 020](../improvements/020-split-study-builder.md) | Easier when nothing else changes it | - |
| 30 | [Core 006](../improvements/006-separate-research-data.md) | Not urgent | - |

### Block 6: Last review

| Step | Work | Why here | Needs |
|---:|---|---|---|
| 31 | Go through [`UNEXPLAINED_DIFFERENCES.md`](UNEXPLAINED_DIFFERENCES.md) again, then the owner reviews what is left | The earlier steps may explain some of them | All the others |

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.

The [article tests](DEVELOPMENT.md#5-functional-validation) run again after block 5, because it
changes how studies are built. Core 003 to 005 have no step: 019 closes them.
