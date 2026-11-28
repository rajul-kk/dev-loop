# devstack: a skill stack for agent-driven code and research repos

A dev loop for coding agents (Claude Code, Codex, Gemini, T3 Code, anything that runs git): lints first, write
with the ponytail rules, review by a model that didn't write the work, untangle, add lints, last review, tests, step receipts, paced commits. Plus registered experiment gates,
handoffs between sessions, and hooks that enforce the rules a skill can only ask for.

It is the setup one person runs every day on research and code repos, several agents at once on one machine.
Your own paths and rules stay in two untracked files (`LOCAL.md`, `~/.devstack.json`), so you can fork the repo
and keep using it.

## Quick start

    git clone https://github.com/rajul-kk/dev-loop.git ~/.claude-shared-skills
    cd ~/.claude-shared-skills
    python tools/install.py --modules all          # preview
    python tools/install.py --modules all --apply  # link skills, add hooks; prints a rollback record
    python tools/loop.py status                    # the block every session starts with

Fill in `LOCAL.md` (the installer copies it from `LOCAL.example.md`), install the ponytail plugin, and start a new
session: say "use devloop" at the start of a goal.

## The loop

| Step | What happens | Skill | What you get |
|---|---|---|---|
| 0-1 | list the lints that apply, plan | `devloop` | "Lints applied: ..." in the notes |
| 2 | write under the ponytail rules; a bug fix starts with a failing repro | `devloop` | the smallest change, with tests |
| 3 | own review, lean review, a review by another model, triage ledger | `review-round`, `agent-threads` | findings with severity and outcome |
| 4 | untangle the code the change touched | `untangle-codebase` (caldoai/skills) | fewer hidden and needless links |
| 5 | add or widen lints, prune once per gate | `devloop` | a lint list that learns and stays short |
| 6-8 | last review, tests, receipts | `review-round` | proof each step ran |
| 9 | commit through a queue | `commit-queue` | paced commits, no hand pushes |
| - | gates, jobs, PRs, handoffs | `gate`, `jobs`, `pr`, `handoff` | registered results, safe heavy jobs, briefs |

## Layout

| Path | What |
|---|---|
| `core/` | generic skills: `devloop` (router), `review-round`, `gate`, `handoff`, `pr`, `explain`; devloop's untangle step uses a third-party `untangle-codebase` skill, not included (below) |
| `modules/` | optional skills: `commit-queue` (paced commits from a scheduler), `jobs` (RAM slots, detached runs, remote quota), `agent-threads` (other agents via threads) |
| `tools/` | stdlib Python tools: `loop.py status`, `hooks.py`, `gitguard.py`, `memlint.py`, `skillcheck.py`, `slots.py`, `eventlog.py`, `receipts.py`, `taskgraph.py`, `codegraph.py`, `install.py`, `stackconfig.py`, `stalelock.py`, `container_done.py`, `with_slot.sh`; tests in `test_looptools.py` |
| `ALWAYS.md` | the always-on rules, written by the installer as a marked block into each harness's global instruction file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) |
| `LOCAL.example.md` | the template for your `LOCAL.md` (gitignored): your paths, repos, agents, machine, rules, and the Tools table that maps the verbs the skills name (pr-create, thread-send, job-wait, ...) to your harness's tools. The skills never hold them |

## Install

Needs Git and Python 3.10+.

    python tools/install.py                       # preview: what would be linked and hooked
    python tools/install.py --modules all --apply # link core + all modules, add hooks, write a rollback record
    python tools/install.py --rollback ~/.devstack/install-<time>.json
    python tools/skillcheck.py                    # validate: frontmatter, links in every harness, router names

Settings: `~/.devstack.json` (keys in `tools/stackconfig.py`: skills and memory folders, harness skill folders,
account folders for hooks, commit-queue and push-schedule folders, event log, slots folder, tasks file, drives to
watch, instruction files, repos to leave unguarded, modules).
Then copy `LOCAL.example.md` to `LOCAL.md` and fill it in.

## What enforces what

| Rule | Skill asks | Hook or tool enforces |
|---|---|---|
| no hand commits or pushes in queued repos (and, with `block_hand_pushes`, no hand push or new remote anywhere) | `commit-queue` | `hooks.py bash-guard` (Bash and PowerShell, Claude Code) and `gitguard.py` as git pre-commit/pre-push hooks (every harness; acts only in agent shells) |
| no skipping git hooks | `ALWAYS.md` | `hooks.py bash-guard` refuses `--no-verify` and `core.hooksPath` writes |
| no backslash-bearing heredocs fed to interpreters | lint L15 | `hooks.py bash-guard` |
| memory and skills don't drift into copies | `devloop` | `memlint.py`, `skillcheck.py`, in the session status |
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
| The commit queue and push scheduler (`queue.py`, `timer.py`, `push_schedule.py`) | the author's own programs, not published | the `commit-queue` module and `receipts.py`'s queue check describe them; skip that module, or point it at your own scheduler |
| `untangle-codebase` (devloop step 4) | from [caldoai/skills](https://github.com/caldoai/skills) (MIT), kept upstream | copy its `skills/untangle-codebase/` to `core/untangle-codebase/` (gitignored), with `disable-model-invocation: false` so agents can start it, or point step 4 at another refactor skill; until then `skillcheck.py` reports it missing |
| The ponytail plugin | third-party, installed per harness | the loop expects it for all code writing and review (devloop's Ponytail section); without a plugin system, point LOCAL's Tools table at its `skills/ponytail/SKILL.md` |

## Credits

- [YasirKhan36/Ystack](https://github.com/YasirKhan36/Ystack) (MIT): the ideas behind `handoff`, repro-first bug
  fixes, the review round's loop mode, and an installer with preview and rollback plus a validator. No code copied.
  Ystack credits its own sources: [Superpowers](https://github.com/obra/superpowers) (Jesse Vincent),
  [Matt Pocock's skills](https://github.com/mattpocock/skills) and [TStack](https://github.com/t3dotgg/tstack)
  (Theo Browne); repro-first and the review loop reached us through it.
- [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT): the lean-code rules and the
  `/ponytail-*` commands the loop calls. Not bundled.
- [caldoai/skills](https://github.com/caldoai/skills) (MIT, copyright Maze): the `untangle-codebase` skill devloop's
  step 4 runs. Not bundled; the loop's own rules for that step are in devloop.

## Licence

MIT (`LICENSE`).
