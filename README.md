# dev-loop: one agent, one long and complex project

`devloop` is a skill, and the loop it runs, for a single coding agent that carries one complex project for weeks
or months: across many sessions, many context compactions and many half-finished jobs, without losing the thread,
redoing work, letting the docs drift from the code, or claiming results the data does not show.

It is my own working setup rather than a general framework. The steps, lints and limits come from things that went
wrong in my research and code repos (a test that passed on nothing, a job that filled the disk, a write-up number
nobody could trace), and each rule says where it came from. It works with any agent that can run git and read a
Markdown file. My paths, repos and rules stay in two untracked files (`LOCAL.md`, `~/.devstack.json`), so you can
fork the repo and swap in yours.

The core assumes one agent. Everything for more than one (a second reviewer model, other agents on the same
project, a shared laptop's RAM, paced commits, remote GPU quota) is an add-on that layers on top; see
[Add-ons](#add-ons).

## What a long project needs, and where it lives

| Over months, an agent tends to... | What the loop does about it | Where |
|---|---|---|
| lose the thread between sessions and after compaction | the project's state lives in files, not the chat; a handoff brief is rewritten before a session ends and read first on resume | project files below, `handoff` |
| redo work that already exists | before a goal, grep the log and the repo for it; finish what is there | `devloop` (goal start) |
| drift from the long-term aim | ambitions with ids, each broken into chained tasks; confidence re-stated after each goal; an ambition with no live goal is flagged for hashing out; contrary results, dropped tasks or changed scope trigger a re-plan, logged in `decisions.md` | `devloop` (Goals), `taskgraph.py` |
| repeat the same bug class | every new bug class or near-miss becomes a lint, applied before the next change and pruned once per gate | `devloop` steps 0 and 5, `memlint.py` |
| let code tangle as it grows | a mandatory untangle pass over the code each change touched | `devloop` step 4 |
| leave docs saying the old thing | a docs-update step finds stale text by grep, not memory | `devloop` step 6 |
| overstate results | experiments go through registered gates (bar fixed before the run, scored once); every number in a write-up cites its output | `gate`, `review-round` (claim check) |
| skip steps late in a long session | receipts record each review and untangle step, and the last review is tied to the exact content being committed; git and harness hooks enforce the hard rules | `receipts.py`, `hooks.py`, `gitguard.py` |

## Project state: one source per fact

| File (in the project, untracked) | Owns |
|---|---|
| `tasks.json` | task ids, status, order (`deps`), what each task holds (`uses`), which ambition it serves, ambition confidence |
| `ambitions.md` | the long-term aims, one heading per ambition id |
| `goals.md` | the next 1-2 days of goals, one heading per task (`[task: <id>]`), with how we know each is done |
| `context.md` | the log: what happened, when, what launched, what failed; past about 400 lines, older entries move to `context-archive.md` |
| `decisions.md` | one row per decision (who, why, evidence, what it supersedes), so a later session doesn't undo it by mistake |
| `handoff.md` | the current state for the next session: goal, decisions (by id), open owner questions, running jobs, next action, what not to do |

`python tools/taskgraph.py <tasks.json> plan` is the one view of what runs next; `goals <goals.md>` reports goal
headings and tasks that have drifted apart, for the agent to reconcile.

## A session

1. **Start or resume.** The status block prints (`loop.py status`). Read `handoff.md` if there is one, check its
   running jobs and next action against reality, then read `goals.md`, the `context.md` tail and `tasks.json`.
2. **Claim the task** (`taskgraph.py ... claim <id> <agent>:<session>`). A claim is a lease (4 h by default) held by
   that session: renew a long task, end it with `done` or `release` before the session ends, or a resumed session
   (a new agent id) waits for it to expire.
3. **Run the loop** below on each change. Keep every unblocked task moving: while a job, review or owner answer is
   pending, work the next task (`taskgraph.py ... plan` lists the free ones), one change at a time.
4. **Long jobs** get a `context.md` line at launch, failure and finish (and an event log line), so the next session
   can see how they ended.
5. **End or compact.** Write the handoff brief and a `context.md` line.

## The loop

| Step | What happens | Skill | What you get |
|---|---|---|---|
| 0-1 | list the lints that apply, plan | `devloop` | "Lints applied: ..." in the notes |
| 2 | write under the ponytail rules; a bug fix starts with a failing repro | `devloop` | the smallest change, with tests |
| 3 | review round: own review, lean review, a second review, triage ledger | `review-round` | findings with severity and outcome |
| 4 | untangle the code the change touched | `untangle-codebase` (caldoai/skills) | fewer hidden and needless links |
| 5 | add or widen lints, prune once per gate | `devloop` | a lint list that learns and stays short |
| 6 | update every doc the change made stale (code docs, READMEs, ledgers, plans) | `devloop` | docs that match the code and results |
| 7-9 | last review (claim check covers the doc edits), tests, receipts | `review-round` | a record of each step |
| 10 | commit, then a `context.md` line | the repo's own way, or `commit-queue` | small, described commits |
| - | gates, PRs, handoffs | `gate`, `pr`, `handoff` | registered results, briefs |

No step is skipped or shortened, and every report says which steps ran, which lints were added and what is left for
me to decide. The agent acts on its own recommendation and asks only for owner decisions: pass bars, licences,
outward-facing actions, paid or quota compute, deleting my files.

**Review with one model.** The review round wants a second opinion from a model that did not write the work. With
no second model configured, it falls back to a separate self-review pass (fresh context where the harness allows,
reading callers and tests, not just the diff), recorded as "self-review only" and never called independent.

## Add-ons

| Add-on | For | Skill or tool |
|---|---|---|
| other agents | a second reviewer model, a triage agent, delegated work, claims so two agents never take the same task | `agent-threads`, `taskgraph.py` claims |
| shared machine | RAM slots and a heavy lock so parallel jobs don't overload one laptop or kill each other; detached launches | `jobs`, `slots.py`, `with_slot.sh` |
| remote compute | quota-limited notebooks (manifests, dispatch order, polling) | `jobs` |
| paced commits | a queue and scheduler that release commits at a human pace; agents never commit or push by hand | `commit-queue`, `gitguard.py` |

I run all of them (one main agent that alone commits, a second model reviewing every round, a third for first-pass
triage, T3 Code running them side by side). The loop runs with one agent and none of them. A module can carry
always-on rules (`modules/<name>/ALWAYS.md`), added to the installed block only when it is installed, and the
status block shows the commit timer only with `commit-queue`. The skills still name the modules in places
(scheduler restarts, a gate's runs under `jobs`); with a module missing, drop only its mechanism and keep the step:
a gate is still registered before its run and run once, through the repo's own commit route and a plain run.

## Layout

| Path | What |
|---|---|
| `core/` | the skills every install gets: `devloop` (router, with `untangle.md` and `docs-update.md` for steps 4 and 6), `review-round`, `gate`, `handoff`, `pr`, `explain`; devloop's untangle step uses a third-party `untangle-codebase` skill, not included (below) |
| `modules/` | the add-on skills: `agent-threads`, `jobs`, `commit-queue`; a module's `ALWAYS.md` holds its always-on rules |
| `tools/` | stdlib Python tools: `loop.py status`, `taskgraph.py`, `receipts.py`, `eventlog.py`, `memlint.py`, `codegraph.py`, `skillcheck.py`, `hooks.py`, `gitguard.py`, `install.py`, `stackconfig.py`, `slots.py`, `with_slot.sh`, `keep_awake.ps1`, `stalelock.py`, `container_done.py`; behaviour in `tools/README.md`, tests in `test_looptools.py` |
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
