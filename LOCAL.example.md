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

## Agents (module `agent-threads`)

| Role | Agent | Channel (thread id or delegate tool) |
|---|---|---|
| main agent, only committer | | |
| second reviewer | | |
| triage agent (optional) | | |
| search | | |

## Tools (the verbs skills name, mapped to this harness)

| Verb | Tool in this harness |
|---|---|
| pr-create | e.g. `gh pr create` |
| pr-link |  |
| pr-watch / pr-unwatch |  |
| ci-logs / ci-rerun | e.g. `gh run view --log` / `gh run rerun` |
| thread-read / thread-send / thread-wait |  |
| job-wait |  |
| ponytail rules | e.g. the plugin, or a path to its `skills/ponytail/SKILL.md` |

## Machine (module `jobs`)

Cores, RAM, VM caps, container runtime, GPU; the detached-launch command for this OS (e.g. Windows:
`Start-Process -WindowStyle Hidden ... bash.exe -ArgumentList '<tools>/with_slot.sh ...'`; Linux: `setsid nohup
<tools>/with_slot.sh ... &`).

## Remote compute (module `jobs`)

Provider, session and quota limits, how the CLI authenticates (never the token itself).
