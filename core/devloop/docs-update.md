# devloop step 6: docs update

A result, design or code change is not done while a document still says the old thing. Before the last review:

| Layer | What to update | Typical trigger |
|---|---|---|
| In-code | docstrings, usage lines, `--help`, comments that state behaviour or numbers | a signature, default, flag or output changed |
| Unit docs | the gate or module README, `draft.md`/`registration.md` status lines, file tables | a run finished, a file was added, moved or removed |
| Repo docs | repo README, `docs/`, protocol or format specs, CHANGELOG if the repo keeps one | a public interface, case format, metric or tag changed |
| Project ledgers (LOCAL names them) | findings, gates, failures, todo lists, `tasks.json`, `goals.md` headings | a verdict, finding, failure or task state changed |
| Plans and reports | plan, protocol, report or thesis plans that cite the changed thing | a claim, number, scope or novelty statement moved |

How:
1. **Find what is stale, don't recall it:** grep the repo and LOCAL's project files for the gate id, the changed
   names (functions, flags, files, tags) and every number the change replaced. Each hit is fixed or noted as still
   true.
2. **One source per fact:** a number lives in its record and its README; other docs cite that README instead of
   copying the number. A copy found at step 1 is replaced by the citation where that is the smaller edit.
3. **Write as the reader needs it:** `explain` rules (summary first, tables, plain words, every number cited).
   Dated amendments, not silent rewrites, for frozen or registered documents (protocol after its freeze,
   registrations always).
4. **Untracked vs tracked:** ledgers and plans are often untracked; back them up before a large edit
   (`<file>.bak-<date><tag>`). Tracked docs follow the repo's commit route and the attribution grep.
5. The edits go through step 7's claim check like any write-up.
