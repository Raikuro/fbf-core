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
| 40 | `fbf-core` [039](../improvements/039-memory-estimate-on-other-computers.md): memory estimate too low on other computers | | approved, first |
| 33 | `fbf-api` 006: drawdowns and mean wealth of each configuration | | approved |
| 34 | `fbf-ui` 010: compare configurations and runs (P13) | 33 | approved |
| 35 | `fbf-cli` 010: compare large runs with less memory | 33 | approved |
| 36 | `fbf-ui` 011: export results (P14) | | approved |
| 37 | `fbf-ui` 012: small end-to-end tests (P15) | 34, 36 | approved |
| 38 | `fbf-ui` 013: the owner tries the UI | | deferred |
| 39 | `fbf-core` [038](../improvements/038-break-down-unexplained-differences.md): break down the unexplained differences | | deferred to the end |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
