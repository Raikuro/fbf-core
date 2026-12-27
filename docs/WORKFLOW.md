# Development Workflow

How one person who decides (the **owner**) and AI agents that execute work
together in this repository. Repository-specific commands, boundaries, and
prohibitions are in [`AGENTS.md`](../AGENTS.md); copyable formats are in
[`TEMPLATES.md`](TEMPLATES.md).

`fbf-core`, `fbf-cli`, and `fbf-ui` share this file, `TEMPLATES.md`, and
`AGENT_CLIS.md`. Change all three copies of each shared file together.

## Principles

1. **The owner decides; agents execute.** The owner sets what and when. Agents
   choose how, within the written rules.
2. **Nothing is done without an automated test that proves it**, run against
   the code actually being delivered.
3. **Everything is written in the repository.** A new agent must be able to
   continue without asking.
4. **`main` always passes its checks.** Every merge is verified and pushed.
5. **Cost matters.** Use free tiers only, with the lowest model and effort
   that does the job well, following [`AGENT_CLIS.md`](AGENT_CLIS.md) and the
   concurrency limits.
6. **Honesty.** Report a failure with its evidence. An unchecked "done" is not
   done.

## 1. Roles

### Owner

- Decides scope, order, and version, and answers open decisions.
- Performs checks agents cannot, such as those needing real data or users.
- Authorizes anything expensive, risky, or irreversible: publishing, deleting,
  rewriting history, heavyweight workloads, special agents.
- Can say **STOP** (or **PARA**) at any time. Work stops, its state is recorded
  in `HANDOFF.md`, and nothing else is done first.

### Coordinator

Claude Code is the coordinator, and the only one that talks to the owner. It:

1. turns requests into assignments with a measurable objective;
2. checks the availability register (see [`AGENT_CLIS.md`](AGENT_CLIS.md)),
   chooses the worker, and respects the concurrency limit;
3. integrates branches, verifies them, and pushes;
4. keeps `HANDOFF.md`, `docs/ROADMAP.md`, and the decisions current;
5. reports briefly: what is done, what fails, and what the owner must decide.

The coordinator delegates most code and writes only small integration changes.

### Workers

Defined in [`.claude/agents/`](../.claude/agents/).

| Worker | CLI routing | Use for |
|---|---|---|
| `mechanic` | See `mechanic` routing | Scoped documentation, indexes, renames, mechanical test updates, document conflicts |
| `developer` (default) | See `developer` routing | Features, clear bug fixes, merges that need tests |
| `specialist` | See `specialist` routing | Architecture, numerical correctness, security, concurrency, critical performance, hard-to-reproduce failures |
| `tester` | See `tester` routing | Running tests and separating real failures from flaky ones; never edits code |
| `reviewer` | See `reviewer` routing | Reviewing a change from the code alone, without the author's conclusions |

- Models and fallbacks come from [`AGENT_CLIS.md`](AGENT_CLIS.md). Use only its
  free-tier routes. If all their quotas are used up, the coordinator may run
  the role as a Claude subagent, as a last resort.
- Using `specialist` requires telling the owner why.
- The agent that writes a change does not also review it.
- A reviewer uses a different vendor from the author. If none is available, the
  coordinator reviews.
- A worker that finds the task more delicate than expected stops and says so.
- Special agents (production, private data, other high-risk work) run only with
  the owner's express authorization in that same conversation. One
  authorization does not cover the next run.

Every worker stays in its own worktree and branch, makes small changes, writes
the test with the change, keeps to the assigned scope, leaves other people's
processes and files alone, and ends with a report. External CLI workers do not
commit; Claude Code reviews the diff, runs the gate, and commits. The models in
`.claude/agents/` apply only to last-resort Claude subagents, which commit on
their own branch.

## 2. Work Cycle

The cycle is the same for a feature, a fix, or a change to existing behaviour.

1. **Understand and record.** Read `AGENTS.md`, `HANDOFF.md`, and the related
   decisions. Record a future idea immediately as an improvement card;
   recording it does not commit anyone to doing it.
2. **Define the assignment.** State the objective and how it is checked, the
   context, what is in and out of scope, the tests, the constraints, and the
   documentation to leave.
3. **Isolate.** Create a worktree and branch ([section 4](#4-isolation-and-integration)).
4. **Develop with tests.** Work in short loops and chain the steps with `&&`.
   For performance work, measure before and after and check that the result is
   still correct.
5. **Report.** The worker reports results, limits, and the last commit, or that
   the work is uncommitted.
6. **Integrate.** The coordinator commits external work, merges, verifies the
   merge, runs the affected tests, and pushes.
7. **Deliver.** Follow [section 5](#5-versions-and-releases). Ask the owner to
   verify in real use when automated tests cannot.
8. **Close.** Update the handoff, roadmap, and improvement card, then remove the
   worktree.

When changing code that lacks tests, first add **characterization tests** that
capture what it does today, even if that is wrong. A later change to one must be
deliberate and recorded in a decision. Prefer small increments to rewrites.

If a failure appears only in real use, do not guess. Add diagnostics, isolate
the cause by elimination, and give the owner a concrete test guide.

## 3. Testing

| Level | Checks |
|---|---|
| Unit | One function or module in isolation |
| Integration | Several components together |
| Contract | Repository boundaries and public API rules |
| End-to-end | The delivered product, driven as a user would |
| Characterization | What existing code does today |
| Adversarial | That invalid input, limits, and forbidden access are rejected |
| Performance | Time or memory, and that the result is still correct |

| Moment | Run |
|---|---|
| During development | The new test and those directly affected |
| Before handing over a branch | New, affected, and contract tests, plus lint and types |
| After merging to `main` | Tests affected by the merge |
| Patch release | Affected and contract tests |
| Minor or major release | The full suite on `main`, with no other agent working |

- Compare with external references where they exist.
- Run tests locally with `tools/check.sh`. GitHub Actions runs only for releases:
  on a version tag, or when started by hand. Do not wait for it or read its logs
  during normal work.
- Tests must not depend on private data or on one developer's machine.
- Never delete or weaken a test to make it pass. If a test no longer makes
  sense, change it deliberately and explain why in a decision.
- The coordinator commits before a long run.
- Retry a failure once to separate real from flaky. A flaky test is still a
  defect to record.
- If `main` already fails, record the known failures in `HANDOFF.md` and show
  that a change adds none. Existing failures never excuse new ones.
- Restore regenerated evidence files that are not part of the change.

## 4. Isolation and Integration

Each task has its own worktree next to the primary checkout:

```text
<repo>/              primary checkout: main, integration only, always clean
<repo>_wt_<task>/    one task, branch v<version>-<task>
```

- Create it with `tools/create-worktree.sh <task>`. Run `git worktree list`
  first.
- Worktrees do not share output directories, ports, or test databases.
- Never use `git stash`; use a branch or worktree.
- Only the coordinator changes `main`.
- At most **two or three agents** build or test at once, counted across all
  three FBF repositories. The full suite runs alone.
- Kill only processes you started, by PID.

To integrate, from the primary checkout:

```bash
git merge --no-edit <branch>
git merge-base --is-ancestor <branch> HEAD && echo MERGED
git diff ORIG_HEAD HEAD | grep -nP '[\x{0400}-\x{04FF}\x{3000}-\x{9FFF}]'  # expect no output
tools/check.sh <affected tests>
git push origin main <branch>
```

- Never hide the output of `git merge`.
- In append-only documents, resolve conflicts by keeping both sides in order.
  Assign a non-trivial code conflict to a worker with tests.
- Mark superseded branches as obsolete; do not delete them blindly.

When a change spans repositories, integrate `fbf-core` first, then its
consumers, and test each consumer against the integrated Core.

## 5. Versions and Releases

| Type | Meaning |
|---|---|
| Major | A break in architecture, platform, or compatibility |
| Minor | A block of planned features |
| Patch | Fixes and small improvements |
| Beta | A delivery for real-world checks before something large |

- The version is set in `pyproject.toml` and repeated in the package's
  `__version__`; change both together.
- Between releases the version is a development version, `X.Y.Z.dev0`. This is
  Python's equivalent of `X.Y.Z-SNAPSHOT`, which packaging tools reject. Remove
  `.dev0` only in the release commit, then move to the next development version.
- Each version has a row in
  `docs/ROADMAP.md` and a git tag.
- Close any beta series before starting the large version it protects.

Before publishing, which always needs the owner's authorization:

1. No agent is working, and everything is merged and committed.
2. The tests required for the release type pass locally, and the result is
   recorded. Where the repository has a CI workflow, it also passes.
3. Artifacts are built with a reproducible command and have SHA-256 checksums.
4. The built artifact itself is installed and smoke-tested.
5. The tag, roadmap row, and announcement are done.

Private data stays outside git in an ignored directory. Tokens and keys live in
an ignored file with mode `600`, are used only through a mechanism that does not
print them, and never appear in commits, logs, issues, or reports.

## 6. Documentation and Memory

The repository is the source of truth.

| Document | Role | Updated by |
|---|---|---|
| `AGENTS.md` | Rules for any agent; past failures and the rules they produced | Coordinator |
| `docs/DECISIONS.md` | Numbered decisions (`Dnnn`), append-only | The implementing agent, in its branch |
| `improvements/` | One card per idea, task, or known defect, plus an index | Anyone proposes; the owner approves |
| `docs/ROADMAP.md` | The plan, one row per version | Coordinator |
| `HANDOFF.md` | Where things stand, newest entry first | Coordinator, at the end of each block and always before stopping |
| `docs/<topic>.md` | Guide to a large feature | The implementing agent |

- Every non-obvious choice gets a `Dnnn`, cited from code, commits, or tests
  where useful. To change a decision, add one that supersedes and cites it.
- An assistant's own memory holds only what does not belong in the repository,
  such as owner preferences.
- Repository content is in English, including file and folder names, comments,
  and commits. Conversation with the owner is in Spanish.

## 7. Communication

- Report what is done, what fails with its evidence, and what the owner needs to
  do.
- Ask only when blocked, always with options and a recommendation. If a
  reasonable default exists, take it, say so, and continue.
- Give notice before anything expensive, irreversible, or externally visible.
- Never state the result of something still running.
- An assignment is all the context a worker has. Include what was already ruled
  out. Give a reviewer the code, not the conclusion.
- A worker's report is a claim. Check the essentials before integrating.

On GitHub:

- Confirm the exact `owner/repository` before changing anything there.
- Use Issues for concrete tasks and defects, and Discussions for plans,
  proposals, and decisions. Search first and update the existing thread.
- Comment when a significant block starts and ends, not for routine actions.
- Do not close the owner's issues without being told to.
- Never include personal data or secrets.
- Copy what is decided there into `docs/DECISIONS.md` and `docs/ROADMAP.md`.

## 8. Mistakes to Avoid

| Mistake | Rule |
|---|---|
| Hidden merge output left a feature out of a release | Verify every merge with `git merge-base --is-ancestor` |
| A failed build left the old artifact in place, so tests "passed" | Chain with `&&`, never `;` |
| Too many agents testing at once crashed the machine | Two or three at most; full suite alone; commit first |
| `git stash` mixed states and damaged work | Branches and worktrees only |
| A command meant for a worktree ran in the primary checkout | `cd <worktree> && <command>` on one line |
| Text from another alphabet slipped into comments | Search the diff before integrating |
| An agent killed the owner's process | Only your own processes, by PID |
| Something that passed in testing failed in real use | Mark it "pending real-world verification" |
| An agent repeated the same report without progress | The coordinator stops it |
| Ideas were lost between sessions | Record them immediately in `improvements/` |
| A rejected approach was tried again | Decisions and assignments list what was ruled out |
| A secret nearly reached a log | Use secrets only through a mechanism that does not print them |
