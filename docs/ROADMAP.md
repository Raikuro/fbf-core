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
| 40 | `fbf-core` [047](../improvements/047-remove-work-outside-the-kernels.md): remove the work outside the kernels | | in progress |
| 41 | `fbf-core` [048](../improvements/048-review-architecture.md), `fbf-api` 007, `fbf-cli` 011, `fbf-ui` 014: review the architecture | | approved |
| 42 | `fbf-api` 008: optimize the database | 40 | approved |
| 43 | `fbf-core` [046](../improvements/046-review-documentation.md): review the documentation of every repository | 40, 41 | approved |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
