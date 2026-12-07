"""Minesweeper: the board, the Count factor, exact mine probabilities and the three agents."""
import itertools
import random

import pytest

from support.games.minesweeper import AGENTS, Board, Count, analyze, neighbors, play_game


def brute_probs(rows, cols, mines, revealed):
    hidden = [c for c in range(rows * cols) if c not in revealed]
    layouts = [set(combo) for combo in itertools.combinations(hidden, mines)
               if all(sum(n in combo for n in neighbors(c, rows, cols)) == k for c, k in revealed.items())]
    return {c: sum(c in s for s in layouts) / len(layouts) for c in hidden}


def test_exact_probabilities_match_brute_force():
    rng = random.Random(9)
    for _ in range(25):
        rows, cols, mines = 3, 4, rng.randint(1, 3)
        truth = set(rng.sample(range(12), mines))
        safe = [c for c in range(12) if c not in truth]
        revealed = {c: sum(n in truth for n in neighbors(c, rows, cols)) for c in rng.sample(safe, 4)}
        got = analyze(rows, cols, mines, revealed)
        assert got["exact"]
        for cell, p in brute_probs(rows, cols, mines, revealed).items():
            assert got["probs"][cell] == pytest.approx(p, abs=1e-3)


def test_count_factor_propagates_both_ways():
    domains = [{1}, {0, 1}, {0, 1}]
    Count([0, 1, 2], 1, "one").revise(domains)
    assert domains == [{1}, {0}, {0}]
    domains = [{0, 1}, {0, 1}]
    Count([0, 1], 2, "two").revise(domains)
    assert domains == [{1}, {1}]


def test_contradictory_numbers_are_rejected():
    with pytest.raises(ValueError):
        analyze(2, 3, 1, {0: 3})  # the number needs three mines, the board has one
    with pytest.raises(ValueError):
        analyze(3, 3, 1, {0: 1, 2: 1, 6: 1, 8: 1, 4: 0})


def test_first_click_is_safe_and_zeros_flood():
    board = Board(9, 9, 10, seed=3)
    assert board.open(40)
    assert 40 not in board.mines and not set(neighbors(40, 9, 9)) & board.mines
    assert board.revealed[40] == 0 and len(board.revealed) > 9  # a zero opens its neighbours
    with pytest.raises(ValueError):
        Board(3, 3, 5)


def test_agents_play_whole_games():
    for agent in AGENTS:
        game = play_game(9, 9, 10, agent, seed=1, record=True)
        assert game["won"] in (True, False) and game["moves"]
        assert game["moves"][0]["safe"] and game["moves"][0]["forced"]
        assert len(game["mines"]) == 10
    with pytest.raises(ValueError):
        play_game(9, 9, 10, "oracle")


def test_inference_beats_guessing():
    wins = {a: sum(play_game(9, 9, 10, a, seed=s)["won"] for s in range(12)) for a in AGENTS}
    assert wins["probabilistic"] >= wins["rule"] >= wins["random"]
    assert wins["probabilistic"] >= 8


def test_certain_cells_have_probability_zero_or_one():
    board = Board(9, 9, 10, seed=5)
    board.open(40)
    info = analyze(9, 9, 10, board.revealed)
    assert all(info["probs"][c] == 0 for c in info["safe"])
    assert all(info["probs"][c] == 1 for c in info["mines"])
    assert all(c not in board.mines for c in info["safe"]) and all(c in board.mines for c in info["mines"])
