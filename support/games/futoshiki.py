"""Futoshiki <-> CSP: a Latin square, some given digits, and binary "less than" factors between neighbours.

Text format: 2N-1 lines. Odd lines hold N cells ("." or a digit) separated by "<", ">" or "|" (none);
even lines hold one sign under each cell: "^" (upper < lower), "v" (upper > lower) or "-" (none),
separated by spaces. Less.revise is bounds propagation: a < b keeps max(a) < max(b) and min(b) > min(a).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..csp import CSP, Factor
from .base import Game, at_most, close_enough, deadline_after, latin_factors, latin_square, minimize


class Less(Factor):
    """[X_a < X_b]."""

    def __init__(self, a: int, b: int, name: str):
        super().__init__((a, b), lambda x, y: x < y, name)

    def revise(self, domains):
        a, b = self.scope
        removed = []
        if domains[b]:
            top = max(domains[b])
            removed += [(a, v) for v in [v for v in domains[a] if v >= top]]
        if domains[a]:
            low = min(domains[a])
            removed += [(b, v) for v in [v for v in domains[b] if v <= low]]
        for var, value in removed:
            domains[var].discard(value)
        return removed


@dataclass(frozen=True)
class Futoshiki:
    size: int
    givens: tuple       # (cell, value)
    relations: tuple    # (smaller cell, larger cell)


class FutoshikiGame(Game):
    id = "futoshiki"
    name = "Futoshiki"
    rules = "Fill an N x N grid with 1..N, no repeats in a row or column, obeying every < and > sign."
    sizes = (4, 5, 6, 7)
    live_sizes = (4, 5, 6, 7)

    def parse(self, text):
        lines = [line.rstrip() for line in text.strip("\n").splitlines()]
        while lines and not lines[-1].strip():
            lines.pop()
        n = (len(lines) + 1) // 2
        if not 3 <= n <= 9 or len(lines) != 2 * n - 1:
            raise ValueError("a Futoshiki has 2N-1 lines for 3 <= N <= 9")
        givens, relations = [], []
        for r in range(n):
            row = lines[2 * r].replace(" ", "|").ljust(2 * n - 1, "|")
            for c in range(n):
                ch = row[2 * c]
                if ch.isdigit() and ch != "0":
                    if int(ch) > n:
                        raise ValueError(f"digit {ch} is too big for a {n}x{n} grid")
                    givens.append((r * n + c, int(ch)))
                elif ch not in ".0":
                    raise ValueError(f"bad cell character: {ch}")
                if c < n - 1:
                    sign = row[2 * c + 1]
                    if sign in "<>":
                        a, b = r * n + c, r * n + c + 1
                        relations.append((a, b) if sign == "<" else (b, a))
            if r < n - 1:
                signs = lines[2 * r + 1].ljust(2 * n - 1)
                for c in range(n):
                    sign = signs[2 * c]
                    a, b = r * n + c, (r + 1) * n + c
                    if sign == "^":
                        relations.append((a, b))
                    elif sign in "vV":
                        relations.append((b, a))
        return Futoshiki(n, tuple(givens), tuple(relations))

    def to_csp(self, model):
        n = model.size
        name = lambda cell: f"r{cell // n + 1}c{cell % n + 1}"
        factors = latin_factors(n) + [Less(a, b, f"{name(a)} < {name(b)}") for a, b in model.relations]
        csp = CSP([range(1, n + 1)] * (n * n), factors, [name(i) for i in range(n * n)])
        for cell, value in model.givens:
            csp.condition(cell, value)
        return csp

    def text(self, model):
        n = model.size
        given = dict(model.givens)
        rel = set(model.relations)
        lines = []
        for r in range(n):
            row = ""
            for c in range(n):
                cell = r * n + c
                row += str(given.get(cell, "."))
                if c < n - 1:
                    row += "<" if (cell, cell + 1) in rel else ">" if (cell + 1, cell) in rel else "|"
            lines.append(row)
            if r < n - 1:
                lines.append(" ".join("^" if (r * n + c, (r + 1) * n + c) in rel else
                                      "v" if ((r + 1) * n + c, r * n + c) in rel else "-" for c in range(n)))
        return "\n".join(lines)

    def clue_count(self, model):
        return len(model.givens) + len(model.relations)

    def layout(self, model):
        n = model.size
        given = dict(model.givens)
        signs = [{"a": list(divmod(a, n)), "b": list(divmod(b, n))} for a, b in model.relations]
        return {"mode": "grid", "rows": n, "cols": n, "vars": [[i // n, i % n] for i in range(n * n)],
                "domains": [[given[i]] if i in given else list(range(1, n + 1)) for i in range(n * n)],
                "givens": given, "less": signs, "gap": True}

    def generate(self, size, difficulty, rng, budget=30.0):
        """Latin square -> add true clues until unique -> drop clues while it stays unique and in grade."""
        deadline = deadline_after(budget)
        best = None
        while time.perf_counter() < deadline:
            square = latin_square(size, rng)
            value = lambda cell: square[cell // size][cell % size]
            pool = [("g", cell) for cell in range(size * size)]
            for cell in range(size * size):
                for other in ([cell + 1] if cell % size < size - 1 else []) + ([cell + size] if cell + size < size * size else []):
                    pool.append(("r", (cell, other) if value(cell) < value(other) else (other, cell)))
            share = {"easy": 0.45, "medium": 0.35, "hard": 0.25, "extreme": 0.2}[difficulty]
            rng.shuffle(pool)
            build = lambda items: Futoshiki(size, tuple((c, value(c)) for k, c in items if k == "g"),
                                            tuple(c for k, c in items if k == "r"))
            items = pool[:max(1, int(share * len(pool)))]
            if not self.is_unique(build(items)):
                continue
            items = minimize(items, lambda kept: self.is_unique(build(kept)) and
                             at_most(self.grade(build(kept)), difficulty), rng, deadline)
            model = build(items)
            if close_enough(self.grade(model), difficulty):
                return model
            best = best or model
        if best is None:
            raise RuntimeError("no unique Futoshiki found within the time budget")
        return best


GAME = FutoshikiGame()
