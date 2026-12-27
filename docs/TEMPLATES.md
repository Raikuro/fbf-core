# Templates

Copyable formats for the process in [`WORKFLOW.md`](WORKFLOW.md).

## Assignment

```markdown
## Assignment: <task> (version X.Y, decision Dnnn)

**GitHub repository:** <owner/repository, or "not applicable">
**Worktree and branch:** ../<repo>_wt_<task>, vX.Y-<task> (coordinator: check with `git worktree list`)
**Measurable objective:** what must work and how it is checked.
**Context:** key files, related decisions, what was already ruled out.
**Scope:** what is included. **Do not touch:** …
**Constraints:** security, compatibility, performance.
**Tests:** the new one, and those that must still pass.
**Documentation:** decision, improvement card, guide, roadmap row.
**GitHub record:** issue or discussion, if any. No secrets.
**When finished:** report. Do not commit, merge, or push to main (external CLI workers).
```

## Worker report

```markdown
## <Task>: done in branch <branch>

### What works
### How it was tested
- <test file>: N checks pass. Affected: X of Y (failures and why).
### Known limits
### Pending
### Files
### Last commit: <hash> | uncommitted
```

## Decision

Append to `docs/DECISIONS.md` and add a row to its index.

```markdown
## Dnnn. <Title>

**Context:** the actual problem.
**Decision:** …
**Alternatives rejected:** … (and why).
**Consequences and limits:** …
**Tests:** <test file> (what it checks).
```

## Improvement card

Create `improvements/NNN-short-name.md` and add a row to `improvements/README.md`.

```markdown
# NNN - Name

- **Status:** proposed | approved | in progress | done | discarded
- **Version:** X.Y, or unassigned
- **Priority:** high | medium | low
- **Created:** YYYY-MM-DD
- **Related:** Dnnn, improvement NNN

## Motivation
## Proposal
## Risks
## Tests
## Acceptance criteria
- [ ] …
- [ ] Automated test
- [ ] Decision recorded, if a non-obvious choice was made
## Notes
```

## Handoff entry

Newest first in `HANDOFF.md`.

```markdown
## YYYY-MM-DD: <state of main>

- **Done:** … (Dnnn).
- **In progress:** <agent> in <worktree>, branch <branch>.
- **Waiting for the owner:** …
- **Environment notes:** …
- **Next step:** …
```

## Question for the owner

```markdown
### Decision: <question>

- **A (recommended):** … because …
- **B:** … at the cost of …

Answer with the letter and anything you want to add.
```

## Real-world test guide

```markdown
# Tests for version X.Y

## Which artifact to use
## Always
1. … 2. Collect diagnostics with `<command>` and leave them in `<place>`.
## What to check in each environment
| Environment | What to test |
## If something fails
- What to record (screenshot, log, exact step) and how to isolate it.
```
