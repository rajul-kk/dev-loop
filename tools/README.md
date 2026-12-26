# Tools

Small stdlib scripts behind the dev loop. Each file's docstring holds its one-line purpose and usage; this page holds
the behaviour.

| Tool | Job |
|---|---|
| `devloop.py` | one command for the rest: `status`, the owner's `pause`/`unpause`, the task-graph verbs on the `tasks.json` above the cwd, and the other tools by name |
| `flags.py` | the owner's flags: named states with a scope and expiry (pause, and the ones built on it) |
| `agents.py` | the agent registry: each agent's roles, best first, and its channel |
| `handoffs.py` | the ledger of reviews, triage and work sent to other agents, until each is triaged or flagged |
| `usage.py` (extension) | runs and units used per agent or resource, warned against the owner's budgets |
| `inbox.py` (extension) | owner tasks, questions and alerts; optional tick delivery |
| `releases.py` (extension), `release_entry.py` | test a version, switch stable entry points, roll back |
| `services.py` | the daemons and periodic commands this machine keeps running, and `tick`, which starts and runs them |
| `loop.py` | one status call: tasks, jobs, machine, commit timer, watches, memory drift, usage warnings (extension) |
| `ps.py` (extension) | one table of what runs: sessions and their claims, agents, open handoffs, jobs in slots, services |
| `taskgraph.py` | task graph: order, claims, waves, ambitions |
| `evidence.py` | acceptance evidence: verifies a protected task's pinned manifest or build report for its attempt |
| `brief.py` | a read-only restart brief for one task (`devloop.py brief <tasks.json> <task>`): claim, lease, pause, evidence state, its goals.md section, decisions.md ids, the newest three context.md lines and its handoffs (each labelled current or earlier attempt by send time against the claim's start, with the recipient's end event, searched in the current and rotated event logs, shown apart from the reply and triage state); one JSON line of at most 1,024 bytes: long lines and the pause reason are cut, then the oldest list entries and the largest fields are dropped, each named under `omitted` |
| `slots.py` | job slots with a RAM budget |
| `dispatch.py` | a first-come queue in front of the slots, so jobs that wait get their slot in turn |
| `launch.py` | run a command under a slot, detached, with a run id, pinned input files and its measured peak RAM |
| `sweep.py` | resume a sweep by finished case, keyed on the case inputs and the code hash |
| `with_slot.sh` | the older bash launcher: a slot, a log and an `end` event, with no run id (the caller detaches it) |
| `eventlog.py` | append-only event log shared by jobs and sessions |
| `receipts.py` | a record that each loop step ran, the last review tied to the content being committed |
| `memlint.py` | drift checks for memory files and the lint lists; ranks the lints that fit given files |
| `learn.py` | the learning log: incidents, what each taught, lint hits, false alarms, job timing |
| `autolint.py` | finds mistakes the lints record, by reading code: in the edit hook, or on files and folders |
| `claimcheck.py` | lists a write-up's numbers that no data file it cites holds |
| `resume.py` | keeps claims in step with their sessions and resumes a session gone idle with work left |
| `bench.py` | is the working tree faster than a commit, with the same output, no more memory and no new tangles |
| `quality.py`, `buildreport.py`, `boundaries.py` | advisory baseline, shared report checks and import rules |
| `codegraph.py` | import graph and git co-change for untangle |
| `skillcheck.py` | the skills folder is complete and linked into every harness |
| `hooks.py`, `gitguard.py` | harness hooks and git hooks that enforce the hard rules |
| `install.py` | link skills and add hooks, with rollback |
| `pack.py`, `hook.sh` | the plugin manifests, written from the skill tree; the plugin hooks' Python launcher |
| `stackconfig.py` | per-machine settings over portable defaults |
| `onboard.py` | environment detection, autonomy presets, enrollment, resource/budget planning, terminal wizard and rollback |
| `dashboard.py`, `dashboard_page.py` | local web dashboard (`127.0.0.1`): what needs the owner (with answers to open questions), running work, each project's tasks, plan and notes, the machine, job timeline, learning trend and desktop alerts |
| `mcp_server.py` | MCP server whose one tool shows that dashboard inside a chat |
| `stalelock.py`, `container_done.py` | helpers |

The tools marked (extension) are in `extensions/orchestration-ext/tools/`, documented in its [README](../extensions/orchestration-ext/tools/README.md); they work only where that extension is on.

## taskgraph.py

`tasks.json`: `{"tasks": {id: {deps, status, what, serves?, uses?, claim?}}, "ambitions": {aid: {what, confidence, checked, status?}}}`.
Status is `todo`, `running`, `done` or `dropped`; `deps`, `serves` and `uses` are lists of ids or names.

- **Ready:** a todo task whose deps are all done. A dropped dep blocks it until it is re-planned.
- **Claims:** `claim` sets the task running with `{agent, attempt, at, until}` and is refused while another agent's
  claim is live. The attempt id, and `at`, its start, are new when the work changes hands or is claimed again after expiry;
  `renew` keeps both, and on a task without `acceptance` it also works after expiry. `renew` extends your own; `done`, `drop` and `release` end it (with an agent named, recorded as `ended_by`). An expired claim can be taken over;
  `check` lists it. Reviewers only read and never claim. Writes are atomic under an OS lock on `<file>.lock`; the file stays, so a project repo ignores `*.lock`. Each claim and renew
  is also an event-log line naming the graph, which is how `resume.py` finds every project's graph.
- **Acceptance evidence:** a task with `acceptance` (set `{}` before claiming) is protected. Claim prints its
  attempt id; `renew TASK AGENT HOURS ID`, `release`, `drop` and `done TASK AGENT ID` need that id. `renew`, `drop`
  and `done` also need a live lease (after expiry, claim again for a new attempt); `release` works after expiry.
  A `done` or `drop` that finds the lease expired just before its write is refused, and one whose write lands after
  expiry (its process suspended at the write) is undone and refused.
  While your own lease is live, `claim` is refused: renew instead.
  A trusted reviewer then sets `{"manifest": PATH, "pin": SHA256}` (numerical claim) or `{"report": PATH, "pin":
  SHA256}` for a build report from `quality.py REPO REF PROFILE OUTPUT --task TASK --attempt ID`. A frozen report
  (one with any of `checker`, `contracts` or `required_contracts`) also needs `checker`, `ref`, `author`, `review` and `review_pin` in the
  policy for an independent review receipt; an ordinary report takes none of them. Paths are relative to the graph's folder and must
  stay under it, spelled exactly. `done` runs `evidence.validate` outside the lock, then refuses if the task changed
  meanwhile; any state but `valid` (`stale`, `unknown`, `failed`, `unsupported`) refuses completion. A manifest pins
  each declared input's digest plus result, tests and review records bound to the task, attempt, command and
  toolchain, and to its `run_id` when the manifest or a record names one; numbers are parsed as exact decimals and the claim compared exactly within its tolerance. The graph and pins are trusted: this
  catches stale or mismatched evidence, not a writer who controls both pin and evidence. Tasks without
  `acceptance` keep the old rules.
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
`slots/<id>.json`; admission drops a holder whose PID exited, or a PID-less holder after twice its estimate.
A live or inaccessible PID stays reserved even when overdue. Status views mark stale and overdue holders without deleting them. On Windows, `loop.py status` also marks a holder `asleep` with the most recent sleep span when the machine slept after the holder started. It reads the power log, so a silent or overdue job can be told apart from a hung one. It changes no power settings. A heavy slot also creates the `heavy/` folder (with `owner.txt`) for sessions that check it, and is refused while that folder exists.
Optional config `resources` (`{os_reserve_gb, margin_gb, medium_min_free_gb, limits: {light, medium, heavy}}`) overrides defaults;
`SLOTS_*` environment variables take precedence over `resources`, and `slots.py status` notes active env overrides.

## dispatch.py

Without a queue, slots go to whoever asks first at that moment, so a heavy job that keeps retrying can lose to a
stream of light ones. `dispatch.py` puts a queue in front: `request <job> <class> <GB> <min> <pid>` files a ticket
(`queue/<id>.json` in the slots folder) and prints its id; `wait <ticket> [--timeout-min N]` (default 60) blocks
until the ticket gets a slot and prints the slot id, which is released with `slots.py release` as before. Each
waiter's poll (every 30 s) runs the same decision under one lock, so no separate process is needed: tickets are
taken in request order; one refused for RAM holds back every later ticket until RAM frees, and one refused only
because its class is full lets later tickets of other classes pass (later tickets of its own class still wait
behind it). **Backfill:** while a ticket refused for RAM has waited under 60 min, a later ticket may pass it if it is
expected to end (now plus its `expected_min`) before the earlier one would fit, estimated from the slot holders'
start plus `expected_min`; when the holders' ending would not free enough RAM (memory outside the slots), nothing
passes. Its `granted` event names the passed ticket in `backfill`. A ticket whose pid has exited is dropped; one
that times out is withdrawn, unless the waiter passed `withdraw=False` to keep its place. Each pass first clears dead
holders' records, then adopts any live holder named after a ticket with no slot recorded (a queue grant uses the
ticket id as its slot id, so one whose granting process died between the two writes is found again), restoring a
missing heavy owner record. Holder and owner records are written atomically;
a job that could never fit (more than RAM minus `os_reserve_gb`, default 4 GB, or an unknown class) is refused at `request`. Each grant
logs a `granted` event. `status` and `loop.py status` list the waiting tickets in order (`loop.py` with minutes waited). `slots.py acquire` with a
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
with an `end` event carrying the run id, so `eventlog.py wait run:<id>` always wakes: at `wait_min` it logs
`waiting` and keeps its place in line, and `rc=no-slot` comes only when no slot frees within 12 hours, `rc=changed` when a pinned file changed while the job queued (it does not start; relaunch to run the new
code), `rc=launch-error` with the traceback in the log if the launcher itself fails.

- **Early exit (Windows):** if the first process ends or is killed while others it started still run, the job logs
  `outlived` and keeps its slot until they finish. `end` then carries the first process's `rc` and `left`: 0 when the
  rest finished (check the job's own output: their exit codes are not known), or how many were left running because
  they used under 1% of a core for 5 minutes, which is how a helper left on purpose lets go of the slot. A process that
  only waits on a container or VM looks the same. Elsewhere the job still ends with its first process.
- **Pinned files:** every argument that names a file under `<dir>` (the script and its inputs) plus each `--pin`,
  in `<dir>` or not (a module the script imports, a config it reads). Files over 100 MB are pinned by size and
  modification time.
- **Peak RAM:** on Windows the whole process tree's (a job object the command starts inside); elsewhere its
  largest single process's, so a job of several big workers is under-measured. Kept in the learning log for failed
  runs too. The slot reserves the highest of the job's last five peaks plus 25% (at most what the machine can
  reserve) when that is more than the GB asked for; `auto` takes it, or the class default (light 1, medium
  3, heavy 8 GB) before the job has a measured run.
- On Windows `bash` and `sh` run Git's bash (not WSL's in System32), with no console window; the machine is kept
  awake while the job runs.

## sweep.py

A sweep imports it to save each finished case to an append-only JSONL and to skip finished cases after a crash. `case_key(inputs)` hashes the case's inputs as canonical JSON. `code_hash(*files)` hashes the files the results depend on, so changed code reruns every case. `save(path, key, code, row)` appends one row and syncs it to disk. `finished(path, code)` returns the cases done under that code, first dropping a row cut off mid-append (L117). With `registered=True` it refuses to resume a run that has any saved rows, from any code, unless `allow_resume=True`, and then logs a `resumed` event: a registered gate never resumes silently. The usual course is to keep the partial file as an interrupted record and start again. One process writes each results file; parallel workers each get their own.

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

## flags.py

The owner's standing instructions as data: each flag has a name, a scope (`all`, `project:<absolute folder holding tasks.json>`, `agent:<x>`), a reason, the time set and an optional expiry (`--for 30m|8h|2d`); `--here` binds to the resolved folder of the nearest `tasks.json` above the current folder.
Use `--here` or `--scope project:<absolute-folder>` for a project grant. `can` refuses another project's scope.
Legacy short project names still match existing pauses in all same-named folders. Reissue old short-name away grants with `--here`;
clear old flags by their original scope. They live in
`flags.json` beside the event log (not in the log, which rotates), written atomically under a lock; each set and
clear is also an `owner` event. Expiry is checked wherever a flag is read, so nothing has to run to end one. A
damaged file reads as a pause of everything. Repair it or explicitly clear the global pause to reset it; other writes are refused. `loop.py status` lists every live flag,
a pause first as a PAUSED line. `agent:<x>` covers an agent id `<name>:<session>` when `<x>` is the whole id or
either part, and a registry agent of that name; `away` takes no agent scope (an agent has no owner questions of
its own).

| Flag | Read by | Effect |
|---|---|---|
| `pause` (`devloop.py pause`) | `hooks.py stop`, `resume.py run`, `agents.py for`, `handoffs.py send`, `ps.py`, the status block | sessions in its scope may stop, none is resumed; a registry agent paused by name or by a pause of `all` gets no new handoff and `for <role>` skips it (a project pause leaves agents alone); running and queued jobs are not touched |
| `quiet` (the dashboard's alerts switch, or `flags.py set quiet`) | `dashboard.py`, `inbox.notify` (extension) | no desktop alert and no `notify` digest; what arrives meanwhile is marked as sent, so clearing it sends no backlog |
| `away` (`devloop.py away`, `back`; extension) | `flags.py can <power>`, the status block | only in a project opted in to `orchestration-ext`; the owner is away: in its scope an agent may take the owner decisions named in `away_powers` in `~/.devstack.json` (empty by default, so none), tagging each `decisions.md` row with the line `can` prints; any other owner question goes in `handoff.md` and the agent works on |

## agents.py

The agents this machine can hand work to, in `~/.devstack.json` under `agents`: `{"<name>": {"roles": [...],
"channel": "<thread id, or delegation route: tool, provider, model>"}}`. Roles are the names in the `orchestration` Roles table (`reviewer`,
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
from the registry, an id with characters other than letters, digits, `_`, `.` and `-`, and any previously used id, including completed or failed ones. Use a fresh id for each retry. `wait <id> ...` returns at once for one already marked, and otherwise when each has an end
event since it was sent, or when the last falls due. `list` shows the open ones (`--all`: every one); the status block lists them,
an expired one as EXPIRED. In a project opted in to `orchestration-ext`, each accepted `send` also counts one run for that agent in `usage.py`.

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
queued, so an edit after the last review is unreceipted; a skip counts for its step. A step the owner's loop turns
off (`stackconfig.loop_steps`: `review: off`, `untangle: false`, `last_review: false`) needs no receipt. The commit
queue warns on gaps. An `untangle` receipt (not a skip) also carries `graph: {before, after}`, the
`codegraph.counts` of the repo's Python files at `HEAD` and in the working tree (tracked and new), or
`graph: {error}` when there is no commit to compare with.

`receipts.py short "<why>" <paths>` is for a short-loop change (`core/devloop/SKILL.md`): one receipt that stands for
every step, for the exact content reviewed. After an edit the path needs a new one, or the full loop's receipts.

## memlint.py

Finds INDEX.md lines that differ from an account's MEMORY.md copy (`--fix` rewrites those copies first), lint
ranges ("L1-Lnn", "A1-Ann") that don't match the lint files, repeated lint ids, and two memory files sharing a run of words. Links to unwritten memories are not errors.
`lints` prints the lint table; `next L|A` the next free id (retired ids stay taken); `prune [logs]` (default: the config's `lint_logs`) lists manual lints no log cites,
likely duplicates and tool-named lints without "Enforced by"; `retire` moves one to `lints-retired.md`.
`lints --for <files>` ranks lints by the words they share with the files, each weighted by how few lints use it, and
puts first any lint that names one of the files; it prints the top 15 with the shared words.
`shape` checks the architecture lints written in four parts (`**Applies when:**`, `**Check:**`, `**Catches:**`,
`**Not:**`; at most 120 words, history goes to `architecture-lints-notes.md`) and lists the ones still in free text.
`checked <registration.md>` fails unless the file, or a `draft*.md` beside it, has a "Lints checked" part naming lints
that exist, with a reason for each. It can't tell a good reason from a poor one; the reviewer does.

## autolint.py and claimcheck.py

`autolint.py` runs in `hooks.py comment-check` after each edit, reporting only on lines the edit wrote, and as a
command on files or folders (exit 1 if anything is found). It gives advice; it blocks nothing.

| Lint | Flags | Misses |
|---|---|---|
| L143 | `subprocess` started with a literal `bash`, `python` or `python3` | a name built at run time, `shell=True` |
| L162 | `config.get(...) or {}` (or `[]`), where false, 0 and "" pass as absent | other validators |
| L72 | a shell script of two or more steps where nothing notices a failed one | a pipeline's lost exit code, tools that log an error and exit 0 |
| L83 | an edited file that a pin file (`*pins*.json`, `.sha256` or `.txt`, up to three folders below the project root, `record/` skipped) lists under another hash; edit hook only | pins kept elsewhere, projects rooted at the home folder or a drive, edits made from a shell |

**A new check goes in only if** it fires on the recorded mistake, stays quiet on its fix (both in
`test_autolint.py`), and its hits on the existing repos, read one by one, are mostly real. A check for L29 (`all()`
over rows that may be empty) was left out: all ten hits were correct code.

`claimcheck.py <doc.md...>` takes each decimal outside code from the write-up and looks for it in the data files the
write-up cites in backticks (`.json`, `.jsonl`, `.csv`, `.tsv`, `.txt`, `.log`), at its printed precision, as it is or
as a percentage, and with the same sign when the text writes one. It lists the numbers found nowhere and the files it
could not read, and exits 1 if there are any. A listed number may be derived or cited another way: look it up. A match
is not proof. With each matching number's last digit place shifted by 1 to 9, over two projects' write-ups, it caught 88% of the wrong numbers of 4 or more digits, 59% of
3 and 28% of 1 or 2, so matches under 4 digits are counted as weak.

## learn.py

One JSON line per record in `learn_log` (default `~/.devstack/learning.jsonl`; never rotated, unlike the event log):

| Record | Written by | Holds |
|---|---|---|
| incident | `finding` (a fixed review blocker or should), `scan` (in each `loop.py status`: a FAIL verdict or an `end` whose rc is not 0, `changed`, `no-slot` or `cancelled`, in the last 7 days of the event log, once per job and kind) | id, source, what, repo, severity |
| decision | `decide`, or `finding` naming an existing lint | the incident, `lint` (new), `widened`, `missed` (an existing lint should have caught it: a repeat) or `none` with why; a lint id must exist |
| hit | `hooks.py` when bash-guard denies an L15 heredoc or comment-check flags L145 or an `autolint.py` lint | lint, where |
| false | `false <Lnn> "<why>"`, when an automatic check flagged correct work | lint, why |
| timing | `slots.py release` after a run that exited 0 (`with_slot.sh` passes the exit code), or `holders` dropping a job past twice its estimate | job, class, expected and actual minutes |
| peak | `launch.py` after every run, failed ones included | job, peak GB, exit code |

`report` (and the status line) gives open incidents and the oldest age, repeats per lint in 30 days (an incident counts once per lint), hook hits in 30
days, checks that are often wrong (two or more false alarms, at least a third of the hits: narrow or drop them), the enforced share of all lints, "make a check" (lints missed twice or more that no tool enforces) and, per job
class, the median actual/expected time.

## resume.py

It watches every project, with no list to keep: the graphs are the config's `tasks`, each graph named in the event
log's `taskgraph` claim and renew events (`taskgraph.py claim` writes one, with the graph's full path), and the
nearest `tasks.json` above the last `cwd` of each transcript written in the last 3 days. `check` and `run` take one
`tasks.json` to look at that graph only.

`resume-state.json` beside the event log keeps ordered park/wake state and launch reservations under one lock.
On first use it imports events still available in the current and previous logs. A reservation is stamped under the
lock and raised to the clock after its write, so a scheduler suspended in between counts from when it landed. A failed
spawn releases exactly its own reservation;
a crash between reservation and launch conservatively consumes capacity until expiry.

For another harness, `session_adapter` can name an absolute path to an owner-supplied Python file. Its `transcripts(prefix)`
returns activity file paths for matching session ids (empty prefix: all); modification time measures activity.
`identity(path)` returns `(full_id, cwd, account)` as strings and `running()` returns a collection of live full ids.
The adapter replaces the default file layout and process-name check for discovery, claims, resume and `ps`.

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

`python tools/codegraph.py . --paths tools extensions/orchestration-ext/tools --roots tools extensions/orchestration-ext/tools --json` scans Python imports and compares them with
co-change over the last 400 commits by default. It reports hidden, needless and volatile links, cycles across all
imports and eager cycles separately. Edges carry a phase (eager, deferred inside a function, or type-only under
`TYPE_CHECKING`) and spelling (bare, package or relative). Explicit roots index targets beyond the scanned paths;
plain scripts also look beside themselves. See `errors` for ambiguous roots or parse problems and `unresolved`
for unknown imports. Static imports are estimates: dynamic imports, package side effects and runtime path edits
are outside the model. Each invocation reads the current files. `counts(repo, ref=None)` gives the number of files,
imports and each kind of link for a commit or the working tree, resolving imports the default way (packages, and
scripts beside each other); pass `--roots` to the CLI to see links between script folders.

## bench.py

`python bench.py <name>`, from anywhere in a repo, runs a benchmark named in the `bench.json` at its root on a commit
(`--against`, default `HEAD`; `--base DIR` for a checkout you prepared) and on the working tree. `bench.json` holds
`{"<name>": {"cmd": [...], "setup": [...], "outputs": [...]}}`; only `cmd` is needed. The commit is checked out into a
temporary shared clone, so the working tree and the repo's worktree list are never touched. Untracked files and
installed dependencies are not in that copy: use `setup` or `--base`.

Each side runs once to warm up, then `--repeats` times (default 7, at least 5) turn about. The numbers are medians. A
change is the median difference between the two runs of a round, so a busy spell that slows both cancels out, and
counts only beyond three standard errors plus 1% of the baseline (resampled from 167 timed pairs of identical code: a
wrong `faster` in 0.4% of comparisons at 7 repeats, 0.8% at 5). Time is wall time, start-up
included; memory is the whole process tree on Windows and the largest process elsewhere (`launch.run_measured`).

| Verdict | Meaning |
|---|---|
| `faster` | less time, and none of the below: the only result to keep |
| `no change` | any difference in time is within the noise |
| `slower`, `more memory` | worse by more than the noise |
| `output changed` | the `outputs` files (or, with none named, what the command printed) differ from the baseline's |
| `unstable output` | the baseline's own runs differ, so nothing can be compared |
| `more tangled` | more import cycles or hidden links between Python files (`codegraph.counts`) |

It exits 0 on `faster` and `no change`, 1 otherwise, and logs a `bench` event that the dashboard's Code tab lists.
A run that fails, or doesn't write a named output, stops it with that run's last output. The rules for when to run it
and how to climb are in `core/devloop/speed.md`.

## quality.py

From the checkout, `python -B tools/devloop.py quality . HEAD tools/quality.json ../comparison.json` writes a new
report. Use trusted sources: this executes tests with your permissions. The profile selects directories (`paths`),
Python search `roots`, pytest `tests`, generated file `outputs`, allowed external import names (`external`) and
`policy`. Include the roots and all fixtures in paths. The supplied profile runs seven smoke tests, not the full suite, over the core and extension tools.

The reference is a resolved Git commit with checkout filters. The candidate includes tracked files as they are on
disk and nonignored new files, minus deletions. CRLF-only differences are listed separately. Each side runs twice in fresh directories with scratch home,
config, logs and slots, an empty pytest configuration, local conftests, no plugin autoload and hash seed zero.
The report records file and output hashes, interpreter and installed distribution fingerprints, test outcomes,
warnings, public module function arguments, elapsed seconds and peak traced Python allocations (not process RAM).
`changes.functions` compares non-test functions, methods and nested helpers by file and qualified name. It shows physical span,
control decisions and deepest nesting, ignoring moves that only shift line numbers. Decisions count if/else-if,
conditional expressions, loops, exception handlers and match cases, excluding nested definitions. Added and
removed functions are separate entries. Use these as review prompts, not scores or blocking thresholds.
This detects differences; it does not lock dependencies or reproduce an entire machine.

`clean` concerns the selected checks and output bytes only. Inspect changes and architecture separately. A failed
baseline, missing check, unstable repeats, timeout, execution error, incomplete scan or environment mismatch is
not a clean comparison. Outcomes are advisory: read the JSON, not the process exit code. A malformed profile or
existing output fails the command. `policy.allowed` maps source globs to permitted target globs; unmatched
sources are unrestricted. Exceptions name an exact source, target and phase with a reason and an exclusive
`until` date (local YYYY-MM-DD). The report separates new, inherited, resolved and waived edges, flags expired
waivers still in use and compares eager cycle groups by membership. No hook enforces the report.

## skillcheck.py

Flags a skill folder without a valid `SKILL.md`, an installed skill missing, copied or mislinked in a harness
folder, a dangling link, a skill devloop names that doesn't exist or one devloop never names, and a missing
`LOCAL.md`.

## hooks.py and gitguard.py

| Hook | Does |
|---|---|
| `hooks.py session` | puts `loop.py status` into the session context |
| `hooks.py rules [part]` | plugin installs only: puts the always-on rules (`ALWAYS.md`, or `<part>/ALWAYS.md` for an add-on) into the session context, filled in with the configured `tools_dir` and `skills_dir` (`~/.devstack.json` first, else this copy's); notes an add-on that `modules` does not yet name, and a missing `LOCAL.md` |
| `hooks.py bash-guard` | denies a python/sed/perl/node/cat/tee heredoc whose body holds a backslash sequence that arrives changed (the Bash tool halves every `\\`, even under a quoted delimiter; an unquoted one also lets bash rewrite `\$`, `` \` `` and a line-ending backslash; a lone `\n` or `C:\Users` arrives intact), a hand `git commit`/`push` in a queued repo, and, with `block_hand_pushes`, any hand push, remote change or repo creation |
| `hooks.py memory-check` | runs memlint after a write under a memory folder |
| `hooks.py comment-check` | after an Edit/Write of a code file, tells the agent to trim a docstring over 3 lines under a def or class (Python), a comment narrating history or reviews (dates, "changed from", "per the review"), or comment-only lines over a quarter of 15+ lines (lint L145); then reports what `autolint.py` finds in the lines written |
| `hooks.py stop` | for a session that claimed or ended a task in the project's `tasks.json` (nearest one above `cwd`, else the config's `tasks`; claims end in the first 8 characters of the session id, `done` records `ended_by`): refuses the stop while it holds a live claim or an agent task is free (todo and ready, or running on an expired claim), naming them, unless the owner has paused everything or this project (a `pause` flag) or the last message has a `Stopping: <reason>` line; at most `stop_nudges` (8) nudges in a row without progress (a claim or `ended_by` change resets the count), kept under a lock in `stop-nudges.json` beside the event log; a session with a background task running (such as `eventlog.py wait`) may stop, since Claude Code wakes it when that task exits; each nudge, wait and reasoned stop is an event-log line |
| `hooks.py pre-compact` | for the same sessions: writes `handoff-auto-<session8>.md` beside `tasks.json` (held and free tasks, `handoff.md` age, the last three assistant messages from the transcript) and prints text Claude Code adds to the compaction prompt. It does not block: Claude Code compacts anyway once the context is too long. After compaction, `session` points the same session at `handoff.md` and its own snapshot |
| `hooks.py stuck` | on a failed tool call (`PostToolUseFailure`): counts identical calls (tool and input) per session in `stuck.json` beside the event log; on the 3rd failure, and every 3rd after, tells the agent not to rerun it unchanged; the 3rd opens a `stuck` incident in the learning log |
| `gitguard.py` pre-commit, pre-push | in an agent's shell only (an env marker from the config's `agent_env_markers`): commits only with the queue's private index (`GIT_INDEX_FILE`), pushes only for branch pairs in the repo's queue `plan.json` or the push scheduler's `branches.json` (the scheduler's `<sha>:<branch>` chunks included) |

A hook that hits an exception exits 0, so a broken hook never blocks work. `gitguard.py check` shows the
pre-commit decision for this shell and repo.

## install.py

Links every `core/*` skill and each configured module into each harness skills folder (a junction on Windows), and
adds the seven hooks to each account's `settings.json`, run by the interpreter that ran the installer (an account
with the `devloop@dev-loop` plugin enabled gets none, and loses any it had, since the plugin brings them). A module left
out of `--modules` (`all`, `none` or a list) has its links removed. A folder in the way, or a file it rewrites, is
backed up first. With no config file, `--apply` writes `~/.devstack.json` with the defaults (and `--modules`), copies
`LOCAL.example.md` to `LOCAL.md` if missing. The starter lints in `lints/` are copied into `memory_dir` when it has
no `INDEX.md` yet. Each run is recorded in `~/.devstack/install-<time>.json` for `--rollback`, which leaves any
file changed since the install as it is; running it twice changes nothing.

## pack.py and hook.sh

`pack.py` writes the Claude Code marketplace (`.claude-plugin/marketplace.json`: a `devloop` plugin with `core/` and
every hook in `install.py`'s list, plus one plugin per module and extension, all sharing the repo root) and the
Codex plugin files (`.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, core only). `--check` exits 1
while any is stale; the suite runs it. The plugin hooks call `sh hook.sh <hook>`, which runs `hooks.py` with the first
of `python3`, `python`, `py` that starts. In a plugin hook (`CLAUDE_PLUGIN_ROOT` set) `skillcheck` expects no skill
links, and `stackconfig` takes `skills_dir` from where the tools sit when that folder holds `core/`.

## onboard.py, dashboard.py and mcp_server.py

`onboard.py` (`devloop.py onboard`, `devloop.py detect`) is preview-first: it detects config, machine resources,
tools, harnesses, projects and active threads without mutating files or reading secrets. Presets (`autonomy`:
`supervised`, `balanced`, `autonomous`) map onto `stop_nudges`, `resume_idle_min` and `resume_max_per_day` while
preserving custom overrides unless `--force-preset` is given. `loop <full|no-triage> [--set step=value]` sets the
owner's loop (`loop` key, checked by `stackconfig.loop_steps`). `enroll-agent`, `unenroll-agent`, `enroll-project`,
`unenroll-project` and `limits` validate changes and write only on `--apply` under `<config>.lock`, backing up the
old file and writing a digest-checked rollback record beside the event log (`onboard rollback <record>` spares edits
made since apply). Default `autonomy` (`""`), `resources` (`{}`) and `loop` (`{}`) are omitted on write for older-release
compatibility. Running `onboard` in a terminal (or `--wizard`) opens the stdlib prompt wizard (autonomy, loop preset,
project enrollment, RAM reserve, hand pushes), defaulting to No.

`dashboard.py` (`devloop.py dashboard [--port 8765] [--tasks <tasks.json>] [--no-open | --app | --once | --shortcut]`)
serves a single-file page bound strictly to `127.0.0.1` (other `Host` names refused, strict CSP, `nosniff`, no
`innerHTML`, notes and trails only for listed project paths, no secret values or claim tokens). It calls
`loop.status(..., scan=False)` so reads never write to `learning.jsonl`, and falls back to core-only inbox and `ps` views
when `orchestration-ext` is off. Its only writes are the three `POST` routes below; each needs `Origin` equal to the page's
own, the `X-Devloop-Token` the server put in that page (new at each start) and a JSON body, so another site's page
cannot send one. An answer takes the project's task lock, appends a `decisions.md` row (creating the file if needed),
then removes the matching `Owner: ` line from `handoff.md`. Agent sessions write those files without that lock, so a
session rewriting `handoff.md` from an older read at the same moment can bring the question back; answering it again
adds a second row.

| Route | Returns |
|---|---|
| `/` | the page with the snapshot already inside, so the first paint needs no second request |
| `/api/snapshot` | everything but the notes; `304` when nothing changed, `?refresh=1` also rereads the machine facts |
| `/api/notes?project=<path>` | `handoff.md` and the ends of `context.md` and `decisions.md` |
| `/api/trail?project=<path>&task=<id>` | the events in the last megabyte of the event log, the `decisions.md` and `context.md` lines and the git commits that name a task |
| `/manifest.webmanifest`, `/icon.svg` | what a browser needs to install the page as an app |
| `POST /api/answer` `{project, question, answer}` | the new decision id; `409` once the question is gone, `503` while the task lock is held |
| `POST /api/quiet` `{on}` | sets or clears the `quiet` flag |
| `POST /api/loop` `{preset, set: ["step=value"]}` | the change to `loop` as a diff, writing nothing; the same body plus that `diff` writes it with `onboard.apply_config` (backup, rollback record) and logs an `owner` event with `source: dashboard`; `409` when the config no longer gives that diff |

The snapshot also carries each project's waves, stuck tasks and loose ends (`upkeep`), the last 24 hours of jobs from
the event log and slot holders (a holder past its expected minutes, stretched by its class's measured ratio but never
shrunk, is overdue), the learning numbers with eight weekly counts, each git project's `code` (its `codegraph.counts`, scanned in the
background and again only when its commit or Python files change, and its last five untangle receipts' counts and five speed checks; `--once` leaves it out),
the T3 Code threads behind claims (read from
T3's own database, read-only; anything unexpected there gives none) and `alerts`, the ids the page turns into desktop
notifications while it is open. The page remembers the ids it has shown in `localStorage`, so it alerts only on new
ones, and shows none while `quiet` is set.

Task files are read on every request. Finding projects and reading machine facts is slower, so that part is kept for 30
seconds and then renewed in the background; past two minutes a request waits for a new copy. The page and icon live in
`dashboard_page.py` because staged releases copy only scripts.

`mcp_server.py` speaks MCP over stdio. Its tool `devloop_dashboard` returns a summary of a few lines for the model and
points to the resource `ui://devloop/dashboard`, the same page, for clients that support MCP Apps. Inside a frame the page
takes its data, theme and refreshes from the host, and leaves out the notes tabs, trails and alerts. It has no token, so
an answer typed there goes to the thread as a message instead of to the records.

## stackconfig.py and stalelock.py

`stackconfig` reads `~/.devstack.json` (or `$DEVSTACK_CONFIG`) over defaults under the home folder; values of the wrong type (except `loop`, which falls back to the full loop) and unknown keys
are an error, so a typo can't fall back to a default silently. `loop_steps` resolves the owner's `loop` (a preset
from `LOOP_PRESETS` plus step overrides) over the full loop; an invalid value gets the full loop, and `strict`
raises instead (onboarding's check). `agents for triage` returns no one while `triage` is off. `stalelock` holds OS file locks (`taskgraph.locked`, services) and,
for the slot directories, renames a stale lock to a unique name before deleting it, so only one waiter wins, and puts it back
if a live holder took it meanwhile.
