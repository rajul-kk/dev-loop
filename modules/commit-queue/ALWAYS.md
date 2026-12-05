- **Commits and pushes**: in a repo with a commit queue, never `git commit` or `git push` by hand. Commits go
  through the queue; pushes are the schedulers'. Git hooks (`{tools_dir}/gitguard.py`) refuse an agent's hand
  commit or push in these repos.
