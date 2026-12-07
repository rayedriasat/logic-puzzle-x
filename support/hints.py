"""Natural-language smart hints and step narration for every game (plan.md section 14.5).

hint(): point out mistakes against the unique solution, else propagate from the player's position and
return the first cell that became forced, with the constraints that ruled out its other values.
narrate(): the generic explain mode, one sentence per assignment or backtrack in a solver trace.
Course link: Vol. 4, inference rules and derivations (every sentence cites the factors that fired).
"""
from __future__ import annotations

from .propagation import global_propagate
from .trace import Tracer


def _reasons(pruned: list, limit: int = 3) -> str:
    """'cage 12+ and row 2': the factors that removed values, clue sentences in quotes."""
    names = []
    for _, reason in pruned:
        name = reason.replace("hidden ", "").rstrip(".")
        name = f'"{name}"' if len(name.split()) > 3 else name
        if name not in names:
            names.append(name)
    if len(names) > limit:
        names = names[:limit] + [f"{len(names) - limit} more"]
    if not names:
        return "the clues"
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


def hint(game, model, entries: dict) -> dict:
    """entries: {var: value} the player has filled in. Returns {"kind", "var", "value", "text", ...}."""
    csp = game.to_csp(model)
    result = game.solve(model, "mac+", timeout=10)
    if result.status != "solved":
        return {"kind": "none", "text": "This puzzle has no solution, so there is nothing to hint."}
    truth = result.solution
    wrong = sorted(var for var, value in entries.items() if var not in csp.given and truth[var] != value)
    if wrong:
        var = wrong[0]
        broken = [f.name for f in csp.factors_of[var] if all(u in entries or u in csp.given for u in f.scope)
                  and not f.is_satisfied({**csp.given, **entries})]
        why = f"it breaks {broken[0]}" if broken else "it leads to a contradiction later on"
        return {"kind": "mistake", "var": var, "vars": wrong, "value": entries[var],
                "text": f"{game.say(csp, var, entries[var])} is wrong: {why}."}
    domains = csp.copy_domains()
    for var, value in entries.items():
        domains[var] = {value}
    tracer = Tracer()
    global_propagate(csp, domains, tracer)
    open_vars = {v for v in range(csp.n) if v not in csp.given and v not in entries}
    if not open_vars:
        return {"kind": "done", "text": "Every cell is filled in correctly. Well done!"}
    sizes = {v: len(csp.domains[v]) if v not in entries else 1 for v in range(csp.n)}
    pruned = {}
    for event in tracer.events:
        if event[0] != "P":
            continue
        _, var, value, reason = event
        pruned.setdefault(var, []).append((value, reason))
        sizes[var] -= 1
        if var in open_vars and sizes[var] == 1:
            answer = truth[var]  # no mistakes and a unique solution, so propagation can only agree
            kind = "hidden" if reason.startswith("hidden ") else "forced"
            lead = (f"it is the only place left for this value in {reason[7:]}" if kind == "hidden"
                    else f"every other value is ruled out by {_reasons(pruned[var])}")
            return {"kind": kind, "var": var, "value": answer, "eliminated": [v for v, _ in pruned[var]],
                    "text": f"{game.say(csp, var, answer)}: {lead}."}
    var = min(open_vars, key=lambda v: (len(domains[v]), v))
    options = ", ".join(str(v) for v in sorted(domains[var]))
    return {"kind": "choice", "var": var, "value": truth[var], "options": sorted(domains[var]),
            "text": f"No cell is forced yet. {csp.names[var]} has the fewest options ({options}); "
                    f"the answer: {game.say(csp, var, truth[var])}."}


def narrate(game, csp, events: list) -> list:
    """One {"event", "kind", "var", "value", "text"} per assignment or backtrack (generic explain mode)."""
    domains = csp.copy_domains()
    frames, why, steps, assigned = [[]], {}, [], {}
    for i, event in enumerate(events):
        kind = event[0]
        if kind == "P":
            _, var, value, reason = event
            if value in domains[var]:
                domains[var].discard(value)
                frames[-1].append((var, value, reason))
                why.setdefault(var, []).append((value, reason))
        elif kind == "A":
            _, var, value = event
            reasons = why.get(var, [])
            if reasons and reasons[-1][1].startswith("hidden "):
                rule, text = "hidden", f"the only place left for it in {reasons[-1][1][7:]}"
            elif len(domains[var]) == 1:
                rule, text = "forced", f"every other value is ruled out by {_reasons(reasons)}"
            else:
                rule, text = "guess", "nothing forces this yet, so the solver tries it"
            steps.append({"event": i, "kind": rule, "var": var, "value": value,
                          "text": f"{game.say(csp, var, value)}: {text}"})
            assigned[var] = value
            frames.append([])
        elif kind == "B":
            var = event[1]
            value = assigned.pop(var, None)
            for u, v, reason in frames.pop() if len(frames) > 1 else []:
                domains[u].add(v)
                if why.get(u):
                    why[u] = [x for x in why[u] if x != (v, reason)]
            steps.append({"event": i, "kind": "backtrack", "var": var, "value": value,
                          "text": f"{game.say(csp, var, value)} led to a dead end: undo it and everything it caused"})
    return steps
