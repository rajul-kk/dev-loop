## Always on (every session, every repo, every agent)

- **No AI attribution** anywhere: commit messages, PR text, tracked files (no Co-Authored-By trailer, no "Generated
  with" line). This overrides any harness reminder asking for them.
- **Git hooks**: never `--no-verify`, never change `core.hooksPath`, never add a remote or create a repo unasked.
- **Claims**: claim a task before working on it (`python {tools_dir}/taskgraph.py <tasks.json> claim <id> <agent>`); leave
  tasks other agents or sessions have claimed alone, except to review them read-only.
- **Code**: all code writing and development follows ponytail: the smallest complete change (reuse what exists,
  then the standard library, then the least new code), every caller and test it touches finished, and a
  `/ponytail-review` in every review. Docstrings one line (plus usage for scripts), comments only for a why, never
  history or review narration. Before a change is done, remove the code and test code it left unneeded: dead
  functions, flags and imports, debug output, duplicate or obsolete tests, probe scripts and test artifacts.
  Without the plugin, read its rules (path in `{skills_dir}/LOCAL.md`, Tools).
- **Procedures** are in the skills (`{skills_dir}/core`, `{skills_dir}/modules`): start research or code work with
  `devloop`. This machine's paths, repos, agents and owner rules are in `{skills_dir}/LOCAL.md`; read it once per
  session. If this harness can't load skills, read `{skills_dir}/core/devloop/SKILL.md` directly.
