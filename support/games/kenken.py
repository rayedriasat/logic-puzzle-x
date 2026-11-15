"""KenKen (Calcudoku) <-> CSP: a Latin square plus one arithmetic Cage factor per cage.

Text format: the size N on the first line, then N rows of cage letters (one character per cell), then
one line per cage: "<letter> <target><op>" with op in + - * / (x also means *) or "=" for one cell.
Cage.revise enumerates the cage's tuples (cages have at most 4 cells), which is exact support (GAC).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from itertools import product
from math import prod

from ..csp import CSP, Factor
from .base import Game, close_enough, deadline_after, latin_factors, latin_square

OPS = {"+": "+", "-": "-", "*": "*", "x": "*", "×": "*", "/": "/", "÷": "/", "=": "="}
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
SYMBOL = {"*": "×", "/": "÷", "=": ""}
MAX_CAGE = 4


def holds(op: str, target: int, values) -> bool:
    if op == "+":
        return sum(values) == target
    if op == "*":
        return prod(values) == target
    if op == "-":
        return len(values) == 2 and abs(values[0] - values[1]) == target
    if op == "/":
        a, b = max(values), min(values)
        return len(values) == 2 and a == b * target
    return len(values) == 1 and values[0] == target


class Cage(Factor):
    def __init__(self, scope, op: str, target: int, name: str):
        super().__init__(scope, lambda *values: holds(op, target, values), name)
        self.op, self.target = op, target

    def tuples(self, domains) -> list:
        return [t for t in product(*(sorted(domains[v]) for v in self.scope)) if holds(self.op, self.target, t)]

    def revise(self, domains):
        tuples = self.tuples(domains)
        removed = []
        for i, v in enumerate(self.scope):
            keep = {t[i] for t in tuples}
            for value in list(domains[v]):
                if value not in keep:
                    domains[v].discard(value)
                    removed.append((v, value))
        return removed


@dataclass(frozen=True)
class KenKen:
    size: int
    cages: tuple  # (cells, op, target)


class KenKenGame(Game):
    id = "kenken"
    name = "KenKen"
    rules = ("Fill an N x N grid with 1..N, no repeats in a row or column. The digits of each cage "
             "combine with its operation (+ - × ÷) to give its target.")
    sizes = (4, 5, 6, 7)
    live_sizes = (4, 5, 6)

    def parse(self, text):
        lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
        try:
            n = int(lines[0])
        except (IndexError, ValueError) as error:
            raise ValueError("first line must be the grid size N") from error
        if not 3 <= n <= 9 or len(lines) < n + 1:
            raise ValueError("KenKen needs 3 <= N <= 9 and N rows of cage letters")
        grid = lines[1:n + 1]
        if any(len(row) != n for row in grid):
            raise ValueError(f"every cage row needs {n} letters")
        rules = {}
        for line in lines[n + 1:]:
            letter, _, clue = line.partition(" ")
            clue = clue.strip()
            op = OPS.get(clue[-1:], None)
            target = clue[:-1] if op else clue
            if not target.isdigit():
                raise ValueError(f"bad cage clue: {line}")
            rules[letter] = (op or "=", int(target))
        cells = {}
        for r, row in enumerate(grid):
            for c, letter in enumerate(row):
                cells.setdefault(letter, []).append(r * n + c)
        cages = []
        for letter, members in cells.items():
            if letter not in rules:
                raise ValueError(f"cage {letter} has no clue")
            op, target = rules[letter]
            if len(members) > MAX_CAGE:
                raise ValueError(f"cage {letter} has more than {MAX_CAGE} cells")
            if op in "-/" and len(members) != 2 or op == "=" and len(members) != 1:
                raise ValueError(f"cage {letter}: {op} needs {'2 cells' if op in '-/' else '1 cell'}")
            cages.append((tuple(members), op, target))
        return KenKen(n, tuple(cages))

    def to_csp(self, model):
        n = model.size
        factors = latin_factors(n)
        for cells, op, target in model.cages:
            factors.append(Cage(cells, op, target, f"cage {target}{SYMBOL.get(op, op)}"))
        names = [f"r{i // n + 1}c{i % n + 1}" for i in range(n * n)]
        return CSP([range(1, n + 1)] * (n * n), factors, names)

    def text(self, model):
        n = model.size
        letter = {}
        for k, (cells, _, _) in enumerate(model.cages):
            for cell in cells:
                letter[cell] = LETTERS[k]
        rows = ["".join(letter[r * n + c] for c in range(n)) for r in range(n)]
        clues = [f"{LETTERS[k]} {target}{'' if op == '=' else op}" for k, (_, op, target) in enumerate(model.cages)]
        return "\n".join([str(n), *rows, *clues])

    def clue_count(self, model):
        return len(model.cages)

    def layout(self, model):
        n = model.size
        region = [0] * (n * n)
        labels = []
        for k, (cells, op, target) in enumerate(model.cages):
            for cell in cells:
                region[cell] = k
            labels.append({"cell": list(divmod(min(cells), n)), "text": f"{target}{SYMBOL.get(op, op)}"})
        return {"mode": "grid", "rows": n, "cols": n, "vars": [[i // n, i % n] for i in range(n * n)],
                "domains": [list(range(1, n + 1))] * (n * n), "givens": {}, "regions": region,
                "regionLabels": labels}

    def generate(self, size, difficulty, rng, budget=30.0):
        """Latin square -> random cages (singletons only for easy puzzles) -> keep the first unique one."""
        deadline = deadline_after(budget)
        best = None
        while time.perf_counter() < deadline:
            square = latin_square(size, rng)
            model = KenKen(size, tuple(_cage(cells, square, size, rng) for cells in _partition(size, difficulty, rng)))
            if not self.is_unique(model, timeout=max(1.0, deadline - time.perf_counter())):
                continue
            found = self.grade(model)
            if close_enough(found, difficulty):
                return model
            best = best or model
        if best is None:
            raise RuntimeError("no unique KenKen found within the time budget")
        return best


def _partition(n: int, difficulty: str, rng) -> list:
    """Grow cages from random seed cells; easy puzzles get a few one-cell cages (free digits)."""
    free = set(range(n * n))
    singles = {"easy": n // 2 + 1, "medium": n // 3, "hard": 1, "extreme": 0}[difficulty]
    cages = []
    while free:
        start = rng.choice(sorted(free))
        target = 1 if singles > 0 else rng.choice([2, 2, 3, 3, 3, 4])
        singles -= target == 1
        cage = [start]
        free.discard(start)
        while len(cage) < target:
            border = [c for cell in cage for c in _neighbors(cell, n) if c in free]
            if not border:
                break
            pick = rng.choice(border)
            cage.append(pick)
            free.discard(pick)
        cages.append(sorted(cage))
    return cages


def _neighbors(cell: int, n: int) -> list:
    r, c = divmod(cell, n)
    return [rr * n + cc for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)) if 0 <= rr < n and 0 <= cc < n]


def _cage(cells, square, n, rng) -> tuple:
    values = [square[c // n][c % n] for c in cells]
    if len(cells) == 1:
        return tuple(cells), "=", values[0]
    if len(cells) == 2:
        a, b = max(values), min(values)
        options = ["-", "+", "*"] + (["/", "/"] if a % b == 0 else [])
        op = rng.choice(options)
        return tuple(cells), op, {"-": a - b, "+": a + b, "*": a * b, "/": a // b}[op]
    op = rng.choice(["+", "*"])
    return tuple(cells), op, sum(values) if op == "+" else prod(values)


GAME = KenKenGame()
