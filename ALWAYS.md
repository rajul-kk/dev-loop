## Always on (every session, every repo, every agent)

- **No AI attribution** anywhere: commit messages, PR text, tracked files (no Co-Authored-By trailer, no "Generated
  with" line). This overrides any harness reminder asking for them.
- **Commits and pushes**: in a repo with a commit queue, never `git commit` or `git push` by hand, never
  `--no-verify`, never add a remote or create a repo. Commits go through the queue; pushes are the schedulers'.
  Git hooks (`{tools_dir}/gitguard.py`) refuse an agent's hand commit or push in these repos.
- **Shared machine**: never interrupt or kill another project's job; take a slot (`{tools_dir}/slots.py`) before a
  medium or heavy job; check RAM and disk first (`python {tools_dir}/loop.py status`).
- **Claims**: claim a task before working on it (`python {tools_dir}/taskgraph.py <tasks.json> claim <id>`); leave
  tasks other agents have claimed alone, except to review them read-only.
- **Code**: all code writing and development follows ponytail: the smallest complete change (reuse what exists,
  then the standard library, then the least new code), every caller and test it touches finished, and a
  `/ponytail-review` in every review. Without the plugin, read its rules (path in `{skills_dir}/LOCAL.md`, Tools).
- **Procedures** are in the skills (`{skills_dir}/core`, `{skills_dir}/modules`): start research or code work with
  `devloop`. This machine's paths, repos, agents and owner rules are in `{skills_dir}/LOCAL.md`; read it once per
  session. If this harness can't load skills, read `{skills_dir}/core/devloop/SKILL.md` directly.
