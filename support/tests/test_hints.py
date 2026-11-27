"""Smart hints and generic narration for every game (support/hints.py)."""
import pytest

from support.games import CSP_GAMES, get
from support.hints import _reasons, hint, narrate
from support.trace import Tracer


def sample(game_id):
    game = get(game_id)
    return game, game.parse(game.puzzles()[0]["puzzle"])


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_first_hint_is_a_correct_forced_move(game_id):
    game, model = sample(game_id)
    out = hint(game, model, {})
    truth = game.solve(model, "mac+").solution
    assert out["kind"] in ("forced", "hidden", "choice")
    assert out["value"] == truth[out["var"]]
    assert out["text"]


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_mistakes_are_pointed_out(game_id):
    game, model = sample(game_id)
    csp = game.to_csp(model)
    truth = game.solve(model, "mac+").solution
    var = next(v for v in range(csp.n) if v not in csp.given)
    wrong = next(x for x in sorted(csp.domains[var]) if x != truth[var])
    out = hint(game, model, {var: wrong})
    assert out["kind"] == "mistake" and out["var"] == var and "wrong" in out["text"]


def test_a_finished_board_is_congratulated():
    game, model = sample("kenken")
    truth = game.solve(model, "mac+").solution
    assert hint(game, model, dict(truth))["kind"] == "done"


def test_following_hints_solves_the_puzzle():
    game, model = sample("futoshiki")
    entries = {}
    for _ in range(game.to_csp(model).n):
        out = hint(game, model, entries)
        if out["kind"] == "done":
            break
        entries[out["var"]] = out["value"]
    assert hint(game, model, entries)["kind"] == "done"


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_narration_covers_every_assignment_and_backtrack(game_id):
    game, model = sample(game_id)
    tracer = Tracer()
    game.solve(model, "fc", tracer)
    steps = narrate(game, game.to_csp(model), tracer.events)
    assert len(steps) == tracer.nodes + tracer.backtracks
    assert {s["kind"] for s in steps} <= {"forced", "hidden", "guess", "backtrack"}


def test_reasons_read_as_a_list():
    assert _reasons([]) == "the clues"
    assert _reasons([(1, "row 1")]) == "row 1"
    assert _reasons([(1, "row 1"), (2, "box 3"), (3, "row 1")]) == "row 1 and box 3"
    assert _reasons([(1, "a"), (2, "b"), (3, "c"), (4, "d")]) == "a, b, c and 1 more"
    assert _reasons([(1, "The Norwegian is in house 1.")]) == '"The Norwegian is in house 1"'
