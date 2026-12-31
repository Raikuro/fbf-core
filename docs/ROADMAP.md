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
| 53 | `fbf-core` [053](../improvements/053-required-numpy-and-numba.md): require NumPy and Numba, and make the dependencies clear | | approved |
| 54 | `fbf-core` [054](../improvements/054-review-what-to-join.md): review what to join and what to keep abstract, in every repository | 53 | approved |
| 55 | `fbf-api` 012: evaluate running the application in Docker | 53 | approved |
| 57 | `fbf-api` 013: choose the disk of the database | | approved |
| 56 | `fbf-core` [055](../improvements/055-review-every-statement.md): check every statement of the documents | 54 and its approved changes, 55, 57 | approved |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
