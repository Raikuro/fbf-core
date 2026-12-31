# 046 - Review the Documentation of Every Repository

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** `HANDOFF.md`, `docs/`, and `README.md` of the five repositories

## Motivation

The owner asked for it on 2026-12-31. On 2026-12-30 the engine, the service, and the clients changed many times in one day.
The Markdown files of Core have about 27,500 words; those of `fbf-ui`, 5,800; of `fbf-api`, 4,000; and of `fbf-cli`, 3,700.

## Proposal

Compare each statement with the code, one repository at a time. Correct what is wrong, delete what is repeated or no
longer applies, and link instead of copying. Run the commands of each `README.md` as a new user would.

One known error: `docs/PROFILING.md` shows an example where the kernels take 99.5 % of the time. Card 047 measured 1
to 2 %.

## Risks

- Deleting the reason of a decision that still applies. Keep it in `docs/DECISIONS.md`.

## Acceptance criteria

- [x] Every document of the five repositories has been compared with the code
- [x] The commands and examples of the documents have been run
- [x] No relative link is broken

## Resolution

Done on 2026-12-31. The texts that disagreed with the code were corrected, and what was repeated became a link. The README of
Core was followed in a new clone with a new environment: install, download the data, and run its example. That of `fbf-api`
was followed with its own database.
