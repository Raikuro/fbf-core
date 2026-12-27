# External Agent CLIs

This guide is shared by `fbf-core`, `fbf-cli`, and `fbf-ui`. Keep its text
identical in all three repositories.

## Purpose and rules

Claude Code coordinates assignments. External agent CLIs implement them.
Use free tiers only: never buy credits, enable paid overage, add a payment
method, or switch to a paid API key. When a quota runs out, move to the next
route in the routing table.

**Last resort:** when every external route for the role is unavailable because
its quota is used up, the coordinator may run the role as a Claude subagent,
using the model and effort in [`.claude/agents/`](../.claude/agents/) and the
normal rules of the repository. It needs no approval each time, but the
coordinator tells the owner and records it in the commit body. Return to the
external routes as soon as one is available. A poor result or a failure that is
not a quota error does not justify it: try the next external route.

## Availability

The live register is `../AGENT_AVAILABILITY.md`, in the workspace folder that
contains the three checkouts. It is one file outside Git because quotas belong
to accounts, not repositories. The owner may edit it at any time; the owner's
edits win. The coordinator reads it before every assignment and again just
before writing. Routes are filtered by the register first.

Skip an implementer marked `exhausted` with a future availability time,
`not configured`, or `disabled`. On a quota error, record `exhausted` and the
reset time converted to local time if supplied, otherwise `unknown`, then move
to the next route. Never invent a reset time. Once a recorded time has passed,
make one small probe before assigning work and update the row. While the time
is `unknown`, do not call the implementer until the owner sets a time, except
for at most one small probe per calendar day, starting the day after the
failure.

If the file is missing, recreate it with these columns: Implementer, Model,
Status, Available again, Source, Last checked, Notes. Statuses are `available`,
`exhausted`, `not configured`, and `disabled`.

### Where the reset time comes from

| Implementer | Source |
|---|---|
| Codex | `rate_limits` in the newest file under `~/.codex/sessions` (`used_percent`, `resets_at` in epoch seconds) |
| Antigravity | `agy usage` (remaining percent and reset time in UTC) |
| Copilot | No reset time seen; it prints only credits used. |
| OpenCode | None; the run hangs with no visible message, and `--print-logs` shows `Free usage limit reached`. |
| Gemini API | Not verified yet; record the retry delay if a 429 response includes one. |

## Available CLIs

Verified 2026-12-27.

| CLI | Availability and evidence |
|---|---|
| Codex CLI 0.180.0 (`codex`, ChatGPT login) | `gpt-6-luna` works; it lists reasoning effort `low` through `max`, of which `low`, `medium`, and the default were tested. `gpt-5.6-luna` is listed but untested. `gpt-6-sol` is rejected for this account. |
| GitHub Copilot CLI 1.0.129 (`copilot`) | Only automatic model selection worked. Explicit requests for `claude-haiku-4.5`, `gpt-5.3-codex`, `mai-code-2-flash`, and `gemini-4-hydrogen` were refused as unavailable. It consumes monthly AI credits; each small probe used about 0.2. |
| Antigravity CLI 1.6.4 (`agy`; `antigravity` is the desktop app) | Models: `gemini-helium-{low,medium,high,xhigh}` and `gemini-4-hydrogen-{low,medium,high,xhigh}`. Weekly quota, shown by `agy usage`. |
| OpenCode 1.18.35 (`opencode`) | Working free models: `opencode/flint-v1.1-free`, `opencode/iceman-free`, and `opencode/nemotron-3.5-lightning-free`. `big-pickle`, `deepseek-v4.1-flash-free`, `hy4-flash-free`, `mimo-v2.6-flash-free`, and `muse-ember-1.1-free` had exhausted their free quota on 2026-12-27; these were not timeouts. Run one OpenCode process at a time; parallel runs can fail with `database is locked`. The `nvidia/*` and `ollama/gemma4:e4b` models are listed but untested. |
| Gemini API (Google AI Studio free tier) | The owner chose the API, not Gemini CLI, which Google retired for individual accounts. Planned access is through OpenCode's `google` provider; not configured yet, needs the owner's key, and is untested. The key must belong to a project without billing, is entered by the owner with `opencode auth login`, and never appears in a repository, command, or log. |

Small Antigravity runs used about 23 points of the weekly quota in one evening,
so reserve it for reviews.

## Routing

| Worker role | First choice | Fallback |
|---|---|---|
| mechanic | Codex `gpt-6-luna`, low | Antigravity `gemini-helium-medium`; OpenCode `opencode/flint-v1.1-free` for one-file edits only |
| developer | Codex `gpt-6-luna`, medium | Copilot, automatic model selection; Gemini API once configured |
| specialist | Codex `gpt-6-luna`, high | Antigravity `gemini-4-hydrogen-high` |
| tester | No model needed first: the coordinator runs `tools/check.sh`. For failure triage: OpenCode `opencode/nemotron-3.5-lightning-free` | OpenCode `opencode/iceman-free` |
| reviewer | Antigravity `gemini-4-hydrogen-high` | Codex `gpt-6-luna`, high. If no different-vendor route is available, or Copilot's automatic model hides the author's vendor, the coordinator reviews. |

This routing is provisional. Every working CLI passed one small bug-fix probe,
which proves it can edit and run tests, not how well it handles large tasks.
Update the table with evidence from real assignments:

| Date | Assignment | Result |
|---|---|---|
| 2026-12-27 | Write this guide and update four documents | Codex `gpt-6-luna` medium: complete; the coordinator corrected one unsupported claim |
| 2026-12-27 | Adapt three documents in `fbf-ui` | Antigravity `gemini-helium-medium`: complete, no corrections |
| 2026-12-27 | Adapt three documents in `fbf-cli` | OpenCode `flint-v1.1-free`: timed out after 200 s with no edits; cause unconfirmed. Codex `gpt-6-luna` low then completed it without corrections. |
| 2026-12-27 | Review of the `fbf-core` change | Antigravity `gemini-4-hydrogen-high`: seven findings, useful |

## Commands

Run from the worktree. Put the assignment in a file named by `$ASSIGNMENT`,
send stdin from `/dev/null`, and always wrap the command in `timeout`.
Reviewers use read-only mode: `codex exec -s read-only ...` and
`agy --mode plan ...`. Codex can run `tools/check.sh` inside a worktree;
Antigravity cannot because its sandbox cannot reach the worktree's Git
metadata, so the coordinator runs the gate for it. A single command argument
is limited to 128 KiB on Linux. For a larger diff, save it as an untracked file
in the worktree, tell the reviewer to read it, and delete it before committing.

```bash
timeout 30m codex exec -s workspace-write -m gpt-6-luna -c 'model_reasoning_effort="medium"' "$(cat "$ASSIGNMENT")" </dev/null
timeout 30m copilot -p "$(cat "$ASSIGNMENT")" --allow-tool write --allow-tool 'shell(tools/check.sh:*)' --allow-tool 'shell(tools/run-tests.sh:*)' </dev/null
timeout 30m agy --model gemini-helium-medium --mode auto -p "$(cat "$ASSIGNMENT")" </dev/null
timeout 30m agy --model gemini-4-hydrogen-high --mode plan -p "$(cat "$ASSIGNMENT")" </dev/null  # reviewer
timeout 30m opencode run --dir "$PWD" -m opencode/flint-v1.1-free "$(cat "$ASSIGNMENT")" </dev/null
```

`agy --mode accept-edits` cannot run commands without a prompt, so tests need
`--mode auto`. Never use flags that skip all permissions.

Antigravity cannot read a worktree's Git metadata, so `git diff` fails there.
Include the diff in a reviewer's assignment and tell it not to run Git.

## Working rules

- External workers edit and test only inside their worktree. They do not
  commit, push, or touch GitHub. A Git worktree's metadata lives in the primary
  checkout, outside the Codex sandbox.
- Claude Code reads the diff, runs the gate itself, and commits. The commit
  body names the CLI and model that wrote the change.
- Exit code 0 is not proof of success.
- An assignment never contains secrets or private data because it leaves the
  machine to a third party.
- The two-or-three-agent limit in `WORKFLOW.md` counts external CLI workers too.

## Refreshing this file

When a model fails or a version changes, re-check with `codex --version`,
`agy models`, `agy usage`, `opencode models`, and a small probe.
