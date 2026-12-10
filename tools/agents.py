"""Agent registry: who can take which role, and how to reach them (README.md).

CLI: python agents.py list | for <role>
"""
import sys

from stackconfig import CFG

FIELDS = {"roles": list, "channel": str}


def registry(cfg=CFG):
    """{name: entry} from the config, each entry checked; a bad one raises ValueError naming it."""
    if not isinstance(cfg["agents"], dict):
        raise ValueError('agents: must be {"<name>": {"roles": [...], "channel": "..."}}')
    out = {}
    for name, e in cfg["agents"].items():
        bad = [k for k, v in e.items() if k not in FIELDS or not isinstance(v, FIELDS[k])] if isinstance(e, dict) else [e]
        if bad or not e.get("roles") or not all(isinstance(r, str) and r and r == r.strip() for r in e["roles"]):
            raise ValueError(f"agents.{name}: needs roles (names without spaces at either end); known fields {sorted(FIELDS)}; bad: {bad}")
        out[name] = {"channel": "", **e}
    return out


def for_role(role, cfg=CFG):
    """Names of agents that can take `role`, those listing it earlier in their roles first, then config order."""
    reg = registry(cfg)
    return sorted((n for n, e in reg.items() if role in e["roles"]), key=lambda n: reg[n]["roles"].index(role))


def main(argv):
    try:
        run(argv)
    except ValueError as e:
        raise SystemExit(str(e))


def run(argv):
    """The CLI commands."""
    if argv[:1] == ["for"] and len(argv) == 2:
        print("\n".join(for_role(argv[1])) or f"no agent takes {argv[1]}")
    elif argv in ([], ["list"]):
        for n, e in registry().items():
            print(f"{n}: {', '.join(e['roles'])} | {e['channel'] or 'no channel'}")
        if not CFG["agents"]:
            print('no agents: add "agents" to ~/.devstack.json (tools/README.md, agents.py)')
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
