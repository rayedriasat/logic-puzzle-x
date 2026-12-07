"""Clause learning and the generic CSP -> CNF encoding (support/cdcl.py)."""
import itertools
import random

import pytest

from support.cdcl import CDCL, Encoding, _luby, solve_csp
from support.csp import CSP, Factor, NotEqual
from support.games import get
from support.solver import solve
from support.sudoku import parse, solve_grid
from support.trace import Tracer

INKALA = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."


def brute(n, clauses):
    return any(all(any((lit > 0) == bits[abs(lit) - 1] for lit in c) for c in clauses)
               for bits in itertools.product([False, True], repeat=n))


def test_agrees_with_brute_force_on_random_3sat():
    rng = random.Random(440)
    for _ in range(250):
        n = rng.randint(2, 8)
        clauses = [[rng.choice((1, -1)) * rng.randint(1, n) for _ in range(3)] for _ in range(rng.randint(1, 36))]
        solver = CDCL(n, clauses)
        found = solver.solve()
        assert found == brute(n, clauses)
        if found:  # the model really satisfies every clause
            assert all(any(solver._lit_value(lit) == 1 for lit in c) for c in clauses)


def test_empty_clause_and_contradicting_units_are_unsat():
    assert CDCL(1, [[]]).solve() is False
    assert CDCL(1, [[1], [-1]]).solve() is False
    assert CDCL(2, [[1, 2]]).solve() is True


def test_luby_sequence():
    assert [_luby(i) for i in range(1, 16)] == [1, 1, 2, 1, 1, 2, 4, 1, 1, 2, 1, 1, 2, 4, 8]


def test_encoding_is_exact_on_a_small_csp():
    """Same number of models as the CSP solver: NotEqual, a generic factor and a domain with a gap."""
    csp = CSP([range(1, 4), range(1, 4), {1, 3}], [NotEqual(0, 1), Factor((1, 2), lambda a, b: a < b, "less")])
    cnf_models = solve_csp(csp, limit=100).solutions
    csp_models = solve(csp, "mac", limit=100).solutions
    assert sorted(map(sorted, (m.items() for m in cnf_models))) == sorted(map(sorted, (m.items() for m in csp_models)))
    enc = Encoding(csp)
    assert enc.primary == 8 and len(enc.decode) - 1 > enc.primary  # auxiliary tuple symbols exist


def test_too_large_factors_are_refused():
    big = Factor(tuple(range(9)), lambda *v: True, "huge")
    with pytest.raises(ValueError):
        Encoding(CSP([range(1, 10)] * 9, [big]))


def test_sudoku_uniqueness_up_to_16x16():
    assert len(solve_grid(parse(INKALA), "cdcl", limit=2).solutions) == 1
    assert len(solve_grid(parse("." * 16), "cdcl", limit=2).solutions) == 2
    sixteen = next(p for p in get("sudoku").puzzles() if p["size"] == 16)  # DPLL cannot finish this proof
    assert len(solve_grid(parse(sixteen["puzzle"]), "cdcl", limit=2, timeout=60).solutions) == 1


def test_trace_replays_to_the_solution():
    """Backjumps undo assignments in reverse order, so the UI's frame rule still lands on the answer."""
    grid = parse(INKALA)
    tracer = Tracer()
    result = solve_grid(grid, "cdcl", tracer)
    values = dict(enumerate(grid.cells))
    frames = [[]]
    for event in tracer.events:
        if event[0] == "A":
            values[event[1]] = event[2]
            frames.append([])
        elif event[0] == "B":
            frames.pop()
            values[event[1]] = 0
    assert values == result.solution


def test_cdcl_solves_every_game():
    for game_id in ("kakuro", "kenken", "futoshiki", "nonogram", "zebra"):
        game = get(game_id)
        model = game.parse(game.puzzles()[-1]["puzzle"])
        assert game.solve(model, "cdcl", timeout=30).solution == game.solve(model, "mac+").solution
