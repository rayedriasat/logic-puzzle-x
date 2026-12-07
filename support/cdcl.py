"""Clause learning (CDCL) and one CNF encoding for every game's factor graph.

Course link: Vol. 4 propositional logic, CNF, resolution (a learnt clause is a resolvent of the conflict).
Encoding: p(X_i = v) per value, exactly-one per variable, pairwise "not both" for NotEqual / AllDifferent,
and any other factor through its allowed tuples with one auxiliary symbol per tuple ("support encoding").
Solver: two watched literals, first-UIP learning, backjumping, activity-based decisions, Luby restarts.
"""
from __future__ import annotations

import time
from itertools import combinations, product

from .csp import AllDifferent, NotEqual
from .solver import SolveResult
from .trace import Tracer

MAX_TUPLES = 50_000  # a factor with more allowed tuples than this is refused, so the encoding stays exact


class Encoding:
    """CNF for a CSP. `decode[sym]` is (var, value) for primary symbols and None for auxiliary ones."""

    def __init__(self, csp, max_tuples: int = MAX_TUPLES):
        self.csp = csp
        self.sym = {}
        self.decode = [None]
        for var in range(csp.n):
            for value in sorted(csp.domains[var]):
                self.sym[var, value] = len(self.decode)
                self.decode.append((var, value))
        self.primary = len(self.decode) - 1
        self.clauses = []
        for var in range(csp.n):
            lits = [self.sym[var, v] for v in sorted(csp.domains[var])]
            self.clauses.append(lits)
            self.clauses += [[-a, -b] for a, b in combinations(lits, 2)]
        for f in csp.factors:
            self._factor(f, max_tuples)

    def _new(self) -> int:
        self.decode.append(None)
        return len(self.decode) - 1

    def _factor(self, f, max_tuples) -> None:
        doms = self.csp.domains
        if isinstance(f, (NotEqual, AllDifferent)):
            for a, b in combinations(f.scope, 2):
                self.clauses += [[-self.sym[a, v], -self.sym[b, v]] for v in doms[a] & doms[b]]
            if getattr(f, "permutation", False):
                for v in set().union(*(doms[u] for u in f.scope)):
                    self.clauses.append([self.sym[u, v] for u in f.scope if v in doms[u]])
            return
        tuples = f.tuples(doms) if hasattr(f, "tuples") else _tuples(f, doms, max_tuples)
        if len(tuples) > max_tuples:
            raise ValueError(f"factor {f.name} has too many allowed tuples for the CNF encoding")
        aux = []
        support = {}
        for t in tuples:
            s = self._new()
            aux.append(s)
            for var, value in zip(f.scope, t):
                self.clauses.append([-s, self.sym[var, value]])
                support.setdefault((var, value), []).append(s)
        self.clauses.append(aux)  # empty when nothing is allowed: the CNF is then unsatisfiable
        for var in f.scope:
            for value in doms[var]:
                self.clauses.append([-self.sym[var, value]] + support.get((var, value), []))


def _tuples(f, doms, cap) -> list:
    size = 1
    for var in f.scope:
        size *= len(doms[var])
    if size > cap * 20:
        raise ValueError(f"factor {f.name} is too large to enumerate for the CNF encoding")
    return [t for t in product(*(sorted(doms[v]) for v in f.scope)) if f.is_satisfied(dict(zip(f.scope, t)))]


def _luby(i: int) -> int:
    """1, 1, 2, 1, 1, 2, 4, 1, 1, 2, ... (restart schedule)."""
    k = 1
    while (1 << k) - 1 < i:
        k += 1
    if (1 << k) - 1 == i:
        return 1 << (k - 1)
    return _luby(i - (1 << (k - 1)) + 1)


class CDCL:
    """Clauses over symbols 1..n. Primary symbols (1..primary) are decided first and traced."""

    def __init__(self, n, clauses, primary=None, decode=None, tracer=None, quiet=(), deadline=None):
        self.n, self.primary = n, primary or n
        self.decode, self.tracer, self.quiet, self.deadline = decode, tracer or Tracer(0), set(quiet), deadline
        self.value = [0] * (n + 1)
        self.level = [0] * (n + 1)
        self.reason = [None] * (n + 1)
        self.activity = [0.0] * (n + 1)
        self.inc = 1.0
        self.trail, self.limits, self.qhead = [], [], 0
        self.clauses, self.watches = [], {}
        self.conflicts = 0
        self.ok = all(self.add(c) for c in clauses)

    def add(self, clause) -> bool:
        """Add a clause at level 0. False if the formula became unsatisfiable."""
        clause = list(dict.fromkeys(clause))
        if any(-lit in clause for lit in clause) or any(self._lit_value(lit) == 1 for lit in clause):
            return True
        clause = [lit for lit in clause if self._lit_value(lit) == 0]  # level-0 false literals are gone for good
        if not clause:
            return False
        if len(clause) == 1:
            v = self.value[abs(clause[0])] * (1 if clause[0] > 0 else -1)
            return v == 1 or (v == 0 and self._enqueue(clause[0], None))
        self._attach(clause)
        return True

    def _attach(self, clause) -> int:
        index = len(self.clauses)
        self.clauses.append(clause)
        self.watches.setdefault(clause[0], []).append(index)
        self.watches.setdefault(clause[1], []).append(index)
        return index

    def _lit_value(self, lit) -> int:
        v = self.value[abs(lit)]
        return v if lit > 0 else -v

    def _enqueue(self, lit, reason) -> bool:
        var = abs(lit)
        self.value[var] = 1 if lit > 0 else -1
        self.level[var] = len(self.limits)
        self.reason[var] = reason
        self.trail.append(lit)
        if self.decode and var <= self.primary and self.decode[var] is not None:
            cvar, value = self.decode[var]
            if lit > 0 and cvar not in self.quiet:
                self.tracer.assign(cvar, value)
            elif lit < 0:
                self.tracer.prune(cvar, value, "clause")
        return True

    def propagate(self):
        """Unit propagation with two watched literals. Returns a conflicting clause index or None."""
        while self.qhead < len(self.trail):
            false_lit = -self.trail[self.qhead]
            self.qhead += 1
            watching = self.watches.get(false_lit, [])
            keep = []
            for k, ci in enumerate(watching):
                self.tracer.checks += 1
                c = self.clauses[ci]
                if c[0] == false_lit:
                    c[0], c[1] = c[1], c[0]
                if self._lit_value(c[0]) == 1:
                    keep.append(ci)
                    continue
                for j in range(2, len(c)):
                    if self._lit_value(c[j]) != -1:
                        c[1], c[j] = c[j], c[1]
                        self.watches.setdefault(c[1], []).append(ci)
                        break
                else:
                    keep.append(ci)
                    if self._lit_value(c[0]) == -1:
                        keep.extend(watching[k + 1:])
                        self.watches[false_lit] = keep
                        return ci
                    self._enqueue(c[0], ci)
            self.watches[false_lit] = keep
        return None

    def _bump(self, var) -> None:
        self.activity[var] += self.inc
        if self.activity[var] > 1e100:
            self.activity = [a * 1e-100 for a in self.activity]
            self.inc *= 1e-100

    def analyze(self, conflict) -> tuple:
        """First-UIP learning: resolve the conflict clause with reasons until one literal of this level remains."""
        seen = set()
        learnt, counter, lit, index = [None], 0, None, len(self.trail) - 1
        here = len(self.limits)
        clause = self.clauses[conflict]
        while True:
            for q in clause:
                if q == lit:
                    continue
                var = abs(q)
                if var not in seen and self.level[var] > 0:
                    seen.add(var)
                    self._bump(var)
                    if self.level[var] == here:
                        counter += 1
                    else:
                        learnt.append(q)
            while abs(self.trail[index]) not in seen:
                index -= 1
            lit = self.trail[index]
            index -= 1
            seen.discard(abs(lit))
            counter -= 1
            if counter == 0:
                break
            clause = self.clauses[self.reason[abs(lit)]]
        learnt[0] = -lit
        if len(learnt) == 1:
            return learnt, 0
        top = max(range(1, len(learnt)), key=lambda i: self.level[abs(learnt[i])])
        learnt[1], learnt[top] = learnt[top], learnt[1]
        return learnt, self.level[abs(learnt[1])]

    def backtrack(self, level: int) -> None:
        if len(self.limits) <= level:
            return
        stop = self.limits[level]
        for lit in reversed(self.trail[stop:]):
            var = abs(lit)
            self.value[var] = 0
            self.reason[var] = None
            if lit > 0 and self.decode and var <= self.primary and self.decode[var] is not None \
                    and self.decode[var][0] not in self.quiet:
                self.tracer.backtrack(self.decode[var][0])
        del self.trail[stop:]
        del self.limits[level:]
        self.qhead = len(self.trail)

    def _decide(self):
        best, top = 0, -1.0
        for var in range(1, self.primary + 1):
            if not self.value[var] and self.activity[var] > top:
                best, top = var, self.activity[var]
        if not best:
            best = next((v for v in range(self.primary + 1, self.n + 1) if not self.value[v]), 0)
        return best

    def solve(self) -> bool:
        """True with self.value a model, False if unsatisfiable. Raises TimeoutError at the deadline."""
        if not self.ok:
            return False
        restarts, budget = 1, 100 * _luby(1)
        while True:
            conflict = self.propagate()
            if conflict is not None:
                self.conflicts += 1
                if not self.limits:
                    return False
                learnt, level = self.analyze(conflict)
                self.backtrack(level)
                if len(learnt) == 1:
                    self._enqueue(learnt[0], None)
                else:
                    self._enqueue(learnt[0], self._attach(learnt))
                self.inc /= 0.95
                budget -= 1
                if budget <= 0:
                    restarts += 1
                    budget = 100 * _luby(restarts)
                    self.backtrack(0)
                if self.deadline and self.conflicts % 64 == 0 and time.perf_counter() > self.deadline:
                    raise TimeoutError
                continue
            var = self._decide()
            if not var:
                return True
            if self.deadline and time.perf_counter() > self.deadline:
                raise TimeoutError
            self.limits.append(len(self.trail))
            self._enqueue(var, None)

    def block(self, symbols) -> bool:
        """Forbid the current values of `symbols` (for the next model); back to level 0 first."""
        clause = [-s if self.value[s] > 0 else s for s in symbols]
        self.backtrack(0)
        self.ok = self.add(clause)
        return self.ok


def solve_csp(csp, tracer=None, timeout=None, limit: int = 1) -> SolveResult:
    """--algo cdcl for any CSP whose factors the encoding accepts (ValueError otherwise)."""
    tracer = tracer or Tracer(max_events=0)
    enc = Encoding(csp)
    deadline = time.perf_counter() + timeout if timeout else None
    solver = CDCL(len(enc.decode) - 1, enc.clauses, enc.primary, enc.decode, tracer, csp.given, deadline)
    found = []
    free = [s for s in range(1, enc.primary + 1) if enc.decode[s][0] not in csp.given]
    try:
        while len(found) < limit and solver.solve():
            found.append({var: value for s, (var, value) in enumerate(enc.decode[1:enc.primary + 1], 1)
                          if solver.value[s] > 0})
            tracer.solved()
            if len(found) < limit and not solver.block([s for s in free if solver.value[s] > 0]):
                break
        status = "solved" if found else "unsat"
    except TimeoutError:
        status = "timeout"
    tracer.checks = max(tracer.checks, 0)
    stats = {**tracer.stats(), "conflicts": solver.conflicts}
    return SolveResult(status, found[0] if found else None, stats, tracer, found)
