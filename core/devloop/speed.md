# devloop step 2b: speed

Keeps every part of a project that can be run as a command (a benchmark, an app's startup, a page build, a pipeline
stage) as fast as it can be, without paying for it in memory, output or code that is harder to merge.

**When it runs**

| The change | What to do |
|---|---|
| touches nothing a benchmark covers, and is not about speed | nothing; the report says "Speed: no benchmark covers this change" |
| touches code a benchmark in the project's `bench.json` runs | **check**: `python <tools>/bench.py <name>` once, before review |
| comes out `slower`, `more memory` or `more tangled` | a regression: fix it, or climb until it is gone |
| is a task about speed | **climb** (below) |
| touches a hot path with no benchmark | add one to `bench.json` first, in its own commit |

**Declaring a benchmark**: `bench.json` at the repo's root, tracked:
`{"<name>": {"cmd": ["python", "bench/load.py"], "setup": ["npm", "run", "build"], "outputs": ["out/result.json"]}}`.
`cmd` runs from the repo's root on real inputs of real size and does the same work every time; `setup` (optional) runs
once on each side, untimed; `outputs` names the files whose content must not change. Without `outputs`, what the
command prints must be the same every time, so a benchmark that prints its own timings writes its result to a file.

**Climbing**

1. Measure first: profile the command (`python -X importtime`, `cProfile`, the browser's or tool's own profiler) and
   write down where the time goes. Try the largest part first.
2. Make one change. Prefer doing less work (skip, cache, batch, a better algorithm) to doing the same work cleverly.
3. `python <tools>/bench.py <name> --against <last kept state>`. Keep the change only on `faster`. On anything else,
   take it back out, only your own edits to the files it touched.
4. After a win, save the state the next try is compared with: `git add` any new file, then `git stash create`
   prints a commit id without touching the working tree. Pass it to `--against`.
5. Stop after 5 tries, 30 minutes, or 2 tries in a row that did not win, unless the owner set another budget.
6. Finish with one run against the commit you started from. That number goes in the report, with what was tried and
   dropped.

Each kept win still goes through the rest of the loop (review, untangle, tests) and is its own commit where the files
allow. Never trade away a check, a guard, a test, an error message or accuracy for speed: a change of output is the
owner's decision, not a win. A win in time that costs memory, or the reverse, is also the owner's decision.

**Limits of the measurement.** Run nothing heavy beside it. A benchmark that needs more than a light job's memory runs
under a slot (`launch.py <dir> <job> <class> auto ... python <tools>/bench.py <name>`). Both sides must run their own
code: a package installed in editable mode, or an absolute path into the working tree, makes both sides run the new
code and always reads `no change`. A project whose fresh checkout can't run (untracked data, installed dependencies)
gets a prepared checkout passed as `--base <dir>`.
