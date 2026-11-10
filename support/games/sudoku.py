"""Sudoku in the game registry: an adapter over support/sudoku.py, so the arcade treats it like any game.

Solving goes through sudoku.solve_grid, which keeps the Sudoku-only algorithms (dpll, nmac, nn).
"""
from __future__ import annotations

from .. import sudoku as su
from ..generator import generate_sudoku
from .base import CSP_ALGORITHMS, DATA, Game


class Sudoku(Game):
    id = "sudoku"
    name = "Sudoku"
    rules = "Fill the grid so every row, column and box holds each digit exactly once."
    sizes = (4, 6, 9, 16)
    live_sizes = (4, 6, 9)
    algorithms = CSP_ALGORITHMS + ("dpll", "nmac", "nn")
    example = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."

    def parse(self, text):
        return su.parse(text)

    def to_csp(self, grid):
        return su.to_csp(grid, global_alldiff=True)

    def solve(self, grid, algorithm="mac", tracer=None, timeout=None, limit=1, rng=None):
        if algorithm not in self.algorithms:
            raise ValueError(f"Sudoku does not support algorithm {algorithm}")
        if algorithm in ("nmac", "nn") and grid.size != 9:
            raise ValueError("the network was trained on 9x9 Sudoku")
        return su.solve_grid(grid, algorithm, tracer, timeout, limit, rng)

    def say(self, csp, var, value):
        return f"{csp.names[var]} = {su.DIGITS[value - 1]}"

    def text(self, grid):
        return str(grid)

    def clue_count(self, grid):
        return sum(1 for v in grid.cells if v)

    def layout(self, grid):
        n, (br, bc) = grid.size, grid.box
        return {"mode": "grid", "rows": n, "cols": n, "vars": [[i // n, i % n] for i in range(n * n)],
                "domains": [[v] if v else list(range(1, n + 1)) for v in grid.cells],
                "givens": {i: v for i, v in enumerate(grid.cells) if v},
                "regions": [(i // n // br) * br + (i % n) // bc for i in range(n * n)],
                "labels": {str(v): su.DIGITS[v - 1] for v in range(1, n + 1)}}

    def generate(self, size, difficulty, rng, budget=30.0):
        puzzle, _, _ = generate_sudoku(size, difficulty, seed=rng.random(), budget=budget)
        return puzzle

    def grade(self, grid):
        from ..generator import grade
        return grade(grid)

    def puzzles(self):
        found = []
        for line in (DATA / "sudoku" / "famous.txt").read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                grid, name = line.split()
                found.append({"id": name, "puzzle": grid, "difficulty": "famous", "size": 9})
        for path in sorted((DATA / "sudoku" / "generated").glob("*.txt")):
            lines = path.read_text(encoding="utf-8").splitlines()
            found += [{"id": f"generated-{path.stem}-{i}", "puzzle": line.split()[0], "difficulty": line.split()[1],
                       "size": int(path.stem)} for i, line in enumerate(lines[:12]) if line.strip()]
        return found


GAME = Sudoku()
