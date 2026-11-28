---
name: pr
description: Pull requests - when one may be opened (owner's yes), getting the branch pushed through the push scheduler, creating and linking it, reviewing it, answering review comments, watching CI, and never merging. Use for any request to open, review, update, watch or close a PR.
---

# Pull requests

A PR is outward-facing: **opening, commenting on, closing, or reviewing someone else's PR needs the owner's yes for
that PR.** Upstream PRs to other people's projects are off unless the owner asks. If LOCAL says pushing is paused,
no PR can be opened or updated: say so and stop.

## Opening one (owner asked)

1. Commits go through the repo's commit route (`commit-queue` if installed), never a hand commit on a queued repo.
2. With the push scheduler, the branch reaches the remote by adding it to the scheduler's branch list (base before
   dependants), never a hand push; without one, push the way LOCAL says.
3. Once the branch is on the remote, create the PR with the **pr-create** tool, then **pr-link** it with the full URL as
   the next call (LOCAL's Tools table names both for this harness; a create tool that links skips pr-link).
4. Title and body: conventional, say what the change does and how it was checked (tests, records, with paths). No
   AI attribution, no "Generated with" line. Never write a bare `@name` except a real login meant to be notified.

## Reviewing and answering

- Review a PR with `/code-review medium <PR#>` plus a second-model review (`review-round`); triage the same way.
  Posting comments is outward-facing: owner's yes.
- Reply to each review comment with the fix commit or the evidence for not changing it; fixes go through the loop.

## Watching

- When asked to watch, or when work waits on checks or reviews: start **pr-watch** after the branch update is committed, then end the turn; no sleep loops, `gh --watch` or
  polling. Read CI logs and rerun checks with **ci-logs** and **ci-rerun**.
- Before handing back: stop every watch this session started (**pr-unwatch**).
- **Never merge.** Merging is the owner's.
