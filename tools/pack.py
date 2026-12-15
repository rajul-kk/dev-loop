"""Write the plugin manifests (Claude Code marketplace, Codex plugin) from the skill tree and install.py's hooks.

    python pack.py           write .claude-plugin/marketplace.json, .codex-plugin/plugin.json, .agents/plugins/marketplace.json
    python pack.py --check   exit 1 if any of them differs from what the tree gives
"""
import json
import sys
from pathlib import Path

import install
import skillcheck

ROOT = Path(__file__).resolve().parent.parent
OWNER = "rajul-kk"
REPO = "https://github.com/rajul-kk/dev-loop"
MARKET = "A dev loop for agent-driven repos, with opt-in modules for commit queues, jobs and multi-agent orchestration."
CORE ="The dev loop: lints first, review round, untangle, learn, docs, receipts; gates, handoff and claims."


def hook(name, timeout, *args):
    return {"type": "command", "command": " ".join(['sh "${CLAUDE_PLUGIN_ROOT}/tools/hook.sh"', name, *args]),
            "timeout": timeout}


def core_hooks():
    hooks = {"SessionStart": [{"hooks": [hook("rules", 10)]}]}
    for event, matcher, name, timeout in install.HOOKS:
        hooks.setdefault(event, []).append({**({"matcher": matcher} if matcher else {}), "hooks": [hook(name, timeout)]})
    return hooks


def manifests(root=ROOT):
    """{path relative to root: manifest dict}."""
    plugins = [{"name": "devloop", "source": "./", "description": CORE, "skills": ["./core/"], "hooks": core_hooks()}]
    for name, p in skillcheck.available(root).items():
        if p.parent.name == "core":
            continue
        part = p.relative_to(root).as_posix()
        entry = {"name": name, "source": "./", "description": skillcheck.frontmatter(p / "SKILL.md")["description"],
                 "skills": [f"./{part}"], "hooks": {"SessionStart": [{"hooks": [hook("rules", 10, part)]}]}}
        plugins.append(entry)
    return {
        ".claude-plugin/marketplace.json": {"name": "dev-loop", "description": MARKET, "owner": {"name": OWNER},
                                            "plugins": plugins},
        ".codex-plugin/plugin.json": {"name": "devloop", "description": CORE, "author": {"name": OWNER},
                                      "repository": REPO, "license": "MIT", "skills": "./core/",
                                      "interface": {"displayName": "Dev loop", "shortDescription": CORE,
                                                    "category": "Developer Tools"}},
        ".agents/plugins/marketplace.json": {"name": "dev-loop", "interface": {"displayName": "Dev loop"},
                                             "plugins": [{"name": "devloop", "source": {"source": "local", "path": "./"},
                                                          "policy": {"installation": "AVAILABLE",
                                                                     "authentication": "ON_INSTALL"},
                                                          "category": "Developer Tools"}]},
    }


def main(argv=None):
    check = "--check" in (argv if argv is not None else sys.argv[1:])
    stale = []
    for rel, data in manifests().items():
        p, text = ROOT / rel, json.dumps(data, indent=2) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") == text:
            continue
        stale.append(rel)
        if not check:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    print(("stale: " if check else "wrote: ") + ", ".join(stale) if stale else "manifests up to date")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
