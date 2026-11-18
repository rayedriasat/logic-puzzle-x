"""Nonogram (paint by numbers) <-> CSP: binary cells, one Line factor per row and per column.

Text format: two lines, row clues then column clues; clues are separated by "/" and the numbers of a
clue by spaces ("0" for an empty line), e.g. "1 1 / 3 / 1" then "2 / 1 / 2". Optional "rows:"/"cols:".
Line.revise is a line solver: it keeps the block placements compatible with the domains and removes
every value no placement supports (exact support, the way humans solve one line at a time).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache

from ..csp import CSP, Factor
from .base import Game, close_enough, deadline_after

MAX_SIDE = 15


@lru_cache(maxsize=None)
def placements(length: int, clue: tuple) -> tuple:
    """Every 0/1 line of `length` whose runs of 1s are exactly `clue`."""
    if not clue:
        return ((0,) * length,)
    first, rest = clue[0], clue[1:]
    tail = sum(rest) + len(rest)  # cells the other blocks need
    out = []
    for start in range(length - tail - first + 1):
        head = (0,) * start + (1,) * first
        if rest:
            for line in placements(length - len(head) - 1, rest):
                out.append(head + (0,) + line)
        else:
            out.append(head + (0,) * (length - len(head)))
    return tuple(out)


def runs(line) -> tuple:
    out, n = [], 0
    for v in line:
        if v:
            n += 1
        elif n:
            out.append(n)
            n = 0
    return tuple(out + ([n] if n else []))


class Line(Factor):
    def __init__(self, scope, clue: tuple, name: str):
        super().__init__(scope, lambda *values: runs(values) == clue, name)
        self.clue = clue

    def tuples(self, domains) -> list:
        return [p for p in placements(len(self.scope), self.clue)
                if all(p[i] in domains[v] for i, v in enumerate(self.scope))]

    def revise(self, domains):
        fits = self.tuples(domains)
        removed = []
        for i, v in enumerate(self.scope):
            keep = {p[i] for p in fits}
            for value in list(domains[v]):
                if value not in keep:
                    domains[v].discard(value)
                    removed.append((v, value))
        return removed


@dataclass(frozen=True)
class Nonogram:
    rows: tuple  # clue per row
    cols: tuple  # clue per column


def _clues(text: str) -> tuple:
    out = []
    for part in text.split("/"):
        numbers = tuple(int(x) for x in part.split())
        out.append(tuple(x for x in numbers if x))
    return tuple(out)


class NonogramGame(Game):
    id = "nonogram"
    name = "Nonogram"
    rules = ("Shade cells so each row and column shows its clue: the lengths of its shaded blocks, in order, "
             "with at least one blank cell between blocks.")
    sizes = (5, 8, 10, 12)
    live_sizes = (5, 8, 10)
    example = "rows: 1 1 / 5 / 5 / 3 / 1\ncols: 2 / 4 / 4 / 4 / 2"

    def parse(self, text):
        lines = [line.split(":", 1)[-1] for line in text.strip().splitlines() if line.strip()]
        if len(lines) != 2:
            raise ValueError("a Nonogram needs two lines: row clues, then column clues")
        try:
            rows, cols = _clues(lines[0]), _clues(lines[1])
        except ValueError as error:
            raise ValueError("clues are numbers separated by spaces, lines separated by /") from error
        if not (1 <= len(rows) <= MAX_SIDE and 1 <= len(cols) <= MAX_SIDE):
            raise ValueError(f"a Nonogram has 1 to {MAX_SIDE} rows and columns")
        for clue, length in [(c, len(cols)) for c in rows] + [(c, len(rows)) for c in cols]:
            if sum(clue) + len(clue) - 1 > length:
                raise ValueError(f"clue {' '.join(map(str, clue))} does not fit in {length} cells")
        if sum(map(sum, rows)) != sum(map(sum, cols)):
            raise ValueError("row clues and column clues shade a different number of cells")
        return Nonogram(rows, cols)

    def to_csp(self, model):
        h, w = len(model.rows), len(model.cols)
        label = lambda clue: " ".join(map(str, clue)) or "0"
        factors = [Line([r * w + c for c in range(w)], clue, f"row {r + 1} ({label(clue)})")
                   for r, clue in enumerate(model.rows)]
        factors += [Line([r * w + c for r in range(h)], clue, f"col {c + 1} ({label(clue)})")
                    for c, clue in enumerate(model.cols)]
        return CSP([(0, 1)] * (h * w), factors, [f"r{i // w + 1}c{i % w + 1}" for i in range(h * w)])

    def say(self, csp, var, value):
        return f"{csp.names[var]} is {'shaded' if value else 'blank'}"

    def text(self, model):
        fmt = lambda clues: " / ".join(" ".join(map(str, c)) or "0" for c in clues)
        return f"rows: {fmt(model.rows)}\ncols: {fmt(model.cols)}"

    def clue_count(self, model):
        return sum(len(c) for c in model.rows + model.cols)

    def layout(self, model):
        h, w = len(model.rows), len(model.cols)
        return {"mode": "grid", "rows": h, "cols": w, "style": "nonogram",
                "vars": [[i // w, i % w] for i in range(h * w)], "domains": [[0, 1]] * (h * w), "givens": {},
                "rowClues": [list(c) for c in model.rows], "colClues": [list(c) for c in model.cols],
                "labels": {"0": "·", "1": "■"}}

    def generate(self, size, difficulty, rng, budget=30.0):
        """Random picture (smoothed so it has shapes, not noise) -> clues -> keep the first unique one."""
        deadline = deadline_after(budget)
        density = {"easy": 0.62, "medium": 0.56, "hard": 0.5, "extreme": 0.46}[difficulty]
        best = None
        while time.perf_counter() < deadline:
            picture = _picture(size, density, rng)
            model = Nonogram(tuple(runs(row) for row in picture), tuple(runs(col) for col in zip(*picture)))
            if not self.is_unique(model, timeout=max(1.0, deadline - time.perf_counter())):
                continue
            if close_enough(self.grade(model), difficulty):
                return model
            best = best or model
        if best is None:
            raise RuntimeError("no unique Nonogram found within the time budget")
        return best


def _picture(size: int, density: float, rng) -> list:
    grid = [[int(rng.random() < density) for _ in range(size)] for _ in range(size)]
    for _ in range(1):  # one cellular-automaton step: a cell follows the majority of its 3x3 block
        grid = [[int(sum(grid[rr][cc] for rr in range(max(0, r - 1), min(size, r + 2))
                         for cc in range(max(0, c - 1), min(size, c + 2))) * 2 >
                     len(range(max(0, r - 1), min(size, r + 2))) * len(range(max(0, c - 1), min(size, c + 2))))
                 if rng.random() < 0.7 else grid[r][c] for c in range(size)] for r in range(size)]
    return grid


GAME = NonogramGame()
