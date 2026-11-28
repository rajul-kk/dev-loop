---
name: explain
description: Explain code, architecture, a design, a result or a concept in plain abstract terms, from the big picture down, with tables for anything comparable and no jargon left undefined. Use when asked to explain, walk through, summarise or "say in simple terms" anything, from one function to a whole system, and for the explanatory part of any report.
---

# Explain

The reader should understand **what it is for, how the parts fit, and why it is built this way** after one read,
without opening the code. Read the real code or output first; never explain from memory or names alone.

## 1. Pick the level

| Asked about | Start from | Go down to |
|---|---|---|
| a system or architecture | the job it does and who uses it | its 3-7 parts and how data moves between them |
| a module or file | its one responsibility and its callers | its main functions and the data they share |
| a function or small unit | what goes in, what comes out, why it exists | the steps, then the one tricky line |
| a result or number | what was measured and against what | how it was computed, and what it does not show |
| a concept | an everyday analogy | the precise version, with one real example from the code |

Explain one level at a time. Stop at the level that answers the question; offer the next one in one line.

## 2. Shape of an explanation

1. **One-sentence summary** in plain words: "X takes A and gives B so that C."
2. **The parts** as a table: part, what it does (plain words), what it talks to. Use `file:line` links for each.
3. **How it flows**: the path of one concrete example through the parts, numbered steps. For architecture, a small
   diagram (text arrows or a table of "from -> to: what passes").
4. **Why it is built this way**: the constraint or past problem behind each non-obvious choice. Mark guesses as
   guesses; cite the commit, doc or record when there is one.
5. **Watch out for**: the 1-3 things that surprise people or break (edge cases, hidden links, slow paths).

Skip a section that has nothing in it. Keep the whole thing as short as the question allows.

## 3. Plain words

- Abstract first, details second: say what a thing is for before what it is called.
- Define every term the reader may not know the first time it appears, in a few words, or replace it with a plain
  one. No acronym without its expansion once.
- One idea per sentence. Short sentences. Active voice ("the timer pushes", not "pushes are performed").
- Concrete numbers and names from the real code or output, never invented examples presented as real.
- An analogy is welcome for a concept, but say where it stops matching.

## 4. Tables (use them heavily)

Use a table for anything with 3+ comparable items: parts, options, steps with inputs and outputs, before/after,
results, trade-offs, risks, file/impact/fix. Prose is for the verdict, the one-sentence summary and the caveats.

| Content | Columns |
|---|---|
| parts of a system | part, job, inputs, outputs, file |
| options | option, what it does, cost, risk, when to pick it |
| steps | step, what happens, data in, data out |
| results | measure, value, baseline, source file |
| problems | problem, where (file:line), effect, fix |

Keep cells short (a phrase, not a paragraph); split a table that needs more than about 6 columns.

## 5. Check before sending

- Could someone who never saw the code repeat the one-sentence summary back?
- Is every number and claim traceable to a file, output or commit?
- Is there a term left undefined, or a paragraph that should be a table?
