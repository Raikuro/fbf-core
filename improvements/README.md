# Improvements

One card per idea, task, or known defect. This is the only register of open
work. Copy the card format from `TEMPLATES.md` in the `superagente-web` repository.

Statuses: `proposed`, `approved`, `in progress`, `done`, `discarded`. Anyone may
propose a card; the owner approves it. A discarded card links to the decision
that explains why.

Delete a card once it is `done` or `discarded`; Git keeps its text. Numbers are not
reused.

| Card | Status | Priority |
|---|---|---|
| [003 - Persist policies without losing parameters](003-lossless-policy-persistence.md) | approved | high |
| [004 - Persist every planned-unit field](004-lossless-unit-persistence.md) | approved | high |
| [005 - Retry only SQLite lock errors](005-retry-only-lock-errors.md) | approved | low |

All three wait for the pending plan of how studies are persisted and which technologies
are used, to be made with an architecture review in a separate session.

The next number is 006.
