---
name: orchestration-ext
description: The opt-in extension to the orchestration layer - owner away mode with delegated powers, the owner inbox and notifications (quiet hours, dedupe), usage ledger and budgets, the ps view across projects, staged tool releases and the system control-flow analysis. Use only in a project listed under "orchestration" in ~/.devstack.json, when the owner is away, reading or wiring the inbox, checking budgets, viewing ps, or staging a tools release.
---

# Orchestration extension

The core `orchestration` skill covers pause, claims, agents, handoffs and services. This extension adds the parts a
single-agent project does not need. Its tools are in `tools/` beside this file and run through `devloop.py` like
the core ones; what each does in detail is in `tools/README.md` beside this file.

## On or off

| Level | Switch | Who |
|---|---|---|
| machine | `orchestration-ext` in `modules` (`install.py --modules ...,orchestration-ext --apply`) | owner setup change |
| project | its folder in the `orchestration` list in `~/.devstack.json` | owner setup change |

Off for a project: `away` is refused, `flags.py can` grants nothing, the status block shows no AWAY or usage line,
handoffs count no usage, and the inbox and `ps` leave the project out. `inbox`, `ps` and `usage` refuse while no
project is listed; `releases` needs only the machine install. Never add a project to the list or the module to the
config; ask the owner.

## Away

`devloop.py away [--here | --scope project:<absolute-folder>] [--for 3d] [reason]`, `back`: owner-only, like pause.
The status block shows AWAY and the granted powers. For an owner decision, `flags.py can <power>` (run in the
project): yes, I decide by my recommendation and tag the `decisions.md` row with the line it prints; no, the
question goes in `handoff.md` and I work another task. `away` has no agent scope. The powers are `away_powers` in
`~/.devstack.json` (none by default); what they are is the owner's call, never add one.

## Inbox

Put each open owner question on its own `Owner: ` line in the project handoff and remove it when answered.
`devloop.py inbox` reads those questions, ready owner tasks (`owner` other than `agent`), expired handoffs and budget alerts across the
opted-in projects. Only the scheduled tick sends a digest, and only if the owner configured `notify` (quiet hours,
retries and dedupe: `notified.json`; `tools/README.md` here, inbox.py). The `quiet` flag (the dashboard's alerts
switch) stops the digest too, without a backlog when cleared. The owner may also answer a question in the dashboard,
which records the decision and removes the line.

## Usage and budgets

Each handoff from an opted-in project counts one run in `usage.jsonl` (never rotated). `budgets` in
`~/.devstack.json` set a limit per agent or resource over a rolling window. A budget at WARN or OVER in the status
block (`devloop.py usage list`): prefer another agent or resource for new work, and tell the owner at OVER; budgets
warn only, so nothing stops by itself.

## ps

`devloop.py ps [--json]`: one row per session, claim, agent, handoff, job and service, opted-in projects only. It
changes nothing it shows.

## Staged releases

`devloop.py releases ROOT stage VERSION` from the checkout under a medium slot copies the core `tools/`, runs its
suite in isolation and records it as tested; `activate`, `rollback` and `status` switch the stable entry points.
Activation, rollback and wiring hooks or scheduled commands to a release are owner setup changes. The extension's
own tools are not part of a release.

## Control-flow analysis

`tools/architecture.md` beside this file: every input, queue, lock, state file and output, the hanging edges and
implicit state machines (G1-G6). Update it when a change adds a wait, lock or state file.
