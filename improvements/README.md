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
| [003 - Persist policies without losing parameters](003-lossless-policy-persistence.md) | discarded | high |
| [004 - Persist every planned-unit field](004-lossless-unit-persistence.md) | discarded | high |
| [005 - Retry only SQLite lock errors](005-retry-only-lock-errors.md) | discarded | low |
| [006 - Move the research data and fixtures out of the repository](006-separate-research-data.md) | approved | low |
| [019 - Remove SQLite Persistence from Core](019-remove-core-persistence.md) | done | medium |
| [020 - Split the Study Builder](020-split-study-builder.md) | approved | low |
| [035 - Remove the Unused Fields of the Monthly Result](035-remove-unused-monthly-fields.md) | proposed | low |

The order of work is in [`docs/ROADMAP.md`](../docs/ROADMAP.md#order-of-work). Cards 003 to
005 are not fixed on their own: `fbf-api` and 019 replace the code they describe.

The next number is 036.
