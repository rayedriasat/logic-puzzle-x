"""Every game in the registry: parsing, the factor graph, solving with the whole ladder, samples, generators."""
import random

import pytest

from support.csp import CSP
from support.games import CSP_GAMES, catalog, get
from support.games.base import at_most, close_enough, latin_square, minimize
from support.games.futoshiki import Less
from support.games.kakuro import SumAllDiff, combos
from support.games.kenken import Cage, holds
from support.games.nonogram import Line, placements, runs
from support.games.zebra import sentence

FAST = ["fc", "mrv", "lcv", "mac", "mac+", "cdcl"]


def first_sample(game):
    return game.parse(game.puzzles()[0]["puzzle"])


def test_registry_lists_every_game():
    assert [g["id"] for g in catalog()] == CSP_GAMES
    with pytest.raises(KeyError):
        get("chess")


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_samples_exist_and_are_unique(game_id):
    game = get(game_id)
    samples = game.puzzles()
    assert len(samples) >= 20
    for p in samples[:6]:
        assert game.is_unique(game.parse(p["puzzle"]))


@pytest.mark.parametrize("game_id", CSP_GAMES)
@pytest.mark.parametrize("algorithm", FAST)
def test_every_algorithm_finds_the_same_solution(game_id, algorithm):
    game = get(game_id)
    model = first_sample(game)
    truth = game.solve(model, "mac+").solution
    result = game.solve(model, algorithm, timeout=20)
    assert result.status == "solved"
    assert result.solution == truth
    assert game.to_csp(model).is_consistent(result.solution)


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_text_round_trips(game_id):
    game = get(game_id)
    model = first_sample(game)
    again = game.parse(game.text(model))
    assert game.solve(again, "mac+").solution == game.solve(model, "mac+").solution
    assert game.clue_count(again) == game.clue_count(model)


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_layout_matches_the_variables(game_id):
    game = get(game_id)
    model = first_sample(game)
    layout = game.layout(model)
    n = game.to_csp(model).n
    assert layout["mode"] in ("grid", "matrix")
    assert len(layout["domains"]) == n
    if layout["mode"] == "grid":
        assert len(layout["vars"]) == n
        assert all(0 <= r < layout["rows"] and 0 <= c < layout["cols"] for r, c in layout["vars"])
    else:
        assert len(layout["rowLabels"]) == n and len(layout["clueText"]) == game.clue_count(model)


@pytest.mark.parametrize("game_id", [g for g in CSP_GAMES if g != "sudoku"])
@pytest.mark.parametrize("difficulty", ["easy", "hard"])
def test_generator_makes_unique_puzzles(game_id, difficulty):
    game = get(game_id)
    model = game.generate(game.live_sizes[0], difficulty, random.Random(7), budget=120)  # slack for loaded CI machines
    assert game.is_unique(model)
    assert game.parse(game.text(model))


@pytest.mark.parametrize("game_id, text", [
    ("kakuro", "# 3\\-\n-\\5 #"),       # both clues point at a black cell: runs with no cells
    ("kakuro", "# #\n. . ."),             # rows of different lengths
    ("kenken", "x"),
    ("kenken", "3\nAAB\nCCB\nDDD\nA 3+\nB 1-\nC 3+"),  # cage D has no clue
    ("futoshiki", ".|.\n- -"),             # 2 x 2 is below the minimum size
    ("nonogram", "rows: 9\ncols: 1"),       # a 9-block in a 1-cell line
    ("zebra", "houses: 2\ncolor: red blue\nnext_to red green"),  # green is not a value
])
def test_bad_input_is_a_value_error(game_id, text):
    with pytest.raises(ValueError):
        get(game_id).parse(text)


def test_sum_alldiff_is_generalized_arc_consistent():
    assert combos(2, 3) == (frozenset({1, 2}),)
    f = SumAllDiff([0, 1, 2], 7, "run")
    domains = [set(range(1, 10)) for _ in range(3)]
    f.revise(domains)
    assert domains == [{1, 2, 4}] * 3  # 7 in three distinct digits is only 1 + 2 + 4
    domains = [{1}, {1, 2, 4}, {2, 4, 9}]
    f.revise(domains)
    assert domains == [{1}, {2, 4}, {2, 4}]
    assert f.is_satisfied({0: 1, 1: 2, 2: 4}) and not f.is_satisfied({0: 2, 1: 2, 2: 3})


def test_cage_operations():
    assert holds("+", 6, (1, 2, 3)) and holds("*", 6, (1, 2, 3))
    assert holds("-", 2, (1, 3)) and holds("-", 2, (3, 1)) and not holds("-", 2, (1, 2, 3))
    assert holds("/", 3, (6, 2)) and holds("/", 3, (2, 6)) and not holds("/", 3, (2, 5))
    assert holds("=", 4, (4,))
    cage = Cage([0, 1], "/", 2, "cage")
    domains = [set(range(1, 5)), set(range(1, 5))]
    cage.revise(domains)
    assert domains == [{1, 2, 4}, {1, 2, 4}]


def test_less_is_bounds_consistent():
    domains = [{1, 2, 3, 4}, {1, 2, 3}]
    Less(0, 1, "a < b").revise(domains)
    assert domains == [{1, 2}, {2, 3}]


def test_line_solver_finds_the_overlap():
    assert runs((1, 1, 0, 1)) == (2, 1)
    assert len(placements(5, (2, 1))) == 3
    line = Line(range(5), (4,), "row")
    domains = [{0, 1} for _ in range(5)]
    line.revise(domains)
    assert domains[1:4] == [{1}, {1}, {1}]  # a 4-block in 5 cells always covers the middle three


def test_zebra_sentences_read_naturally():
    game = get("zebra")
    model = first_sample(game)
    assert sentence(model, ("same", "Englishman", "red")) == "The Englishman lives in the red house."
    assert sentence(model, ("at", "milk", 3)) == "The milk drinker is in house 3."
    solution = game.solve(model, "mac+").solution
    house = dict(zip(model.values, (solution[i] for i in range(len(model.values)))))
    assert house["zebra"] == house["Japanese"] and house["water"] == house["Norwegian"]


def test_shared_helpers():
    square = latin_square(6, random.Random(1))
    assert all(sorted(row) == list(range(1, 7)) for row in square)
    assert all(sorted(col) == list(range(1, 7)) for col in zip(*square))
    assert close_enough("easy", "medium") and not close_enough("easy", "hard")
    assert at_most("medium", "hard") and not at_most("extreme", "hard")
    kept = minimize(list(range(10)), lambda items: sum(items) >= 20, random.Random(0), float("inf"))
    assert sum(kept) >= 20 and all(sum(x for x in kept if x is not k) < 20 for k in kept)


def test_sudoku_adapter_keeps_the_sudoku_only_algorithms():
    game = get("sudoku")
    assert {"dpll", "nmac", "nn"} <= set(game.algorithms)
    model = game.parse(game.example)
    assert game.solve(model, "dpll").status == "solved"
    with pytest.raises(ValueError):
        game.solve(game.parse("." * 16), "nn")
    assert game.say(game.to_csp(model), 0, 8) == "r1c1 = 8"


def test_games_without_a_csp_solver_are_refused():
    game = get("kenken")
    with pytest.raises(ValueError):
        game.solve(first_sample(game), "dpll")
    assert isinstance(game.to_csp(first_sample(game)), CSP)
