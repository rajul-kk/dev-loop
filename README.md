# devstack: a skill stack for agent-driven code and research repos

A dev loop for coding agents (Claude Code, Codex, Gemini, T3 Code, anything that runs git): lints first, write, review by a model that didn't write
the work, untangle, add lints, last review, tests, step receipts, paced commits. Plus registered experiment gates,
handoffs between sessions, and hooks that enforce the rules a skill can only ask for.

## Layout

| Path | What |
|---|---|
| `core/` | generic skills: `devloop` (router), `review-round`, `gate`, `handoff`, `pr`, `explain`; devloop's untangle step uses a third-party `untangle-codebase` skill, not included (below) |
| `modules/` | optional skills: `commit-queue` (paced commits from a scheduler), `jobs` (RAM slots, detached runs, remote quota), `agent-threads` (other agents via threads) |
| `tools/` | stdlib Python tools: `loop.py status`, `hooks.py`, `gitguard.py`, `memlint.py`, `skillcheck.py`, `slots.py`, `eventlog.py`, `receipts.py`, `taskgraph.py`, `codegraph.py`, `install.py`, `stackconfig.py`, `with_slot.sh`; tests in `test_looptools.py` |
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

## Not included

The commit queue's own scheduler (`queue.py`, `timer.py`) and the push scheduler are separate programs; the
`commit-queue` module describes how to use them. Devloop's step 4 names an
`untangle-codebase` skill that is third-party and not part of this repo: install your own copy as
`core/untangle-codebase/` (gitignored), or point step 4 at your own refactor skill. Until then `skillcheck.py`
reports it as missing.

Optional: the ponytail plugin (DietrichGebert/ponytail) for lean reviews; the skills name its commands
"where installed" and work without it.

Licence: MIT (`LICENSE`).

Ideas taken from YasirKhan36/Ystack (MIT): `handoff`, repro-first fixes, the review loop mode, an installer with
preview and rollback, a validator.
