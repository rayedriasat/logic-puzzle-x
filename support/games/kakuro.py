"""Kakuro <-> CSP: every run of white cells gets one SumAllDiff factor (sum = clue, digits all different).

Text format (one row per line, tokens split by spaces): "#" black, "." white, "D\\R" clue cell with
down-sum D and right-sum R ("-" when absent). Propagation keeps only digits that appear in a digit
combination still compatible with the run's domains (a light generalized arc consistency, plan.md 3.5).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

from ..csp import CSP, Factor
from .base import GRADES, Game, close_enough, deadline_after

DIGITS = range(1, 10)
COUNT = 12  # solutions counted per repair step
GAC_LIMIT = 3000  # enumerate a run's tuples (exact support) below this many domain combinations


@lru_cache(maxsize=None)
def combos(length: int, total: int) -> tuple:
    """Every set of `length` distinct digits 1-9 that sums to `total`."""
    return tuple(frozenset(c) for c in combinations(DIGITS, length) if sum(c) == total)


class SumAllDiff(Factor):
    """[sum of the run = total and its digits all different]."""

    def __init__(self, scope, total: int, name: str):
        super().__init__(scope, None, name)
        self.total = total

    def is_satisfied(self, assignment):
        values = [assignment[v] for v in self.scope]
        return len(set(values)) == len(values) and sum(values) == self.total

    def _compatible(self, domains):
        fixed = {next(iter(domains[v])) for v in self.scope if len(domains[v]) == 1}
        return [c for c in combos(len(self.scope), self.total)
                if fixed <= c and all(domains[v] & c for v in self.scope)]

    def revise(self, domains):
        """Exact support (GAC) when the run is small enough to enumerate, else the combination filter."""
        size = 1
        for v in self.scope:
            size *= len(domains[v])
        if size <= GAC_LIMIT:
            tuples = self.tuples(domains)
            allowed = [{t[i] for t in tuples} for i in range(len(self.scope))]
        else:
            union = set().union(*self._compatible(domains))
            allowed = [union] * len(self.scope)
        removed = []
        for v, keep in zip(self.scope, allowed):
            for value in list(domains[v]):
                if value not in keep:
                    domains[v].discard(value)
                    removed.append((v, value))
        return removed

    def tuples(self, domains, cap: int = 60_000) -> list:
        """Allowed tuples for the CNF encoding: distinct digits from a compatible combination."""
        out = []

        def place(i, used, combo, acc):
            if len(out) > cap:
                return
            if i == len(self.scope):
                out.append(tuple(acc))
                return
            for value in sorted(domains[self.scope[i]] & combo - used):
                place(i + 1, used | {value}, combo, acc + [value])

        for combo in self._compatible(domains):
            place(0, frozenset(), combo, [])
        return out


@dataclass(frozen=True)
class Kakuro:
    rows: int
    cols: int
    cells: tuple  # per cell: None black, 0 white, (down, right) clue with None for a missing sum

    @property
    def whites(self) -> list:
        return [i for i, c in enumerate(self.cells) if c == 0]

    def runs(self) -> list:
        """(total, cells, name) for every across and down run with a clue."""
        out = []
        for i, c in enumerate(self.cells):
            if not isinstance(c, tuple):
                continue
            r, col = divmod(i, self.cols)
            down, right = c
            for total, step, label in ((right, 1, "across"), (down, self.cols, "down")):
                if total is None:
                    continue
                run, j = [], i + step
                while j < len(self.cells) and self.cells[j] == 0 and (step == self.cols or j // self.cols == r):
                    run.append(j)
                    j += step
                out.append((total, run, f"{label} r{r + 1}c{col + 1} = {total}"))
        return out


def _token(tok: str):
    if tok == "#":
        return None
    if tok in (".", "0"):
        return 0
    if "\\" in tok:
        down, right = tok.split("\\")
        return (None if down in ("-", "") else int(down), None if right in ("-", "") else int(right))
    raise ValueError(f"bad Kakuro token: {tok}")


class KakuroGame(Game):
    id = "kakuro"
    name = "Kakuro"
    rules = "Fill white cells with 1-9 so every run adds up to its clue, with no digit repeated in a run."
    sizes = (5, 6, 7, 8)
    live_sizes = (5, 6)

    def parse(self, text):
        lines = [line.split() for line in text.strip().splitlines() if line.strip()]
        if not lines:
            raise ValueError("a Kakuro needs at least one row")
        cols = len(lines[0])
        if any(len(line) != cols for line in lines):
            raise ValueError("every Kakuro row needs the same number of tokens")
        try:
            cells = tuple(_token(t) for line in lines for t in line)
        except ValueError as error:
            raise ValueError(f"invalid Kakuro: {error}") from error
        model = Kakuro(len(lines), cols, cells)
        for total, run, name in model.runs():
            if not run:
                raise ValueError(f"clue {name} has no white cells after it")
            if not combos(len(run), total):
                raise ValueError(f"no digits can make {name} with {len(run)} cells")
        covered = {c for _, run, _ in model.runs() for c in run}
        if set(model.whites) - covered:
            raise ValueError("every white cell needs a clue for its run")
        return model

    def to_csp(self, model):
        index = {cell: v for v, cell in enumerate(model.whites)}
        factors = [SumAllDiff([index[c] for c in run], total, name) for total, run, name in model.runs()]
        names = [f"r{c // model.cols + 1}c{c % model.cols + 1}" for c in model.whites]
        return CSP([DIGITS] * len(index), factors, names)

    def text(self, model):
        def tok(c):
            if c is None:
                return "#"
            if c == 0:
                return "."
            return f"{'-' if c[0] is None else c[0]}\\{'-' if c[1] is None else c[1]}"
        return "\n".join(" ".join(tok(model.cells[r * model.cols + c]) for c in range(model.cols))
                         for r in range(model.rows))

    def clue_count(self, model):
        return sum(1 for _ in model.runs())

    def layout(self, model):
        clues = {}
        for i, c in enumerate(model.cells):
            if isinstance(c, tuple):
                clues[i] = {"down": c[0], "right": c[1]}
        return {"mode": "grid", "rows": model.rows, "cols": model.cols, "style": "kakuro",
                "vars": [list(divmod(c, model.cols)) for c in model.whites],
                "domains": [list(DIGITS)] * len(model.whites), "givens": {},
                "blocks": [list(divmod(i, model.cols)) for i, c in enumerate(model.cells) if c is not None and c != 0],
                "clues": [{"cell": list(divmod(i, model.cols)), **v} for i, v in clues.items()]}

    def generate(self, size, difficulty, rng, budget=30.0):
        """Random mask (runs of 2-9 cells) and fill, then local search on the fill until the clues are unique.

        Each step changes one digit where the fill and another solution disagree, and keeps the change
        if the number of solutions (counted up to COUNT) does not grow.
        """
        deadline = deadline_after(budget)
        best = None
        while time.perf_counter() < deadline:
            mask = _mask(size, rng)
            fill = _fill(size, mask, rng) if mask else None
            if fill is None:
                continue
            model = self._repair(size, fill, rng, min(deadline, deadline_after(budget / 3)))
            if model is None:
                continue
            found = self.grade(model)
            if close_enough(found, difficulty):
                return model
            if best is None or abs(GRADES.index(found) - GRADES.index(difficulty)) < best[0]:
                best = abs(GRADES.index(found) - GRADES.index(difficulty)), model
        if best is None:
            raise RuntimeError("no unique Kakuro found within the time budget")
        return best[1]

    def _repair(self, size, values: dict, rng, deadline):
        model = _clues(size, values)
        found = self.solve(model, "mac+", limit=COUNT, timeout=5).solutions
        index = model.whites
        while len(found) != 1 and time.perf_counter() < deadline:
            if not found:
                return None
            other = found[1] if found[0] == {v: values[c] for v, c in enumerate(index)} else found[0]
            cell = rng.choice([c for v, c in enumerate(index) if other[v] != values[c]])
            used = {values[c] for c in _run_mates(model, cell)}
            options = [d for d in DIGITS if d not in used and d != values[cell]]
            if not options:
                continue
            trial = {**values, cell: rng.choice(options)}
            candidate = _clues(size, trial)
            try:
                trial_found = self.solve(candidate, "mac+", limit=COUNT, timeout=5).solutions
            except ValueError:
                continue
            if trial_found and len(trial_found) <= len(found):
                values, model, found = trial, candidate, trial_found
        return model if len(found) == 1 else None


def _run_mates(model, cell) -> list:
    return [c for _, run, _ in model.runs() if cell in run for c in run if c != cell]


def _runs_ok(white: list, size: int) -> bool:
    return all(_runs_ok_cell(white, r, c, size) for r in range(size) for c in range(size) if white[r][c])


def _mask(size: int, rng) -> list | None:
    white = [[r > 0 and c > 0 and rng.random() < 0.72 for c in range(size)] for r in range(size)]
    for _ in range(size * size):  # blacken cells that sit in a run of length 1 until none is left
        bad = [(r, c) for r in range(1, size) for c in range(1, size) if white[r][c] and not _runs_ok_cell(white, r, c, size)]
        if not bad:
            break
        r, c = rng.choice(bad)
        white[r][c] = False
    count = sum(map(sum, white))
    return white if _runs_ok(white, size) and count >= (size - 1) ** 2 // 2 else None


def _runs_ok_cell(white, r, c, size) -> bool:
    def length(dr, dc):
        n = 1
        for sign in (1, -1):
            rr, cc = r + sign * dr, c + sign * dc
            while 0 <= rr < size and 0 <= cc < size and white[rr][cc]:
                n += 1
                rr, cc = rr + sign * dr, cc + sign * dc
        return n
    return 2 <= length(0, 1) <= 9 and 2 <= length(1, 0) <= 9


def _fill(size: int, white: list, rng) -> dict | None:
    """Distinct digits in every run: {cell: digit}.

    Digits near 1 and 9 are tried first: their sums have few digit combinations, so far more fills
    lead to a unique puzzle (a 1-2 run can only be 3 = 1 + 2).
    """
    cells = [0 if white[r][c] else None for r in range(size) for c in range(size)]
    whites = [i for i, c in enumerate(cells) if c == 0]
    across, down = {}, {}
    for i in whites:
        across[i] = across[i - 1] if i % size and cells[i - 1] == 0 else i
        down[i] = down[i - size] if i >= size and cells[i - size] == 0 else i
    value = {}

    def place(k):
        if k == len(whites):
            return True
        cell = whites[k]
        used = {value[c] for c in value if across[c] == across[cell] or down[c] == down[cell]}
        options = sorted((d for d in DIGITS if d not in used), key=lambda d: rng.random() * (1 + min(d - 1, 9 - d)))
        for d in options:
            value[cell] = d
            if place(k + 1):
                return True
            del value[cell]
        return False

    return value if place(0) else None


def _clues(size: int, value: dict) -> Kakuro:
    """The puzzle a fill implies: every run's clue is the sum of its digits."""
    cells = [0 if i in value else None for i in range(size * size)]
    clue = {}
    for cell in value:
        for step in (1, size):
            head = cell
            while head - step >= 0 and (step == size or head % size) and cells[head - step] == 0:
                head -= step
            if head != cell:
                continue
            run, j = [], cell
            while j < size * size and cells[j] == 0 and (step == size or j // size == cell // size):
                run.append(j)
                j += step
            d, r = clue.get(cell - step, (None, None))
            total = sum(value[c] for c in run)
            clue[cell - step] = (total, r) if step == size else (d, total)
    return Kakuro(size, size, tuple(clue.get(i, c) if c is None else c for i, c in enumerate(cells)))


GAME = KakuroGame()
