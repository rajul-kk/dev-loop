# dev-loop - a skill for long-running agent work

**Give your coding agent a project it can carry across sessions.** The `devloop` skill turns a goal into
a queue of tasks, guides the agent through implementation, review and testing, and tells it what to save
so the next session can pick up where it left off. You can use one thread for weeks or let several share the work.

For example, one thread starts a long test run and records the job ID. A second thread sees the first task
is claimed and picks up an independent fix. Tomorrow, a fresh session reads the handoff, checks how the run
ended and continues from the result. The threads share project files, so they can coordinate without sharing
their entire chat histories.

## How much setup does it take?

**Start with the core skill for one agent.** The [plugin](#or-install-it-as-claude-code-plugins) is the shortest
way to try the workflow. For shared tools and automation, follow the [quick start](#quick-start) once per machine.
The Claude Code plugin includes skills and hooks. The Codex plugin includes core skills only.
Neither plugin configures your projects or starts a background service.

| Goal | What to set up |
|---|---|
| Resume after a break or a context reset | Have the agent maintain [project records](#project-state-one-source-per-fact), especially `handoff.md`. The Claude Code pre-compaction hook also saves a snapshot. |
| Share a task queue across threads | Use the core tools. Point participating sessions at the **same** `tasks.json` and have each claim a ready task under its own session ID. Separate clones with their own files have separate queues. |
| Keep parallel jobs within available RAM | Enable `jobs` and launch through its shared slots. Jobs can wait for capacity. Programs started outside the launcher can still consume RAM. |
| See decisions and alerts in one inbox | Enable `orchestration-ext` and list the participating project folders. The [owner inbox](#owner-inbox-and-tool-updates-orchestration-extension) collects questions and alerts. Sending notifications needs separate setup. |
| Restart idle sessions automatically | Configure `resume_cmd` and schedule [the resume service](#install). A task claim alone starts no new thread. |

### Using it from chat or a terminal

**In your agent's UI**, use the [setup prompt](#or-let-your-agent-install-it) if the agent can run shell commands.
Once configured, try this in a project with a shared task list:

> Use devloop. Read the handoff, check running jobs and claim the next ready task. Leave other sessions' claims
> alone. Before stopping, record what changed, what still needs my input and what to do next.

**In a terminal**, run these from the dev-loop clone. Replace the example path with your project's task file.

    python tools/devloop.py status --tasks /path/to/project/tasks.json
    python tools/taskgraph.py /path/to/project/tasks.json plan

Use your existing agent chat for day-to-day work. There is no standalone dashboard. The terminal lets you
inspect project records even when the agent is idle.

## Quick start

Needs git and Python 3.10+ (`python3` works too; the hooks use whichever interpreter ran the installer). Nothing
changes until `--apply`; `--rollback` undoes it, keeping any file you have edited since.

    git clone https://github.com/rajul-kk/dev-loop.git ~/.claude-shared-skills
    cd ~/.claude-shared-skills
    python tools/install.py                      # preview: the links, hooks, config and LOCAL.md it would write
    python tools/install.py --apply              # core on a fresh install, keeps existing module choices
    python tools/skillcheck.py                   # "skills ok" once untangle-codebase is in (below)

- **One third-party skill** is not bundled: copy `untangle-codebase` from
  [caldoai/skills](https://github.com/caldoai/skills) into `core/untangle-codebase/` ([Install](#install) step 4).
  Until then `--apply` makes every change but exits 1, naming it; afterwards run `--apply` once more to link it.
- **Which harness:** skills are linked into the harness folders that already exist (default `~/.claude/skills`). For
  Codex or another harness, list its skill folder under `harness_skill_dirs` in `~/.devstack.json` first.
- **Then** fill in the `LOCAL.md` the installer created from `LOCAL.example.md`, and tell your agent "use devloop" at
  the start of a goal. The full steps, with a check for each, are under [Install](#install).

### Or install it as Claude Code plugins

    claude plugin marketplace add rajul-kk/dev-loop
    claude plugin install devloop@dev-loop        # core: the skills, the hooks, the always-on rules
    claude plugin install jobs@dev-loop           # each add-on is its own plugin: jobs, commit-queue, orchestration-ext

- **What a plugin carries:** the skills and the harness hooks. Its session hook puts the always-on rules
  (`ALWAYS.md`, and each add-on's own) into the agent's context, and the hooks run the first Python that starts
  (`python3`, `python`, `py`). It does not write git hooks, `~/.devstack.json`, `LOCAL.md` or the starter lints: for
  those, run `install.py --apply` from a clone as well. With the plugin enabled in an account, `install.py` leaves that
  account's harness hooks out (and removes ones it wrote before), so no hook runs twice.
- **Add-ons:** an add-on plugin's skills load at once, but its status and tools stay off until `modules` in
  `~/.devstack.json` names it; the session hook says so until then.
- **Install from GitHub or a clean clone:** a marketplace added from a working folder copies its untracked files
  (your `LOCAL.md`, project records) into the plugin cache too.
- **Codex:** `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json` carry the core skills (Codex 0.166
  lists all eight). Use `install.py` to link add-on skills. Linking skills does not install Claude Code hooks in Codex.
- The manifests are generated from the skill tree and `install.py`'s hook list: after adding a skill, module or hook,
  run `python tools/pack.py` (the suite fails while they are stale).

### Or let your agent install it

Paste this to your coding agent (Claude Code, Codex or any agent that runs shell commands):

> Install dev-loop from https://github.com/rajul-kk/dev-loop for me, following its README "Install" section in
> order. Run only the preview first and show me its output. Wait for my explicit yes before each of these: running
> `--apply` (tell me which add-ons you will pass: `jobs`, `commit-queue`, `orchestration-ext`), installing any
> third-party piece, and scheduling anything that runs on a timer. Ask me for every `LOCAL.md` and
> `~/.devstack.json` value; never guess one. Keep the rollback record it prints and tell me its path. Finish by
> running `tools/skillcheck.py` and `tools/devloop.py status` and show me both outputs.

### What to turn on

Core includes task ordering and claims. The optional `commit-queue` controls Git commits and pushes.

| Layer | What it adds | Turn on | Turn off |
|---|---|---|---|
| Core (always) | the loop, gates, reviews, handoffs, task graph and claims, receipts, lint learning, hooks | `install.py --apply` | `install.py --rollback <record>` |
| `jobs` | RAM slots, heavy lock, detached launches, remote notebook quota | `--modules jobs` | `--modules <the others>` |
| `commit-queue` | paced commits and pushes; git hooks refuse hand commits in queued repos | `--modules commit-queue`, plus your own scheduler (`commit_schedule`) | `--modules <the others>`; a repo in `guard_skip` gets no new hooks (delete any already written) |
| `orchestration-ext` | away mode, owner inbox and notifications, usage budgets, `ps`, staged tool releases | `--modules orchestration-ext`, then list each project folder under `orchestration` in `~/.devstack.json` | remove the folder from `orchestration` (staged `releases` stay machine-wide), or `--modules <the others>` |
| Resume on a timer | idle sessions with work left are relaunched | `resume_cmd` plus `resume.py run` under `services` | empty `resume_cmd`: nothing is launched, claims still follow their sessions |

`--modules` takes a comma-separated list, `all` or `none`; it is saved as `modules` in `~/.devstack.json`, so a plain
`install.py --apply` later keeps the same set. A module left out of `--modules` has its skill links removed.

## What a long project needs, and where it lives

| Over months, an agent tends to... | What the loop does about it | Where |
|---|---|---|
| lose the thread between sessions and after compaction | the project's state lives in files, not the chat; a handoff brief is rewritten before a session ends and read first on resume | project files below, `handoff` |
| redo work that already exists | before a goal, grep the log and the repo for it; finish what is there | `devloop` (goal start) |
| drift from the long-term aim | ambitions with ids, broken into chained tasks; confidence re-stated after each goal; an ambition with no live goal is flagged; contrary results, dropped tasks or changed scope trigger a re-plan, logged in `decisions.md` | `devloop` (Goals), `taskgraph.py` |
| repeat the same bug class | every fixed review finding, failed job and FAIL verdict is logged as an incident that stays open until it becomes a new or wider lint, a repeat counted against the lint that missed it, or a stated "nothing to learn"; lints are ranked for each change by what its files contain; a lint missed twice is flagged to become a check; job estimates are compared with actual run times | `devloop` steps 0, 3 and 5, `learn.py`, `memlint.py` |
| let code tangle as it grows | a mandatory untangle pass over the code each change touched | `devloop` step 4 |
| leave docs saying the old thing | a docs-update step finds stale text by grep, not memory | `devloop` step 6 |
| overstate results | registered gates (bar fixed before the run, scored once); every number in a write-up cites its output | `gate`, `review-round` (claim check) |
| skip steps late in a long session | receipts record each review and untangle step, the last review tied to the exact content committed; hooks enforce the hard rules | `receipts.py`, `hooks.py`, `gitguard.py` |

## Project state: one source per fact

| File (in the project, untracked) | Owns |
|---|---|
| `tasks.json` | task ids, status, order (`deps`), what each task holds (`uses`), which ambition it serves, ambition confidence |
| `ambitions.md` | the long-term aims, one heading per ambition id |
| `goals.md` | the next 1-2 days of goals, one heading per task (`[task: <id>]`), with how we know each is done |
| `context.md` | the log: what happened, when, what launched, what failed; past about 400 lines, older entries move to `context-archive.md` |
| `decisions.md` | one row per decision (who, why, evidence, what it supersedes), so a later session doesn't undo it by mistake |
| `handoff.md` | the current state for the next session: goal, decisions (by id), open owner questions, running jobs, next action, what not to do |

`python tools/taskgraph.py <tasks.json> plan` is the one view of what runs next; `goals <goals.md>` reports goal headings and
tasks that have drifted apart.

## A session

1. **Start or resume.** Read the status block (`loop.py status`), then `LOCAL.md` once per session, then
   `handoff.md` if there is one (check its running jobs and next action against reality), `goals.md`, the
   `context.md` tail and `tasks.json`.
2. **Claim the task** (`taskgraph.py <tasks.json> claim <id> <agent>:<session>`): a 4-hour lease held by that
   session. End it with `done` or `release`; `resume.py run` renews it while the session runs and releases it once
   the session has ended and the lease expired.
3. **Run the loop** below on each change, starting with `devloop`. While a job, review or owner answer is pending,
   work the next free task (`plan` lists them), one change at a time.
4. **Long jobs** get a `context.md` and event-log line at launch, failure and finish.
5. **End or compact.** Write the handoff brief and a `context.md` line. A Stop hook sends a session that still
   holds a task, or has free tasks waiting, back to work unless it gives a reason; before compaction a hook saves a
   state snapshot beside the handoff. A session waiting on jobs runs `eventlog.py wait` in the background and is
   woken when they finish; one that goes idle with work left can be resumed by `resume.py` on a timer (opt-in).

**Project scope.** Use `--here` or `--scope project:<absolute-folder>` for one project. Existing short-name pauses remain in force until cleared by their original scope. Reissue any old project away grant with `--here`.

**Pausing.** `python tools/devloop.py pause [--here | --scope project:<absolute-folder>] [--for 8h] [reason]` is the owner's switch,
for everything or one project (the folder holding its `tasks.json`), optionally for a set time: the Stop hook lets
those sessions stop, `resume.py` launches none of them (it still keeps claims), and the status block tells each agent
to finish the step in hand, write the handoff, claim nothing new and stop. Running jobs carry on and queued jobs
still get their slots. `devloop.py unpause [--scope ...]` lifts it. Pressing Esc still interrupts one session; the
pause stops the loop starting it again. The pause is one of the owner's flags (`flags.py`): a named state with a
scope (`all`, `project:<absolute-folder>`, `agent:<id or name>`), a reason and an optional expiry, which other tools read the same way.
How agents use all of this (controls, claims, other agents, handoffs, services and the tick) is one skill,
`orchestration`. Away mode, the owner inbox, usage budgets, `ps` and staged releases are the opt-in
[orchestration extension](#add-ons).

**One command.** `tools/devloop.py` runs the other tools: `status`, `pause`, `unpause`, `flags`, `tick`, every `taskgraph.py` verb
(`plan`, `claim`, `done`, ...) on the `tasks.json` above the current folder, and `agents`, `handoffs`, `services`, `install`, `skills`, `sessions`
(`resume.py`), `events`, `learn`, `slots`, `queue`, `launch`, `receipts`, `brief`; with the extension also `away`, `back`,
`inbox`, `ps`, `usage` and `releases`.

## The loop

| Step | What happens | Skill | What you get |
|---|---|---|---|
| 0-1 | list the lints that apply, plan | `devloop` | "Lints applied: ..." in the notes |
| 2 | write under the ponytail rules; a bug fix starts with a failing repro | `devloop` | the smallest change, with tests |
| 3 | review round: own review, lean review, a second review, triage ledger | `review-round` | findings with severity and outcome |
| 4 | untangle the code the change touched | `untangle-codebase` (caldoai/skills) | fewer hidden and needless links |
| 5 | add or widen lints, prune once per gate | `devloop` | a lint list that learns and stays short |
| 6 | update every doc the change made stale | `devloop` | docs that match the code and results |
| 7-9 | last review (with claim check), tests, receipts | `review-round` | a record of each step |
| 10 | commit, then a `context.md` line | the repo's own way, or `commit-queue` | small, described commits |
| - | gates, PRs, handoffs | `gate`, `pr`, `handoff` | registered results, briefs |

No step is skipped, and every report says which steps ran, which lints were added and what is left for me. The
agent acts on its own recommendation and asks only for owner decisions: pass bars, licences, outward-facing
actions, paid or quota compute, deleting my files.

**Review with one model.** With no second model configured, the review round falls back to a separate self-review
pass (fresh context where the harness allows, reading callers and tests), recorded as "self-review only".

## Add-ons

| Add-on | For | Skill or tool |
|---|---|---|
| shared machine | RAM slots and a heavy lock so parallel jobs don't overload one laptop or kill each other; detached launches pinned to the files they run, sized by learned peak RAM | `jobs`, `slots.py`, `launch.py` |
| remote compute | quota-limited notebooks (manifests, dispatch order, polling) | `jobs` |
| paced commits | a queue and scheduler that release commits at a human pace; no hand commits or pushes | `commit-queue`, `gitguard.py` |
| orchestration extension | owner away mode with delegated powers, an owner inbox with notifications, usage budgets, the `ps` view, staged tool releases and the control-flow analysis; on per project (below) | `orchestration-ext` (`extensions/orchestration-ext/`) |

The orchestration extension has two switches: the machine installs it (`install.py --modules ...,orchestration-ext`),
then each project that wants it is listed in `orchestration` in `~/.devstack.json` (absolute folders). Elsewhere
its commands refuse, `away` grants nothing and the status block shows no AWAY or usage line.

I run all of them (one main agent that alone commits, a second model reviewing every round, a third for triage,
T3 Code running them side by side), but none is needed. A module's always-on rules (`<module folder>/ALWAYS.md`)
are installed only with it, and the status block shows the commit timer only with `commit-queue`. Where a skill
names a missing module, drop only its mechanism and keep the step (a gate is still registered before its one run).

## Layout

| Path | What |
|---|---|
| `core/` | the skills every install gets: `devloop` (router, with `untangle.md` and `docs-update.md`), `review-round`, `orchestration`, `gate`, `handoff`, `pr`, `explain` |
| `modules/` | the add-on skills: `jobs`, `commit-queue` |
| `extensions/` | add-ons with their own tools and tests, on per project: `orchestration-ext` |
| `tools/` | stdlib Python tools and their tests; what each does is in `tools/README.md` |
| `studies/` | registrations of the studies that test the loop's own claims, committed before each scored run |
| `.claude-plugin/`, `.codex-plugin/`, `.agents/` | plugin manifests, written by `tools/pack.py` |
| `lints/` | 89 starter lints (architecture and code), copied into `memory_dir` on install when it has no `INDEX.md` yet; your learning step widens and adds to them there |
| `ALWAYS.md` | the always-on rules, written by the installer as a marked block into each harness's global instruction file |
| `LOCAL.example.md` | the template for `LOCAL.md` (gitignored): paths, repos, agents, machine, owner rules, and the harness tool for each verb the skills name. The skills never hold these values |

## Install

Written so a coding agent can follow it; each step says how to check it worked. Needs git and Python 3.10+.

1. **Clone and preview** (changes nothing; show the owner and ask which modules they want: `commit-queue` only
   makes sense with a commit scheduler):

        git clone https://github.com/rajul-kk/dev-loop.git ~/.claude-shared-skills
        cd ~/.claude-shared-skills
        python tools/install.py --modules all

2. **Settings.** Create `~/.devstack.json` with the keys that differ from `tools/stackconfig.py`'s defaults; usually
   `harness_skill_dirs`, `instruction_files` (get the `ALWAYS.md` block; default `~/.claude/CLAUDE.md`), `account_dirs`, `disks`/`disk_low_gb`,
   `tasks`, `modules`, `guard_skip`, `block_hand_pushes`, `agents` (the agents you hand reviews and work to: `tools/README.md`, agents.py).
3. **Install and verify:**

        python tools/install.py --modules <list> --apply   # links skills, adds hooks, prints a rollback record
        python tools/skillcheck.py                          # "skills ok" after step 4; until then it names untangle-codebase
        python tools/devloop.py status
        python -m pytest -q tools/test_looptools.py

   `python tools/install.py --rollback <record>` undoes it, keeping any file changed since. Then schedule `python tools/devloop.py tick`
   every 15 minutes (Task Scheduler, cron or a systemd timer) and list your daemons and periodic commands, such as
   `resume.py run` every 15 minutes so claims follow their sessions, under `services` (`tools/README.md`,
   services.py); or schedule `resume.py run` itself.
4. **Third-party pieces:** the ponytail plugin through the harness's plugin system (or its `SKILL.md` path in
   `LOCAL.md`'s Tools table); `untangle-codebase` from caldoai/skills copied to `core/untangle-codebase/`
   (gitignored) with `disable-model-invocation: false`. Then run `install.py --apply` again to link it; `skillcheck.py` reports "skills ok".
5. **Fill in `LOCAL.md`** (copied from the template) with the owner, never by guessing: paths, repos and their
   test commands, owner rules in their own words with dates, agents, harness tools, machine and remote limits.

Then start a session and say "use devloop" at the start of a goal.

## Owner inbox and tool updates (orchestration extension)

`python tools/devloop.py inbox` shows ready owner tasks, `Owner: ` lines in project handoffs, expired delegations
and budget alerts for the opted-in projects. Delivery is off by default. Configure `notify` and optional
`quiet_hours` to have the scheduled tick send new alerts. For reversible updates, `devloop.py releases` tests a
snapshot of the core tools before activation and keeps the previous version available for rollback. See
[setup and recovery](extensions/orchestration-ext/tools/README.md#releasespy) and the
[control-flow audit](extensions/orchestration-ext/tools/architecture.md).

## What enforces what

A skill is an instruction, and a model deep in a long session sometimes skips one, so the rules that must always
hold are also checked in code:

| Rule | Hook or tool |
|---|---|
| no hand commits or pushes in queued repos (with `block_hand_pushes`, no hand push or new remote anywhere) | `hooks.py bash-guard` (Claude Code) and `gitguard.py` as git hooks (every harness; agent shells only) |
| no skipping git hooks (`--no-verify`, `core.hooksPath`) | `hooks.py bash-guard` |
| no heredoc whose backslashes the shell tool would change (a double backslash, or bash escapes under an unquoted delimiter) fed to an interpreter, `cat` or `tee` (lint L15) | `hooks.py bash-guard` |
| docstrings and comments stay minimal (lint L145) | `hooks.py comment-check` after each code edit (Claude Code); the review's Comments bar |
| memory and skills don't drift into copies; every skill is reachable from the loop | `memlint.py`, `skillcheck.py`, in the session status |
| each loop step really ran | `receipts.py`, checked by the commit queue |
| a session working the task graph doesn't stop while it holds a task or one is free, unless it states why (`Stopping: <reason>`) | `hooks.py stop` (Claude Code; capped by `stop_nudges`) |
| compaction keeps the thread: a snapshot of held tasks and the last messages, and a summary told what to keep | `hooks.py pre-compact` (Claude Code) |
| the same failing tool call isn't retried unchanged: the 3rd failure gets a change-approach warning and an incident | `hooks.py stuck` (Claude Code) |
| a live session's claims are renewed and an ended one's released; a session that went idle with work left is picked up again (at most `resume_max_per_day`); one parked on a job or task wakes when it finishes | `resume.py run` every 15 min, as a service under `devloop.py tick` or on its own timer (launching needs `resume_cmd`); `resume.py check` in the status |
| every review, triage or work sent to another agent is on record until triaged; one with no reply by its due time shows as EXPIRED | `handoffs.py` (`devloop.py handoffs send|mark|wait|list`); `handoffs` in the status |
| a daemon that crashed or was lost in a reboot is started again; one the owner stopped (its marker file gone) is left alone; periodic commands run when due | `devloop.py tick` (`services.py`), scheduled once by the OS; `services` in the status |

The guards stop honest mistakes, not a determined agent (one that sets `GIT_INDEX_FILE` gets past gitguard).

## Not included

| Piece | What to do |
|---|---|
| my commit queue and push scheduler (`queue.py`, `timer.py`, `push_schedule.py`) | skip the `commit-queue` module, or point it at your own scheduler |
| `untangle-codebase` ([caldoai/skills](https://github.com/caldoai/skills), MIT) | install step 4, or point devloop's step 4 at another refactor skill |
| the ponytail plugin | install step 4 |
| my memory folder (my full lint history, facts, decisions) | the starter set in `lints/` is seeded into an empty `memory_dir`; a folder that already has an `INDEX.md` is left as it is |

## Credits

- [TStack](https://github.com/t3dotgg/tstack) (Theo Browne): the ideas behind `handoff`, repro-first bug fixes,
  the review round's loop mode, and an installer with preview and rollback plus a validator. No code copied.
- [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT): the lean-code rules and the
  `/ponytail-*` commands the loop calls. Not bundled.
- [caldoai/skills](https://github.com/caldoai/skills) (MIT, copyright Maze): the `untangle-codebase` skill devloop's
  step 4 runs. Not bundled; the loop's own rules for that step are in devloop.

## Licence

MIT (`LICENSE`).
