# LOCAL: this machine and owner (copy to LOCAL.md; never share it)

The skills in `core/` and `modules/` are generic. Every value specific to you, your machine, repos and agents goes
here. The skills say "LOCAL" where they need one; the agent reads this file once per session, with `devloop`.

## Paths

| Name | Value |
|---|---|
| `<tools>` | the tools folder (this repo's `tools/`) |
| config | `~/.devstack.json` |
| memory | the shared memory folder (INDEX.md, `code-lints.md` + topic files, `architecture-lints.md`) |
| commit queue | (module `commit-queue`) the folder with `queue.py`, `timer.py`, `plan.json` |
| job tables | (module `jobs`) where measured peak RAM and run times are kept |
| harnesses | e.g. Claude `~/.claude`, Codex `~/.codex` |

## Repos

| Repo | Commit route | Per-repo rules (test command, message style, branches) |
|---|---|---|
| `<path>` | queue folder `<name>` / normal commits / PRs | |

Gate ids and the folder format to copy (skill `gate`), if you run gated experiments.

## Owner rules

- Pushing: allowed through the scheduler / paused / by hand.
- Attribution words to grep before committing (e.g. your assistants' names).
- Tool or licence restrictions, where outputs must live, anything else binding.

## Agents (`orchestration`)

The registry is `agents` in `~/.devstack.json` (`devloop.py agents list`; `tools/README.md`, agents.py): each
agent's roles (`reviewer`, `triage`, `writer`, `search`), best first, and its channel. Here: the main agent (the only
committer) and anything the registry can't hold, such as a thread shared with another session.
In an orchestrator such as T3 Code, prefer a delegation route to a shared thread for reviews, e.g.
`"reviewer2": {"roles": ["reviewer", "writer"], "channel": "delegate_task, provider codex, model <name>: a new child per brief"}`.

## Tools (the verbs skills name, mapped to this harness)

| Verb | Tool in this harness |
|---|---|
| pr-create | e.g. `gh pr create` |
| pr-link |  |
| pr-watch / pr-unwatch |  |
| ci-logs / ci-rerun | e.g. `gh run view --log` / `gh run rerun` |
| thread-read / thread-send / thread-wait | e.g. T3 Code: `t3_thread_read` / `t3_thread_send` / `t3_thread_wait` |
| delegate (a new child per brief) | e.g. T3 Code: `delegate_task` (completion wakes the sender); Claude Code alone: the Agent tool |
| job-wait |  |
| ponytail rules | e.g. the plugin, or a path to its `skills/ponytail/SKILL.md` |

## Machine (module `jobs`)

Cores, RAM, VM caps, container runtime, GPU; the detached-launch command (any OS: `python <tools>/launch.py <dir>
<job> <cls> <GB|auto> <min> <wait_min> <log> <cmd...>`, which prints the run id and detaches itself).

## Remote compute (module `jobs`)

Provider, session and quota limits, how the CLI authenticates (never the token itself).
