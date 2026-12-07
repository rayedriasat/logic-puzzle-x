"""The interface every game implements, plus what all games share: solving, grading, digging, samples.

A game is a parser, a factor list (to_csp) and a board description for the UI (layout). Everything
else (the algorithm ladder, CDCL, traces, hints, the generator loop) is shared (plan.md section 13).
"""
from __future__ import annotations

import random
import time
from pathlib import Path

from ..propagation import ac3, global_propagate
from ..solver import SolveResult, solve
from ..trace import Tracer

DATA = Path(__file__).resolve().parents[2] / "data"
GRADES = ["easy", "medium", "hard", "extreme"]
HARD_BACKTRACKS = 10
CSP_ALGORITHMS = ("bt", "fc", "mrv", "lcv", "mac", "mac+", "cdcl")


class Game:
    id = ""
    name = ""
    rules = ""                     # one-paragraph rules for the UI
    sizes: tuple = ()              # sizes the generator makes
    live_sizes: tuple = ()         # sizes the API generates on request (the rest come from data/)
    algorithms = CSP_ALGORITHMS
    example = ""                   # the text format, shown in the editor

    # --- what each game writes ---
    def parse(self, text: str):
        raise NotImplementedError

    def to_csp(self, model):
        raise NotImplementedError

    def layout(self, model) -> dict:
        raise NotImplementedError

    def text(self, model) -> str:
        raise NotImplementedError

    def clue_count(self, model) -> int:
        raise NotImplementedError

    def generate(self, size: int, difficulty: str, rng: random.Random, budget: float = 30.0):
        raise NotImplementedError

    # --- shared ---
    def solve(self, model, algorithm="mac", tracer=None, timeout=None, limit=1, rng=None) -> SolveResult:
        if algorithm not in self.algorithms:
            raise ValueError(f"{self.name} does not support algorithm {algorithm}")
        tracer = tracer or Tracer(max_events=0)  # started here so `ms` includes building the model
        csp = self.to_csp(model)
        if algorithm == "cdcl":
            from ..cdcl import solve_csp
            return solve_csp(csp, tracer, timeout, limit)
        return solve(csp, algorithm, tracer, timeout, limit, rng)

    def is_unique(self, model, timeout=20.0) -> bool:
        result = self.solve(model, "mac+", limit=2, timeout=timeout)
        return result.status == "solved" and len(result.solutions) == 1  # a timeout proves nothing

    def grade(self, model) -> str:
        return grade_csp(self.to_csp(model), lambda: self.solve(model, "mac+", timeout=20))

    def say(self, csp, var: int, value) -> str:
        """The assignment X_var = value in words, for hints and narration."""
        return f"{csp.names[var]} = {value}"

    def solution_values(self, model, solution: dict) -> list:
        """Display value of every variable, in variable order."""
        return [solution[v] for v in range(len(solution))]

    def puzzles(self) -> list:
        """Samples from data/<game>/puzzles.txt: blocks that start with "## <id> <difficulty> <size>"."""
        path = DATA / self.id / "puzzles.txt"
        if not path.exists():
            return []
        found, head, lines = [], None, []
        for line in path.read_text(encoding="utf-8").splitlines() + ["## end"]:
            if line.startswith("## "):
                if head:
                    found.append({"id": head[0], "difficulty": head[1], "size": int(head[2]),
                                  "puzzle": "\n".join(lines).strip()})
                head, lines = line[3:].split(), []
            elif head is not None:  # "#" lines stay: a Kakuro row starts with "#", Zebra skips its own comments
                lines.append(line)
        return found

    def describe(self) -> dict:
        samples = self.puzzles()
        example = self.example or (samples[0]["puzzle"] if samples else "")  # a real sample shows the format
        return {"id": self.id, "name": self.name, "rules": self.rules, "sizes": list(self.sizes),
                "live_sizes": list(self.live_sizes), "algorithms": list(self.algorithms), "example": example}


def grade_csp(csp, search) -> str:
    """easy: AC-3 alone solves it · medium: AC-3 + hidden singles · hard / extreme: search (mac+ backtracks)."""
    domains = csp.copy_domains()
    tracer = Tracer(max_events=0)
    if ac3(csp, domains, tracer) and all(len(d) == 1 for d in domains):
        return "easy"
    if global_propagate(csp, domains, tracer) and all(len(d) == 1 for d in domains):
        return "medium"
    result = search()
    return "hard" if result.status == "solved" and result.stats["backtracks"] <= HARD_BACKTRACKS else "extreme"


def close_enough(found: str, wanted: str) -> bool:
    """Same half of the scale: easy/medium need no search, hard/extreme do. Generators stop there."""
    return (GRADES.index(found) >= 2) == (GRADES.index(wanted) >= 2)


def at_most(found: str, wanted: str) -> bool:
    return GRADES.index(found) <= GRADES.index(wanted)


def minimize(items: list, keep_ok, rng: random.Random, deadline: float, stop=lambda kept: False) -> list:
    """Drop items in random order while keep_ok(remaining) holds: the generator's "dig" step."""
    kept = list(items)
    for item in rng.sample(items, len(items)):
        if time.perf_counter() > deadline or stop(kept):
            break
        trial = [x for x in kept if x is not item]
        if keep_ok(trial):
            kept = trial
    return kept


def latin_square(n: int, rng: random.Random) -> list:
    """A random n x n Latin square (rows of values 1..n): shuffle the cyclic square's rows, columns and symbols."""
    rows, cols, symbols = rng.sample(range(n), n), rng.sample(range(n), n), rng.sample(range(1, n + 1), n)
    return [[symbols[(rows[r] + cols[c]) % n] for c in range(n)] for r in range(n)]


def latin_factors(n: int):
    """Rows and columns all different (permutation units), variables r * n + c."""
    from ..csp import AllDifferent
    out = [AllDifferent([r * n + c for c in range(n)], f"row {r + 1}", permutation=True) for r in range(n)]
    out += [AllDifferent([r * n + c for r in range(n)], f"col {c + 1}", permutation=True) for c in range(n)]
    return out


def cell_name(var: int, cols: int) -> str:
    return f"r{var // cols + 1}c{var % cols + 1}"


def deadline_after(budget: float) -> float:
    return time.perf_counter() + budget
