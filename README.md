# dev-loop: my personal stack for agent-driven code and research

These are the skills, tools and rules I run every day on my own research and code repos, with several coding agents
working at once on one laptop. It is my working setup rather than a general framework: the steps, lints and limits in
it come from things that went wrong in my projects (a test that passed on nothing, a job that filled the disk, a
claim in a write-up that the data did not show), and each rule says where it came from.

It works with any agent that can run git and read a Markdown file. I use Claude Code as the main agent and only
committer, a second model as an independent reviewer, a third for first-pass triage, and T3 Code to run them side by
side. My own paths, repos and rules stay in two untracked files (`LOCAL.md`, `~/.devstack.json`), so you can fork the
repo and swap in yours.

## What a working day looks like

1. A session starts and prints the status block (`loop.py status`): open tasks and who has claimed them, running
   jobs, free RAM and disk, the commit timer, and any skill or memory drift.
2. The agent reads the project's `goals.md`, claims the top task, and runs the loop below on it.
3. Heavy jobs (containers, long runs, remote notebooks) take a RAM slot first and are logged, so two agents never
   overload the machine or kill each other's jobs.
4. Experiments with a pass/fail result go through a registered gate: the bar and the evaluator are fixed and
   committed before the run, and the run is scored once.
5. Commits go into a queue that a scheduler releases at a steady pace; agents never commit or push by hand in those
   repos.
6. When a session ends or its context fills up, it writes a handoff brief so the next one can continue cold.

## The loop

| Step | What happens | Skill | What you get |
|---|---|---|---|
| 0-1 | list the lints that apply, plan | `devloop` | "Lints applied: ..." in the notes |
| 2 | write under the ponytail rules; a bug fix starts with a failing repro | `devloop` | the smallest change, with tests |
| 3 | own review, lean review, a review by another model, triage ledger | `review-round`, `agent-threads` | findings with severity and outcome |
| 4 | untangle the code the change touched | `untangle-codebase` (caldoai/skills) | fewer hidden and needless links |
| 5 | add or widen lints, prune once per gate | `devloop` | a lint list that learns and stays short |
| 6 | update every doc the change made stale (code docs, READMEs, ledgers, plans) | `devloop` | docs that match the code and results |
| 7-9 | last review (claim check covers the doc edits), tests, receipts | `review-round` | proof each step ran |
| 10 | commit through a queue | `commit-queue` | paced commits, no hand pushes |
| - | gates, jobs, PRs, handoffs | `gate`, `jobs`, `pr`, `handoff` | registered results, safe heavy jobs, briefs |

No step is skipped or shortened, and every report says which steps ran, which lints were added and what is left for
me to decide. The agents act on their own recommendation and ask me only for owner decisions: pass bars, licences,
outward-facing actions, paid or quota compute, deleting my files.

## Layout

| Path | What |
|---|---|
| `core/` | the skills every install gets: `devloop` (router), `review-round`, `gate`, `handoff`, `pr`, `explain`; devloop's untangle step uses a third-party `untangle-codebase` skill, not included (below) |
| `modules/` | optional skills: `commit-queue` (paced commits from a scheduler), `jobs` (RAM slots, detached runs, remote quota), `agent-threads` (other agents via threads) |
| `tools/` | stdlib Python tools: `loop.py status`, `hooks.py`, `gitguard.py`, `memlint.py`, `skillcheck.py`, `slots.py`, `eventlog.py`, `receipts.py`, `taskgraph.py`, `codegraph.py`, `install.py`, `stackconfig.py`, `stalelock.py`, `container_done.py`, `with_slot.sh`; tests in `test_looptools.py` |
| `ALWAYS.md` | the always-on rules, written by the installer as a marked block into each harness's global instruction file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) |
| `LOCAL.example.md` | the template for `LOCAL.md` (gitignored): paths, repos, agents, machine, owner rules, and the Tools table that maps the verbs the skills name (pr-create, thread-send, job-wait, ...) to a harness's tools. The skills never hold these values |

## Setup for agents

This section is written for a coding agent asked to set the stack up on a new machine or account, or to start
working in it. Follow it in order; each step says how to check it worked.

### 1. Check the machine

- Git and Python 3.10 or newer on the PATH (`git --version`, `python --version`).
- The clone goes to `~/.claude-shared-skills` unless the owner names another place; the settings file can point
  anywhere.

### 2. Clone and preview

    git clone https://github.com/rajul-kk/dev-loop.git ~/.claude-shared-skills
    cd ~/.claude-shared-skills
    python tools/install.py --modules all

The preview prints every link and hook it would add and changes nothing. Show it to the owner and ask which modules
they want (`commit-queue` only makes sense with a commit scheduler; `jobs` and `agent-threads` work on their own).

### 3. Write the settings

Create `~/.devstack.json` with the keys that differ from the defaults in `tools/stackconfig.py`. The ones that
usually need a value:

| Key | What it is |
|---|---|
| `harness_skill_dirs` | every folder a harness loads skills from (for example `~/.claude/skills`, `~/.codex/skills`) |
| `instruction_files` | the global instruction files that get the `ALWAYS.md` block (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) |
| `account_dirs` | harness config folders whose per-project memory index should copy the shared one |
| `disks`, `disk_low_gb` | drives the status block watches, and the free-space warning level |
| `tasks` | the default `tasks.json` the status block reads |
| `modules` | the optional modules to install |
| `guard_skip`, `block_hand_pushes` | repos that get no git hooks; whether every hand push is refused |

### 4. Install and verify

    python tools/install.py --modules <list> --apply   # links skills, adds hooks, prints a rollback record
    python tools/skillcheck.py                          # expect "skills ok"
    python tools/loop.py status                         # the status block
    python -m pytest -q tools/test_looptools.py         # the tools' own tests

Keep the rollback record's path: `python tools/install.py --rollback <record>` undoes the install exactly.
`skillcheck.py` reports `untangle-codebase` missing until step 5 is done; nothing else should be reported.

### 5. Add the third-party pieces

- The ponytail plugin, through the harness's plugin system. Without one, add its `skills/ponytail/SKILL.md` path to
  `LOCAL.md`'s Tools table so agents read it by hand.
- `untangle-codebase` from caldoai/skills: copy its `skills/untangle-codebase/` to `core/untangle-codebase/`
  (gitignored) with `disable-model-invocation: false`, or point devloop's step 4 at another refactor skill.

### 6. Fill in LOCAL.md

The installer copies `LOCAL.example.md` to `LOCAL.md`. Fill in each section with the owner, never by guessing:

| Section | What goes in |
|---|---|
| Paths | where the tools, memory, scratch space and repos live |
| Repos | each repo, its test command, whether it uses the commit queue, its untangle answers |
| Owner rules | the owner's standing rules in their own words, with dates |
| Agents | the second reviewer and triage agents, and how to reach them |
| Tools | the harness's tool for each verb the skills name (pr-create, thread-send, job-wait, ...) |
| Machine, Remote compute | RAM, job classes and limits; remote quota and how to dispatch to it |

### 7. Working in the stack (every session)

- Read the status block, then `LOCAL.md` once per session, then the project's `goals.md`, the `context.md` tail and
  `tasks.json`.
- Claim the task before working on it (`python tools/taskgraph.py <tasks.json> claim <id> <agent>:<session>`), and
  leave other agents' claims alone, except to review read-only.
- Start every goal with `devloop`. It names the skill for each step; open that skill before the step and check the
  work against it before reporting done.
- Take a slot before a medium or heavy job (`tools/slots.py`, or `with_slot.sh` around the command), check RAM and
  disk first, and never stop another project's job.
- In a queued repo, commit only through the queue; never `git commit`, `git push` or `--no-verify` by hand. The git
  hooks refuse it anyway.
- Before the context fills up or the session ends, write a handoff brief (`handoff`).

## Install for a person

The same steps as above, short form:

    python tools/install.py                       # preview: what would be linked and hooked
    python tools/install.py --modules all --apply # link core + all modules, add hooks, write a rollback record
    python tools/install.py --rollback ~/.devstack/install-<time>.json
    python tools/skillcheck.py                    # validate: frontmatter, links in every harness, router names

Then copy `LOCAL.example.md` to `LOCAL.md`, fill it in, install the ponytail plugin, start a new session and say
"use devloop" at the start of a goal.

## What enforces what

| Rule | Skill asks | Hook or tool enforces |
|---|---|---|
| no hand commits or pushes in queued repos (and, with `block_hand_pushes`, no hand push or new remote anywhere) | `commit-queue` | `hooks.py bash-guard` (Bash and PowerShell, Claude Code) and `gitguard.py` as git pre-commit/pre-push hooks (every harness; acts only in agent shells) |
| no skipping git hooks | `ALWAYS.md` | `hooks.py bash-guard` refuses `--no-verify` and `core.hooksPath` writes |
| no backslash-bearing heredocs fed to interpreters | lint L15 | `hooks.py bash-guard` |
| memory and skills don't drift into copies | `devloop` | `memlint.py`, `skillcheck.py`, in the session status |
| every installed skill is reachable from the loop | `devloop` | `skillcheck.py` flags a skill devloop never names |
| each loop step really ran | `review-round` | `receipts.py`, checked by the commit queue |

The guards stop honest mistakes, not a determined agent: one that sets `GIT_INDEX_FILE` or clears its
environment can get past gitguard. Treat them as a seatbelt, not a lock.

## Why hooks as well as skills

A skill is an instruction, and a model deep in a long session sometimes skips one. The rules that must always hold
(no hand commits or pushes, no skipped git hooks, no broken heredocs) are also checked in code: harness hooks where
the harness has them, git hooks everywhere else, and the always-on block in each harness's instruction file.

## Not included

| Piece | Why | What to do |
|---|---|---|
| The commit queue and push scheduler (`queue.py`, `timer.py`, `push_schedule.py`) | my own programs, not published | the `commit-queue` module and `receipts.py`'s queue check describe them; skip that module, or point it at your own scheduler |
| `untangle-codebase` (devloop step 4) | from [caldoai/skills](https://github.com/caldoai/skills) (MIT), kept upstream | see Setup for agents, step 5; until then `skillcheck.py` reports it missing |
| The ponytail plugin | third-party, installed per harness | the loop expects it for all code writing and review (devloop's Ponytail section) |
| My memory folder (lints, facts, history) | personal and project-specific | point `memory_dir` at your own folder with an `INDEX.md` (and lint files if you keep lints); `memlint.py` checks it |

## Credits

- [TStack](https://github.com/t3dotgg/tstack) (Theo Browne): the ideas behind `handoff`, repro-first bug fixes,
  the review round's loop mode, and an installer with preview and rollback plus a validator. No code copied.
- [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT): the lean-code rules and the
  `/ponytail-*` commands the loop calls. Not bundled.
- [caldoai/skills](https://github.com/caldoai/skills) (MIT, copyright Maze): the `untangle-codebase` skill devloop's
  step 4 runs. Not bundled; the loop's own rules for that step are in devloop.

## Licence

MIT (`LICENSE`).
