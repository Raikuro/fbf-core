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
| 35 | `fbf-cli` 010: compare large runs with less memory | | approved |
| 44 | `fbf-core` [044](../improvements/044-buy-and-hold-with-the-fixed-real-rules.md): buy and hold with the rules of the fixed real rate | | approved |
| 45 | `fbf-core` [045](../improvements/045-one-set-of-rules-for-every-policy.md): one set of rules for every policy | 44 | approved |
| 42 | `fbf-core` [042](../improvements/042-invest-with-a-fixed-loan.md): invest with fixed loans | 45 | approved |
| 43 | `fbf-core` [043](../improvements/043-variable-rate-loans.md): loans with a variable rate | 42 | approved |
| 38 | `fbf-ui` 013: the owner tries the UI | | deferred |
| 39 | `fbf-core` [038](../improvements/038-break-down-unexplained-differences.md): break down the unexplained differences | | deferred to the end |

The owner has decided not to publish 0.1 for now.

The service, `fbf-api`, runs and stores studies. `fbf-cli` and `fbf-ui` are its clients.
