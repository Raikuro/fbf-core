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
| 44 | `fbf-core` [049](../improvements/049-refuse-ignored-settings.md): refuse the settings that a study would ignore | | approved |
| 45 | `fbf-api` 009: say when there is no supervisor | | approved |
| 46 | `fbf-cli` 012 and `fbf-ui` 017: delete runs | | approved |
| 47 | `fbf-ui` 015: serve without the development mode | | approved |
| 49 | `fbf-core` [051](../improvements/051-delete-unused-public-code.md): delete public code that nothing uses | | approved |
| 50 | `fbf-core` [050](../improvements/050-one-spending-kernel.md): use one kernel for every study that spends | 49 | approved |
| 51 | `fbf-api` 011: end the processes cleanly; `fbf-ui` 016: draw the charts without internet; `fbf-ui` 018: check the boundary with Core | | approved |
| 52 | `fbf-core` [052](../improvements/052-code-that-differs-from-the-documents.md): correct the profiler and the rules that the code does not follow | | proposed |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
