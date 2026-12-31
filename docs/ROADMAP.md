# Roadmap

One row per version. Open work is in [`improvements/`](../improvements/README.md);
the owner decides which version each card enters.

| Version | Contents | Status |
|---|---|---|
| 0.1 | Current development version (`0.1.0.dev0`); not published | in progress |

## Order of Work

The owner decides the order. Start a step only when the ones it needs are closed. Steps of
different repositories that do not depend on each other can run at the same time.

| Step | Card | Needs | Status |
|---:|---|---|---|
| 38 | `fbf-ui` 013: the owner tries the UI | | deferred |
| 39 | `fbf-core` [038](../improvements/038-break-down-unexplained-differences.md): break down the unexplained differences | | deferred to the end |
| 42 | `fbf-api` 008: optimize the database | | in progress |
| 43 | `fbf-core` [046](../improvements/046-review-documentation.md): review the documentation of every repository | | in progress |
| 44 | `fbf-core` [049](../improvements/049-refuse-ignored-settings.md): refuse the settings that a study would ignore | | proposed |
| 45 | `fbf-api` 009: say when there is no supervisor | | proposed |
| 46 | `fbf-cli` 012 and `fbf-ui` 017: delete runs | 42 | proposed |
| 47 | `fbf-ui` 015: serve without the development mode | | proposed |
| 48 | `fbf-api` 010: run all the batches with the same code of Core | | proposed |
| 49 | `fbf-core` [050](../improvements/050-one-kernel-for-constant-weights.md) and [051](../improvements/051-delete-unused-public-code.md), `fbf-api` 011, `fbf-ui` 016: smaller cleaning | | proposed |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
