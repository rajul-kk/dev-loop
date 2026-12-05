---
name: handoff
description: Write a self-contained handoff brief so another session, thread or agent can continue the work cold - state, decisions, open owner questions, running jobs, next action, and what must not be done. Use before compaction, when a session ends mid-goal, or when moving work to another thread.
---

# Handoff

A brief the next reader can act on without this conversation. Idea from TStack (t3dotgg/tstack)
(28 Nov 2026). It complements `context.md` (the log); the brief is the current state, rewritten each time.

## Where

`<project>/handoff.md`, untracked and gitignored like `context.md` (never commit it; check `git check-ignore`).
Overwrite it; the old one is history in `context.md`. Add one `context.md` line: "handoff written <time>".

## What it holds (short; tables where possible)

1. **Goal**: the top goal of `goals.md` and where it stands, in two sentences.
2. **Done this session**: files changed (abs paths), queued commits (numbers), receipts recorded.
3. **Decisions made**: one line each with who made it and its `decisions.md` id (`devloop`, Records); owner
   decisions quoted with their words and date. The full reason and evidence live in the log.
4. **Open for the owner**: each question with my recommendation.
5. **Running**: jobs, Kaggle kernels, slots held, watches: id, where, expected end, how to check
   (`loop.py status`, `eventlog.py state`).
6. **Next action**: the exact next step and command, and the loop steps still due for the current change (from
   `devloop`).
7. **Do not**: things that look tempting but are ruled out (re-running a gated FAIL, pushing, touching another
   project's job, a reverted approach) and why.
8. **Read first**: the 3-5 files the next reader needs, with line refs.

## Rules

- Every number cites its source file; nothing from memory of the chat.
- No secrets or tokens; no AI attribution (the file is untracked, but it may be pasted elsewhere).
- Sending it to another thread (`agent-threads`): paste the brief plus that thread's hard limits.
