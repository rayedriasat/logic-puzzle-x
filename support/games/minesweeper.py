"""Minesweeper agents: reasoning under uncertainty on a partly visible factor graph (plan.md section 14.4).

The hidden cells next to revealed numbers are binary variables; each number is a Count factor
(sum of its hidden neighbours = number). Propagation finds certain cells (rule agent). Exact inference
enumerates the frontier's models per independent component and weights each by C(interior, mines left),
which gives every hidden cell's exact mine probability (probabilistic agent). Course link: Vol. 3.
"""
from __future__ import annotations

import random
import time
from math import comb

from ..csp import CSP, Factor
from ..propagation import ac3
from ..solver import solve
from ..trace import Tracer

AGENTS = ["random", "rule", "probabilistic"]
MAX_MODELS = 20_000  # models enumerated per component before falling back to propagation only


class Count(Factor):
    """[sum of the scope = k] over 0/1 variables."""

    def __init__(self, scope, k: int, name: str):
        super().__init__(scope, lambda *values: sum(values) == k, name)
        self.k = k

    def revise(self, domains):
        ones = sum(1 for v in self.scope if domains[v] == {1})
        open_ = [v for v in self.scope if len(domains[v]) == 2]
        if ones > self.k or ones + len(open_) < self.k:  # impossible: empty a domain so propagation fails
            v = open_[0] if open_ else self.scope[0]
            removed = [(v, x) for x in domains[v]]
            domains[v].clear()
            return removed
        drop = 1 if ones == self.k else 0 if ones + len(open_) == self.k else None
        if drop is None:
            return []
        for v in open_:
            domains[v].discard(drop)
        return [(v, drop) for v in open_]


def neighbors(cell: int, rows: int, cols: int) -> list:
    r, c = divmod(cell, cols)
    return [rr * cols + cc for rr in range(r - 1, r + 2) for cc in range(c - 1, c + 2)
            if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) != (r, c)]


class Board:
    """Mines are placed after the first click, never on it or next to it (the usual first-move rule)."""

    def __init__(self, rows: int, cols: int, mines: int, seed=None):
        if not (2 <= rows <= 30 and 2 <= cols <= 30 and 1 <= mines <= rows * cols - 9):
            raise ValueError("board must be 2-30 cells a side with at least 9 mine-free cells")
        self.rows, self.cols, self.count = rows, cols, mines
        self.rng = random.Random(seed)
        self.mines: set = set()
        self.revealed: dict = {}  # cell -> number of neighbouring mines
        self.lost = False

    def place(self, first: int) -> None:
        safe = set(neighbors(first, self.rows, self.cols)) | {first}
        self.mines = set(self.rng.sample([c for c in range(self.rows * self.cols) if c not in safe], self.count))

    def open(self, cell: int) -> bool:
        """Reveal a cell (flood-filling zeros). False if it was a mine."""
        if not self.mines:
            self.place(cell)
        if cell in self.mines:
            self.lost = True
            return False
        stack = [cell]
        while stack:
            c = stack.pop()
            if c in self.revealed:
                continue
            around = neighbors(c, self.rows, self.cols)
            self.revealed[c] = sum(n in self.mines for n in around)
            if self.revealed[c] == 0:
                stack += [n for n in around if n not in self.revealed]
        return True

    @property
    def won(self) -> bool:
        return not self.lost and len(self.revealed) == self.rows * self.cols - self.count


def analyze(rows: int, cols: int, mines: int, revealed: dict, exact: bool = True, timeout: float = 5.0) -> dict:
    """Mine probability of every hidden cell given the revealed numbers: {"probs", "safe", "mines", "exact"}."""
    hidden = [c for c in range(rows * cols) if c not in revealed]
    numbered = [c for c in revealed if any(n not in revealed for n in neighbors(c, rows, cols))]
    frontier = sorted({n for c in numbered for n in neighbors(c, rows, cols) if n not in revealed})
    index = {cell: i for i, cell in enumerate(frontier)}
    factors = [Count([index[n] for n in neighbors(c, rows, cols) if n in index], revealed[c],
                     f"r{c // cols + 1}c{c % cols + 1} = {revealed[c]}") for c in numbered]
    csp = CSP([(0, 1)] * len(frontier), factors)
    domains = csp.copy_domains()
    if not ac3(csp, domains, Tracer(0)):
        raise ValueError("the revealed numbers contradict each other")
    safe = [frontier[i] for i, d in enumerate(domains) if d == {0}]
    sure = [frontier[i] for i, d in enumerate(domains) if d == {1}]
    probs = {cell: (0.0 if cell in safe else 1.0 if cell in sure else None) for cell in frontier}
    interior = [c for c in hidden if c not in index]
    done = exact and _exact(csp, frontier, interior, mines, probs, timeout)
    if not done:  # propagation only: undecided cells share the mines that are left evenly
        left = max(0, mines - len(sure))
        unknown = [c for c in hidden if probs.get(c) is None]
        for c in unknown:
            probs[c] = round(left / max(1, len(unknown)), 4)
    return {"probs": {c: round(p, 4) for c, p in probs.items()}, "safe": safe, "mines": sure, "exact": bool(done)}


def _components(csp) -> list:
    seen, out = set(), []
    for start in range(csp.n):
        if start in seen:
            continue
        stack, comp = [start], []
        seen.add(start)
        while stack:
            v = stack.pop()
            comp.append(v)
            for u in csp.neighbors[v]:
                if u not in seen:
                    seen.add(u)
                    stack.append(u)
        out.append(sorted(comp))
    return out


def _exact(csp, frontier, interior, mines, probs, timeout) -> bool:
    """Fill `probs` with exact marginals. False if a component has too many models or time runs out."""
    deadline = time.perf_counter() + timeout
    tables = []  # per component: {mines in component: (models, per-variable mine counts)}
    for comp in _components(csp):
        local = {v: i for i, v in enumerate(comp)}
        sub = CSP([csp.domains[v] for v in comp],
                  [type(f)([local[v] for v in f.scope], f.k, f.name) for f in csp.factors if f.scope[0] in local])
        result = solve(sub, "mac", Tracer(0), timeout=max(0.01, deadline - time.perf_counter()), limit=MAX_MODELS)
        if result.status != "solved" or len(result.solutions) >= MAX_MODELS:
            return False
        table = {}
        for model in result.solutions:
            k = sum(model.values())
            count, per = table.get(k, (0, [0] * len(comp)))
            table[k] = (count + 1, [p + model[i] for i, p in enumerate(per)])
        tables.append((comp, table))

    total_dist = _convolve([t for _, t in tables])
    weight = lambda used: comb(len(interior), mines - used) if 0 <= mines - used <= len(interior) else 0
    total = sum(n * weight(used) for used, n in total_dist.items())
    if total == 0:
        raise ValueError("no mine layout fits the revealed numbers and the mine count")
    for j, (comp, table) in enumerate(tables):
        others = _convolve([t for i, (_, t) in enumerate(tables) if i != j])
        for pos, var in enumerate(comp):
            mass = sum(per[pos] * n_other * weight(k + used)
                       for k, (_, per) in table.items() for used, n_other in others.items())
            probs[frontier[var]] = mass / total
    expected = sum(n * weight(used) * (mines - used) for used, n in total_dist.items()) / total
    for c in interior:
        probs[c] = expected / len(interior)
    return True


def _convolve(tables) -> dict:
    dist = {0: 1}
    for table in tables:
        new = {}
        for a, n in dist.items():
            for k, (count, _) in table.items():
                new[a + k] = new.get(a + k, 0) + n * count
        dist = new
    return dist


def choose(agent: str, board: Board, rng: random.Random) -> tuple:
    """(cell, probability or None, forced) for the agent's next move."""
    hidden = [c for c in range(board.rows * board.cols) if c not in board.revealed]
    if not board.revealed:
        return board.rows // 2 * board.cols + board.cols // 2, 0.0, True  # the first click is always safe
    if agent == "random":
        return rng.choice(hidden), None, False
    info = analyze(board.rows, board.cols, board.count, board.revealed, exact=agent == "probabilistic")
    if info["safe"]:
        return min(info["safe"]), 0.0, True
    candidates = [c for c in hidden if c not in info["mines"]]
    if agent == "rule":
        cell = rng.choice(candidates)
        return cell, info["probs"].get(cell), False
    low = min(info["probs"][c] for c in candidates)
    cell = rng.choice([c for c in candidates if info["probs"][c] == low])
    return cell, low, low == 0


def play_game(rows: int, cols: int, mines: int, agent: str = "probabilistic", seed=None, record=False) -> dict:
    """Play one game to the end. Moves carry the probability the agent believed the cell had."""
    if agent not in AGENTS:
        raise ValueError(f"unknown agent: {agent}")
    board = Board(rows, cols, mines, seed)
    rng = random.Random(None if seed is None else seed + 1)
    moves, guesses = [], 0
    while not board.lost and not board.won:
        cell, prob, forced = choose(agent, board, rng)
        snapshot = None
        if record and agent != "random" and board.revealed:
            snapshot = analyze(rows, cols, mines, board.revealed, exact=agent == "probabilistic")["probs"]
        safe = board.open(cell)
        guesses += not forced
        moves.append({"cell": cell, "prob": prob, "forced": forced, "safe": safe, "probs": snapshot})
    return {"won": board.won, "moves": moves, "guesses": guesses, "mines": sorted(board.mines),
            "rows": rows, "cols": cols, "count": mines}
