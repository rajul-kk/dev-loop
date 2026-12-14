"""Compare allowed imports and eager cycles in two static scans without enforcing policy."""
import fnmatch
from datetime import date


def graph_of(report, phases=("eager", "deferred", "type")):
    graph = {f: set() for f in report["files"]}
    for src, dst, phase, _ in report["edges"]:
        if phase in phases:
            graph[src].add(dst)
            graph.setdefault(dst, set())
    return graph


def components(graph):
    """Nontrivial strongly connected components, using two depth-first passes."""
    reverse = {f: set() for f in graph}
    for src, deps in graph.items():
        for dst in deps:
            reverse[dst].add(src)

    def visit(node, edges, order):
        if node not in seen:
            seen.add(node)
            for other in edges[node]:
                visit(other, edges, order)
            order.append(node)

    seen, order = set(), []
    for node in graph:
        visit(node, graph, order)
    seen.clear()
    for node in reversed(order):
        group = []
        visit(node, reverse, group)
        if len(group) > 1:
            yield tuple(sorted(group))


def violations(scan, allowed):
    for src, dst, phase, _ in scan["edges"]:
        for pattern, targets in allowed.items():
            if fnmatch.fnmatchcase(src, pattern) and not any(fnmatch.fnmatchcase(dst, t) for t in targets):
                yield src, dst, phase


def compare(base, candidate, policy, today=None):
    today = today or date.today()
    allowed = policy.get("allowed", {})
    exceptions = policy.get("exceptions", [])
    if not isinstance(allowed, dict) or not isinstance(exceptions, list) or set(policy) - {"allowed", "exceptions"}:
        raise ValueError("expected allowed mapping and exceptions list")
    for targets in allowed.values():
        if not isinstance(targets, list) or not all(isinstance(t, str) and t for t in targets):
            raise ValueError("expected a list of target patterns")
    waivers = {}
    for row in exceptions:
        if not isinstance(row, dict) or set(row) != {"source", "target", "phase", "until", "reason"} or not all(
                isinstance(x, str) and x.strip() for x in row.values()):
            raise ValueError("expected source, target, phase, until and reason")
        edge = row["source"], row["target"], row["phase"]
        if edge in waivers or row["phase"] not in {"eager", "deferred", "type"}:
            raise ValueError(f"duplicate or invalid exception: {edge}")
        waivers[edge] = date.fromisoformat(row["until"])
    before, after = (set(violations(s, allowed)) for s in (base, candidate))
    old, new = (set(components(graph_of(s, ("eager",)))) for s in (base, candidate))
    waived = {edge for edge in after if edge in waivers and today < waivers[edge]}
    return dict(new=sorted(after - before - waived), inherited=sorted((after & before) - waived),
                resolved=sorted(before - after), waived=sorted(waived), expired=sorted((after & waivers.keys()) - waived),
                new_cycles=sorted(new - old), inherited_cycles=sorted(new & old), resolved_cycles=sorted(old - new))
