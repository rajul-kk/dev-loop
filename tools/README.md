# Tools

Small stdlib scripts behind the dev loop. Each file's docstring holds its one-line purpose and usage; this page holds
the behaviour.

| Tool | Job |
|---|---|
| `devloop.py` | one command for the rest: `status`, the owner's `pause`/`unpause`, the task-graph verbs on the `tasks.json` above the cwd, and the other tools by name |
| `flags.py` | the owner's flags: named states with a scope and expiry (pause, and the ones built on it) |
| `agents.py` | the agent registry: each agent's roles, best first, and its channel |
| `handoffs.py` | the ledger of reviews, triage and work sent to other agents, until each is triaged or flagged |
| `usage.py` | runs and units used per agent or resource, warned against the owner's budgets |
| `services.py` | the daemons and periodic commands this machine keeps running, and `tick`, which starts and runs them |
| `loop.py` | one status call: tasks, jobs, machine, commit timer, watches, memory drift, usage warnings |
| `ps.py` | one table of what runs: sessions and their claims, agents, open handoffs, jobs in slots, services |
| `taskgraph.py` | task graph: order, claims, waves, ambitions |
| `slots.py` | job slots with a RAM budget |
| `dispatch.py` | a first-come queue in front of the slots, so jobs that wait get their slot in turn |
| `launch.py` | run a command under a slot, detached, with a run id, pinned input files and its measured peak RAM |
| `with_slot.sh` | the older bash launcher: a slot, a log and an `end` event, with no run id (the caller detaches it) |
| `eventlog.py` | append-only event log shared by jobs and sessions |
| `receipts.py` | a record that each loop step ran, the last review tied to the content being committed |
| `memlint.py` | drift checks for memory files and the lint lists; ranks the lints that fit given files |
| `learn.py` | the learning log: incidents, what each taught, lint hits, job timing |
| `resume.py` | keeps claims in step with their sessions and resumes a session gone idle with work left |
| `codegraph.py` | import graph and git co-change for untangle |
| `skillcheck.py` | the skills folder is complete and linked into every harness |
| `hooks.py`, `gitguard.py` | harness hooks and git hooks that enforce the hard rules |
| `install.py` | link skills and add hooks, with rollback |
| `stackconfig.py` | per-machine settings over portable defaults |
| `stalelock.py`, `container_done.py` | helpers |

## taskgraph.py

`tasks.json`: `{"tasks": {id: {deps, status, what, serves?, uses?, claim?}}, "ambitions": {aid: {what, confidence, checked, status?}}}`.
Status is `todo`, `running`, `done` or `dropped`; `deps`, `serves` and `uses` are lists of ids or names.

- **Ready:** a todo task whose deps are all done. A dropped dep blocks it until it is re-planned.
- **Claims:** `claim` sets the task running with `{agent, at, until}` and is refused while another agent's claim is
  live. `renew` extends your own; `done`, `drop` and `release` end it (with an agent named, recorded as `ended_by`). An expired claim can be taken over;
  `check` lists it. Reviewers only read and never claim. Writes are atomic under a lock file. Each claim and renew
  is also an event-log line naming the graph, which is how `resume.py` finds every project's graph.
- **Order and parallelism:** `deps` chain tasks; `uses` lists what a task holds while running (`heavy`,
  `slot:medium`, `reviewer`, `file:<path>`). `plan [aid]` prints waves (wave 1 can start now; running tasks sit in
  wave 1), "free now" (wave-1 tasks that are todo and unclaimed), and tasks in one wave that share a resource and
  so should run one after another (advisory: nothing enforces it).
- **Goals:** `goals.md` holds each goal's prose under a heading tagged `[task: <id>]`; `goals` lists headings to pop
  and live tasks with no heading.
- **Ambitions:** a task serves an ambition through `serves`. State is derived, never stored: retired,
  needs-hash-out (no live goal), goals-done (every goal done), in-progress. Retirement is the one stored state
  (`retire <aid> <why>`).

## slots.py

A job takes a slot of its class (light <= 4, medium <= 2 unless `SLOTS_MEDIUM_LIMIT` raises it, heavy <= 1 at once) and reserves its peak RAM. It starts
only if its class has a free slot, all reservations fit in physical RAM minus 4 GB, free RAM now is at least its
peak plus a margin (`SLOTS_MARGIN_GB`, default 2; slots taken in the last 5 minutes count against free RAM, since
their jobs may not have allocated yet), and, for medium, no heavy job runs while free RAM is under
`SLOTS_MEDIUM_MIN_FREE_GB` (default 4). The folder is `SLOTS_DIR` or the config's `slots_dir`. Holders are files in
`slots/<id>.json`; one whose pid exited or that ran past twice its expected time is dropped. A heavy slot also
creates the `heavy/` folder (with `owner.txt`) for sessions that check it, and is refused while that folder exists.

## dispatch.py

Without a queue, slots go to whoever asks first at that moment, so a heavy job that keeps retrying can lose to a
stream of light ones. `dispatch.py` puts a queue in front: `request <job> <class> <GB> <min> <pid>` files a ticket
(`queue/<id>.json` in the slots folder) and prints its id; `wait <ticket> [--timeout-min N]` (default 60) blocks
until the ticket gets a slot and prints the slot id, which is released with `slots.py release` as before. Each
waiter's poll (every 30 s) runs the same decision under one lock, so no separate process is needed: tickets are
taken in request order; one refused for RAM holds back every later ticket until RAM frees, and one refused only
because its class is full lets later tickets of other classes pass (later tickets of its own class still wait
behind it). A ticket whose pid has exited is dropped; one that times out is withdrawn;
a job that could never fit (more than RAM minus 4 GB, or an unknown class) is refused at `request`. Each grant
logs a `granted` event. `status` and `loop.py status` list the waiting tickets in order. `slots.py acquire` with a
pid joins the queue: its first call files a ticket for that job and pid, and each call runs a pass and returns the
slot once the ticket is granted (otherwise `queued: <position> of <n>`), so a caller polling it, like
`with_slot.sh`, takes its turn; when the caller exits, its ticket is dropped (and `status` stops listing it at
once). Without a pid it is refused while tickets wait. Requests in the same clock tick keep their arrival order.

## launch.py

`launch.py [--pin FILE]... [--fg] <dir> <job> <class> <GB|auto> <expected_min> <wait_min> <log> <cmd...>` takes the
same arguments as `with_slot.sh`. It prints a run id, logs a `queued` event with it, and starts a detached worker
that outlives the shell and the agent's tool call (`--fg` runs it in place). The worker files a queue ticket, waits
up to `wait_min` for its slot, runs the command in `<dir>` with its output in `<log>` (relative to `<dir>`), then
appends `rc=<code>`, releases the slot and logs `end` with `rc`, `run`, `out` and `peak_gb`. Every outcome ends
with an `end` event carrying the run id, so `eventlog.py wait run:<id>` always wakes: `rc=no-slot` when the wait
runs out, `rc=changed` when a pinned file changed while the job queued (it does not start; relaunch to run the new
code), `rc=launch-error` with the traceback in the log if the launcher itself fails.

- **Pinned files:** every argument that names a file under `<dir>` (the script and its inputs) plus each `--pin`
  (a module the script imports, a config it reads). Files over 100 MB are pinned by size and modification time.
- **Peak RAM:** on Windows the whole process tree's (a job object the command starts inside); elsewhere its
  largest single process's, so a job of several big workers is under-measured. Kept in the learning log for failed
  runs too. The slot reserves the highest of the job's last five peaks plus 25% (at most what the machine can
  reserve) when that is more than the GB asked for; `auto` takes it, or the class default (light 1, medium
  3, heavy 8 GB) before the job has a measured run.
- On Windows `bash` and `sh` run Git's bash (not WSL's in System32), with no console window; the machine is kept
  awake while the job runs.

## eventlog.py

One JSON line per event in `EVENTLOG` (or the config's `events_log`): `t` (local time), `job`, `event`, plus
details (`emit("g92e", "start", pid=1234)`). `state()` gives each job's last event in the current file, so after a
crash or reboot one call shows what ran and how it ended. Reads only the last 1 MB; before an append, a file over
5 MB is rotated to `<name>.1.jsonl`, so `state()` no longer sees jobs whose last event was before the rotation.
`wait <target>...` polls every 30 s (for up to 12 h, `--timeout-min`) until each target's last event ends it,
and prints them. A target is a job name (its last event is `end`, `run-end`, `recorded`, `downloaded` or `failed`),
`run:<id>` (one `launch.py` run; another launch of the same job name never wakes it) or `task:<id>` (a task-graph
task marked done or dropped, in any graph). `--since <local ISO time>` ignores earlier events, for a job name reused across
launches. Run it as a background command and Claude Code wakes the session when it exits. `launch.py` and
`with_slot.sh` log `end rc=<code>` themselves, so a slot job needs no one watching.

## ps.py

`devloop.py ps [--json]`: one row per thing that runs, across every project `resume.py` finds (the config's
`tasks.json`, each one claimed in the event log, each one a recent session worked in). Columns: kind, id, project,
state, detail.

| Kind | Rows | State |
|---|---|---|
| `session` | each agent id holding claims, with a transcript here | `running` (its id is in a running command line), or `idle <n> min` since its transcript last changed; `PAUSED` when a pause covers it |
| `claim` | claims whose holder has no session here (a delegated thread, another machine) | `no session here` |
| `agent` | each registry agent; detail: roles, channel, its open handoffs | `in service` or `down until <t>`; `PAUSED` |
| `handoff` | each one sent or replied | `sent`, `expired`, `replied` |
| `job` | each slot holder | `running`, or `overdue` / `process gone` for a stale one, shown, not removed |
| `service` | each entry in `services` | as `services list` |

A session row names the open handoffs sent for tasks it holds in that graph ("waits on"). It only reads: stale slot holders are left for
`slots.py` to clear, and one broken source gives one `error` row without hiding the others.

## flags.py

The owner's standing instructions as data: each flag has a name, a scope (`all`, `project:<folder holding the
tasks.json>`, `agent:<x>`), a reason, the time set and an optional expiry (`--for 30m|8h|2d`); `--here` names the project whose `tasks.json` is above the current folder. They live in
`flags.json` beside the event log (not in the log, which rotates), written atomically under a lock; each set and
clear is also an `owner` event. Expiry is checked wherever a flag is read, so nothing has to run to end one. A
damaged file reads as a pause of everything until the owner clears it. `loop.py status` lists every live flag,
a pause first as a PAUSED line. `agent:<x>` covers an agent id `<name>:<session>` when `<x>` is the whole id or
either part, and a registry agent of that name; `away` takes no agent scope (an agent has no owner questions of
its own).

| Flag | Read by | Effect |
|---|---|---|
| `pause` (`devloop.py pause`) | `hooks.py stop`, `resume.py run`, `agents.py for`, `handoffs.py send`, `ps.py`, the status block | sessions in its scope may stop, none is resumed; a registry agent paused by name or by a pause of `all` gets no new handoff and `for <role>` skips it (a project pause leaves agents alone); running and queued jobs are not touched |
| `away` (`devloop.py away`, `back`) | `flags.py can <power>`, the status block | the owner is away: in its scope an agent may take the owner decisions named in `away_powers` in `~/.devstack.json` (empty by default, so none), tagging each `decisions.md` row with the line `can` prints; any other owner question goes in `handoff.md` and the agent works on |

## agents.py

The agents this machine can hand work to, in `~/.devstack.json` under `agents`: `{"<name>": {"roles": [...],
"channel": "<thread id or delegate tool>"}}`. Roles are the names in the `orchestration` Roles table (`reviewer`,
`triage`, `writer`, `search`) or any other name a skill asks for; an agent lists them best first, so `agents.py for reviewer` names first those
for whom reviewing comes earliest in their list. Unknown fields, a missing or empty `roles` and wrong types are
refused with the agent's name. `devloop.py agents list|for <role>|down|up` runs it.

An agent that is out of quota or failing is marked down for a while (`agents.py down <name> [--for 5h] [reason]`,
5 hours by default, or `up <name>` to undo it), in `agents-state.json` beside the event log; `handoffs mark <id>
quota` does this for the handoff's agent, and so does `mark <id> failed --for <duration>` (`30m`, `5h`, `1d`). `for <role>` leaves a down agent out, so the next agent of that role
takes over, and lists it in parentheses; the status block shows each down agent until its time runs out.

## handoffs.py

Every review, triage or piece of work sent to another agent, in `handoffs.json` beside the event log (written
atomically under a lock); one sent `--task <id>` also records the `tasks.json` above the cwd (or the config's `tasks`; refused with neither), so `ps` ties it to
that project's task. The sender records each state; the recipient only runs the line `send` printed
(`eventlog.py emit handoff-<id> end findings=N`), which wakes a `wait`. States: `sent`, then `replied` (back, not
yet triaged), `quota` or `failed`; `replied`, then `triaged` or `failed`; `failed`, then `replied` (a late reply); each with a note, and `mark` refuses any
other step; a `sent` one past its due time (`--due`, 45 minutes by
default) reads as `expired`, computed when read, so nothing has to run to expire it. `send` refuses an agent missing
from the registry, an id with characters other than letters, digits, `_`, `.` and `-`, and an id still sent or
replied. `wait <id> ...` returns at once for one already marked, and otherwise when each has an end
event since it was sent, or when the last falls due. `list` shows the open ones (`--all`: every one); the status block lists them,
an expired one as EXPIRED. Each accepted `send` also counts one run for that agent in `usage.py`.

## usage.py

`usage.jsonl` beside the event log: one line per use (time, resource, amount, note), appended under a lock and
never rotated, so a budget's window always has its whole history. `handoffs.py send` adds one run per handoff;
`usage add <resource> [amount [note]]` records anything else (GPU hours, a paid run). `budgets` in
`~/.devstack.json` (`{"<resource>": {"limit": 30, "per": "7d", "warn": 0.8}}`, none by default) sets a limit per
rolling window; `usage list` shows each budget's use and level (WARN at `warn` of the limit, OVER at it) and any
resource with no budget over the last day; the status block shows a `usage:` line only for budgets at WARN or OVER,
or a bad `budgets` entry. Budgets only warn: nothing is refused. A run count is a proxy for a provider's quota, not a
reading of it.

## services.py

What this machine keeps running, in `~/.devstack.json` under `services`, each `{"start": [argv], "cwd": "..."}` plus
either `"lock"` (a daemon: alive while some process holds an OS lock on that file) with an optional `"marker"` (a
file the daemon keeps while it should run, so a stop by the owner, who deletes it, reads as `stopped`, not `down`), or
`"every_min"` (a periodic command). `~` is expanded in every path and argument; a relative `lock` or `marker` is
under `cwd`, as the daemon sees it. A daemon must take its own lock, so a second start exits at once; a periodic
command is run to completion, with `every_min` as its time limit. Output goes to `service-<name>.log` beside the event
log. For example:

    "services": {
      "commit-timer": {"start": ["pythonw", "timer.py"], "cwd": "~/.commit_schedule",
                       "lock": "timer.lock", "marker": "TIMER_RUNNING"},
      "resume": {"start": ["pythonw", "<tools>/resume.py", "run"], "every_min": 15}}

`devloop.py tick` is the one command the OS schedules (every 15 minutes, or as often as the shortest `every_min`): it
starts each daemon that is `down` (lock free, marker present or none set), then runs each periodic command that is
`due` (its last run started at least 0.9 x `every_min` ago, so a 15-minute command runs at every 15-minute tick),
recording the start of each run in `services.json` beside the event log; each start, run (with its exit code) and
error is a `services` event, and one service's error never stops the others. A second tick while one runs exits at
once. `services list` shows each state (alive, down, stopped, due, ran <time>), as does the status block; `services
start <name>` starts one now, even a stopped daemon, and `services start` starts everything that is down or due; both
refuse while a tick runs. A daemon with a marker that has never run reads as `stopped`: start it
once with `services start <name>`. Names other than letters, digits, `_`, `.` and `-`, unknown fields, empty paths or arguments, a missing `start`, both or neither of
`lock` and `every_min`, `every_min` not a positive number, and `marker` without `lock` are refused.

## receipts.py

A receipt is an event-log line with `job: "receipt"`, `event: <step>`, `repo` and `blobs: {path: git blob hash}`
(plus `skip: reason` when the owner skipped the step). Only receipts from the last `WINDOW_DAYS` (3) count. Each
path needs `review` and `untangle` receipts (any content) and a `last-review` receipt for the exact blob being
queued, so an edit after the last review is unreceipted; a skip counts for its step. The commit queue warns on gaps.

## memlint.py

Finds INDEX.md lines that differ from an account's MEMORY.md copy (`--fix` rewrites those copies first), lint
ranges ("L1-Lnn", "A1-Ann") that don't match the lint files, repeated lint ids, and two memory files sharing a run of words. Links to unwritten memories are not errors.
`lints` prints the lint table; `next L|A` the next free id (retired ids stay taken); `prune [logs]` (default: the config's `lint_logs`) lists manual lints no log cites,
likely duplicates and tool-named lints without "Enforced by"; `retire` moves one to `lints-retired.md`.
`lints --for <files>` ranks lints by the words they share with the files, each weighted by how few lints use it, and
puts first any lint that names one of the files; it prints the top 15 with the shared words.

## learn.py

One JSON line per record in `learn_log` (default `~/.devstack/learning.jsonl`; never rotated, unlike the event log):

| Record | Written by | Holds |
|---|---|---|
| incident | `finding` (a fixed review blocker or should), `scan` (in each `loop.py status`: a FAIL verdict or an `end` with rc other than 0 in the last 7 days of the event log, once per job and kind) | id, source, what, repo, severity |
| decision | `decide`, or `finding` naming an existing lint | the incident, `lint` (new), `widened`, `missed` (an existing lint should have caught it: a repeat) or `none` with why; a lint id must exist |
| hit | `hooks.py` when bash-guard denies an L15 heredoc or comment-check flags L145 | lint, where |
| timing | `slots.py release` after a run that exited 0 (`with_slot.sh` passes the exit code), or `holders` dropping a job past twice its estimate | job, class, expected and actual minutes |
| peak | `launch.py` after every run, failed ones included | job, peak GB, exit code |

`report` (and the status line) gives open incidents and the oldest age, repeats per lint in 30 days, hook hits in 30
days, the enforced share of all lints, "make a check" (lints missed twice or more that no tool enforces) and, per job
class, the median actual/expected time.

## resume.py

It watches every project, with no list to keep: the graphs are the config's `tasks`, each graph named in the event
log's `taskgraph` claim and renew events (`taskgraph.py claim` writes one, with the graph's full path), and the
nearest `tasks.json` above the last `cwd` of each transcript written in the last 3 days. `check` and `run` take one
`tasks.json` to look at that graph only.

A session is due when it claimed or ended a task in the graph, still holds one or has free agent tasks, its
transcript (`projects/*/<session id>.jsonl` under each of `account_dirs`) has been idle `resume_idle_min` (30)
minutes, it is not parked, and no running process names its full id on its command line (a session quiet while it
waits on a job is still alive; resuming it would start a second copy). A session is parked when its last stop gave a `Stopping:` reason; it is due again once a job
finishes after that stop, or a task in its graph is marked done (a dependency it waited on). `check` lists due sessions, as does the status block's "resume due" line.

`run` first keeps the claims in step with their sessions, in every graph: a claim with under an hour left whose
session is still running and wrote to its transcript within the 4-hour lease is renewed (so a working session's
claim never lapses unnoticed), and an expired claim whose session no longer runs and has been idle
`resume_idle_min` is released with the holder recorded as `ended_by`. Claims by agents with no transcript under
`account_dirs` are left alone. "Running" means a process names the session id on its command line (a resumed or
relaunched session); one started without its id there is never renewed, so it renews its own long claims. Each change is an event-log line (`resume upkeep`). This part needs no
`resume_cmd`. It then launches `resume_cmd` for the first due session across all graphs (task holders first), at
most once per `resume_idle_min` per session and at most `resume_max_per_day` (6) times in any 24 hours, detached, in the transcript's last `cwd`, filling in `{session}` (the full id), `{prompt}` (read `handoff.md` and the
snapshot, then carry on), `{cwd}` and `{account}` (the account dir the transcript is under); `resume_env` adds
environment variables with the same fields, such as `{"CLAUDE_CONFIG_DIR": "{account}"}` so each session resumes on
its own account. A session whose project, or everything, is paused is not launched; its claims are still kept. `resume_cmd` is empty by default because launching agents uses quota; `run` then only keeps the
claims. Run `resume.py run` every 15 minutes either way: as a periodic service (`services.py`), or on its own, on
Windows a Task Scheduler task running `pythonw <tools>/resume.py run`, elsewhere a cron line
`*/15 * * * * python3 <tools>/resume.py run`. To resume
sessions too, set `resume_cmd` in `~/.devstack.json` (for example `["claude", "--resume", "{session}", "-p",
"{prompt}"]`, plus the permission mode the owner allows for unattended runs).

A session that is still open (T3 Code and similar keep the agent process alive between turns) is never resumed;
for those, the agent itself waits in the background on what it needs (`eventlog.py wait run:<id>` or
`task:<id>`) and is woken when it ends.

## codegraph.py

Imports (by `ast`, nothing runs) and co-change from the last `--commits` (400) commits. Reports hidden links (no
import, changed together in >= 3 commits and >= 50% of the rarer file's changes), needless links (an import between
files changed >= 3 times each but together in <= 25% of the rarer one's), volatile imports (a non-test module
importing one that changes at least twice as often) and cycles. Cached in `.git/codegraph.json`, keyed by HEAD,
`git status --porcelain` and the arguments, so a second edit to an already-dirty file can reuse a stale result.

## skillcheck.py

Flags a skill folder without a valid `SKILL.md`, an installed skill missing, copied or mislinked in a harness
folder, a dangling link, a skill devloop names that doesn't exist or one devloop never names, and a missing
`LOCAL.md`.

## hooks.py and gitguard.py

| Hook | Does |
|---|---|
| `hooks.py session` | puts `loop.py status` into the session context |
| `hooks.py bash-guard` | denies a python/sed/perl/node/cat/tee heredoc whose body holds a backslash sequence that arrives changed (the Bash tool halves every `\\`, even under a quoted delimiter; an unquoted one also lets bash rewrite `\$`, `` \` `` and a line-ending backslash; a lone `\n` or `C:\Users` arrives intact), a hand `git commit`/`push` in a queued repo, and, with `block_hand_pushes`, any hand push, remote change or repo creation |
| `hooks.py memory-check` | runs memlint after a write under a memory folder |
| `hooks.py comment-check` | after an Edit/Write of a code file, tells the agent to trim a docstring over 3 lines under a def or class (Python), a comment narrating history or reviews (dates, "changed from", "per the review"), or comment-only lines over a quarter of 15+ lines (lint L145) |
| `hooks.py stop` | for a session that claimed or ended a task in the project's `tasks.json` (nearest one above `cwd`, else the config's `tasks`; claims end in the first 8 characters of the session id, `done` records `ended_by`): refuses the stop while it holds a live claim or an agent task is free (todo and ready, or running on an expired claim), naming them, unless the owner has paused everything or this project (a `pause` flag) or the last message has a `Stopping: <reason>` line; at most `stop_nudges` (8) nudges in a row without progress (a claim or `ended_by` change resets the count), kept under a lock in `stop-nudges.json` beside the event log; a session with a background task running (such as `eventlog.py wait`) may stop, since Claude Code wakes it when that task exits; each nudge, wait and reasoned stop is an event-log line |
| `hooks.py pre-compact` | for the same sessions: writes `handoff-auto-<session8>.md` beside `tasks.json` (held and free tasks, `handoff.md` age, the last three assistant messages from the transcript) and prints text Claude Code adds to the compaction prompt. It does not block: Claude Code compacts anyway once the context is too long. After compaction, `session` points the same session at `handoff.md` and its own snapshot |
| `hooks.py stuck` | on a failed tool call (`PostToolUseFailure`): counts identical calls (tool and input) per session in `stuck.json` beside the event log; on the 3rd failure, and every 3rd after, tells the agent not to rerun it unchanged; the 3rd opens a `stuck` incident in the learning log |
| `gitguard.py` pre-commit, pre-push | in an agent's shell only (an env marker from the config's `agent_env_markers`): commits only with the queue's private index (`GIT_INDEX_FILE`), pushes only for branch pairs in the repo's queue `plan.json` or the push scheduler's `branches.json` (the scheduler's `<sha>:<branch>` chunks included) |

A hook that hits an exception exits 0, so a broken hook never blocks work. `gitguard.py check` shows the
pre-commit decision for this shell and repo.

## install.py

Links every `core/*` skill and each configured module into each harness skills folder (a junction on Windows), and
adds the seven hooks to each account's `settings.json`. A folder in the way, or a file it rewrites, is backed up
first. With no config file, `--apply` writes `~/.devstack.json` with the defaults (and `--modules`), and copies
`LOCAL.example.md` to `LOCAL.md` if missing. Each run is recorded in `~/.devstack/install-<time>.json` for
`--rollback`; running it twice changes nothing.

## stackconfig.py and stalelock.py

`stackconfig` reads `~/.devstack.json` (or `$DEVSTACK_CONFIG`) over defaults under the home folder; unknown keys
are an error, so a typo can't fall back to a default silently. `stalelock` renames a stale lock to a unique name
before deleting it, so only one waiter wins, and puts it back if a live holder took it meanwhile.
