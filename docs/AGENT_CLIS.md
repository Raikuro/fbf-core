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
| Gemini API | Daily quotas reset at midnight Pacific time (09:00 in Spain during winter), according to Google's documentation. |
| OpenRouter | `X-RateLimit-Reset` on 429 responses (epoch milliseconds); the daily counter follows the UTC day. |
| NVIDIA | None seen. |
| Groq | The error message gives the wait in seconds. |

## Available CLIs

Verified 2026-12-27 and 2026-12-28.

| CLI | Availability and evidence |
|---|---|
| Codex CLI 0.180.0 (`codex`, ChatGPT login) | `gpt-6-luna` works; it lists reasoning effort `low` through `max`, of which `low`, `medium`, and the default were tested. `gpt-5.6-luna` is listed but untested. `gpt-6-sol` is rejected for this account. |
| GitHub Copilot CLI 1.0.129 (`copilot`) | Only automatic model selection worked. Explicit requests for `claude-haiku-4.5`, `gpt-5.3-codex`, `mai-code-2-flash`, and `gemini-4-hydrogen` were refused as unavailable. It consumes monthly AI credits; each small probe used about 0.2. |
| Antigravity CLI 1.6.4 (`agy`; `antigravity` is the desktop app) | Models: `gemini-helium-{low,medium,high,xhigh}` and `gemini-4-hydrogen-{low,medium,high,xhigh}`. Weekly quota, shown by `agy usage`. |
| OpenCode 1.18.35 with its own free models (`opencode/*`) | Working free models: `opencode/flint-v1.1-free`, `opencode/iceman-free`, and `opencode/nemotron-3.5-lightning-free`. `big-pickle`, `deepseek-v4.1-flash-free`, `hy4-flash-free`, `mimo-v2.6-flash-free`, and `muse-ember-1.1-free` had exhausted their free quota on 2026-12-27; these were not timeouts. `deepseek-v4.1-flash-free` has been the main implementer of product code (owner-reported) and its daily allowance is generous. It was still exhausted at 00:01 local time on 2026-12-28, so reset is not local midnight. OpenCode data terms: DeepSeek and Hy4 are zero-retention and not used for training; Flint, Iceman, and Big Pickle may use data to improve the model; Nemotron logs use; Muse Ember retains 30 days without training. Run one OpenCode process at a time; parallel runs can fail with `database is locked`. |
| OpenCode with NVIDIA (`nvidia/*`, key already configured) | `nvidia/qwen/qwen4-35b-a3b` passed the bug-fix probe in 15 s. `nvidia/poolside/laguna-xs-2.1` exited 0 without fixing the bug; do not use. `nvidia/nvidia/nemotron-3-ultra-550b-a55b` returned `Not Found`. `glm-5.3-flash`, `kimi-k3.1-pro`, `minimax-m3.1-flash`, `step-5-preview`, and `inkling-2-small` gave no answer in 60 to 75 s and showed no error; cause unknown, retry later. |
| OpenCode with Ollama (`ollama/gemma4:e4b`, local) | Listed but untested. |
| Gemini API (`gemini-api` 0.8.0) | Key already configured by the owner in the system keyring. Free: `gemini-3.5-flash-lite` answers in about 4 s; it found two of three planted defects in a review test. `gemini-4-hydrogen` answered once, then gave no answer in 100 s even to a one-word prompt. `gemini-4-neon` (command default) and `gemini-4-carbon` need a paid key (free quota 0), so always pass `-m`. `gemini-3.7-flash` and `gemini-3.8-flash` did not answer in 45 s; `gemma-4-31b-it` returned `service_unavailable`. It returns text and cannot edit the worktree or run tests, so it suits reviews, not implementation. To implement with Gemini, use the next row. |
| OpenCode with Google (`google/*`, key configured) | `google/gemini-4-hydrogen` passed the bug-fix probe in 68 s. `google/gemini-3.8-flash` gave no answer in 75 s. |
| OpenCode with OpenRouter (`openrouter/*:free`, key configured) | `z-ai/glm-5.3:free` and `prime-intellect/intellect-4:free` were refused as "temporarily rate-limited upstream" on 2026-12-28; retry later. Free `:free` models: 20 requests per minute and 50 per day (1,000 per day only after buying 10 credits, excluded by the free-only rule). |
| OpenCode with Groq (`groq/*`, key configured) | Not usable for agent work: `openai/gpt-oss-120b` hit its limit of 10 requests per minute and `qwen/qwen3.8-27b` its limit of 1,000 output tokens per minute during the bug-fix probe. Neither finished in 75 s. |

Small Antigravity runs used about 23 points of the weekly quota in one evening,
so reserve it for reviews.

## Routing

| Worker role | First choice | Fallback |
|---|---|---|
| mechanic | Codex `gpt-6-luna`, low | Antigravity `gemini-helium-medium`; OpenCode `opencode/flint-v1.1-free` for one-file edits only |
| developer | OpenCode `opencode/deepseek-v4.1-flash-free` | Codex `gpt-6-luna`, medium; OpenCode `google/gemini-4-hydrogen`; OpenCode `nvidia/qwen/qwen4-35b-a3b`; Copilot, automatic model selection |
| specialist | Codex `gpt-6-luna`, high | Antigravity `gemini-4-hydrogen-high` |
| tester | No model needed first: the coordinator runs `tools/check.sh`. For failure triage: OpenCode `opencode/nemotron-3.5-lightning-free` | OpenCode `opencode/iceman-free` |
| reviewer | Antigravity `gemini-4-hydrogen-high` | Codex `gpt-6-luna`, high; Gemini API `gemini-4-hydrogen` when it answers. `gemini-3.5-flash-lite` may give a quick first pass but is not enough alone. If no different-vendor route is available, or Copilot's automatic model hides the author's vendor, the coordinator reviews. |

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
timeout 30m copilot --no-custom-instructions -p "$(cat "$ASSIGNMENT")" --allow-tool write --allow-tool 'shell(tools/check.sh:*)' --allow-tool 'shell(tools/run-tests.sh:*)' </dev/null
timeout 30m agy --model gemini-helium-medium --mode auto -p "$(cat "$ASSIGNMENT")" </dev/null
timeout 30m agy --model gemini-4-hydrogen-high --mode plan -p "$(cat "$ASSIGNMENT")" </dev/null  # reviewer
timeout 5m gemini-api generate -m gemini-4-hydrogen --stdin <"$ASSIGNMENT"  # reviewer; include the diff
timeout 30m opencode run --dir "$PWD" -m opencode/deepseek-v4.1-flash-free "$(cat "$ASSIGNMENT")" </dev/null
```

OpenCode hides quota errors; run it with `--print-logs --log-level ERROR` and
stop it when `Free usage limit reached` appears. `gemini-api generate --usage`
prints the command schema, not token usage.

`agy --mode accept-edits` cannot run commands without a prompt, so tests need
`--mode auto`. Never use flags that skip all permissions.

Antigravity cannot read a worktree's Git metadata, so `git diff` fails there.
Include the diff in a reviewer's assignment and tell it not to run Git.

## Local tools

Installed on the owner's machine, 2026-12-28. They are optional: the workflow
must also work without them.

- **`rtk` 1.1.0** condenses command output through a hook in each CLI.

  | CLI | State |
  |---|---|
  | Claude Code, OpenCode | Installed earlier by the owner |
  | Antigravity | Works; `git status` arrives condensed |
  | Codex | Works; the owner trusted the hook. If `hooks.json` changes, Codex may ignore it until the owner trusts it again in an interactive `codex` session. Do not use `--dangerously-bypass-hook-trust`. |
  | Copilot | Installed, but in non-interactive runs it rewrites commands such as `git status` to `rtk git status`, which the `--allow-tool` rules then deny |

  Run Copilot with `--no-custom-instructions`, so that the global `rtk`
  instructions do not make it prefix commands itself. This also skips
  `AGENTS.md`, so the assignment must tell the worker to read it. Do not allow
  `shell(rtk:*)`: `rtk run` executes any command.
- **`ast-grep` 0.51.4** searches and rewrites code by structure. Use it for
  refactors across many files, for example
  `ast-grep run -l python -p 'raise $E($$$A)' src`.
- **Rejected:** Dynamic Context Pruning for OpenCode, because it helps only in
  long sessions and assignments should be short.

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
