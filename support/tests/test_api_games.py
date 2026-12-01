"""Phase 2 API: the framework-free routes (support/api_games.py through api.handle) and the FastAPI handlers."""
import base64
import json

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from support import api, neural, server
from support.games import CSP_GAMES, get
from support.imagein import render

EULER = "..3.2.6..9..3.5..1..18.64....81.29..7.......8..67.82....26.95..8..2.3..9..5.1.3.."


def call(method, url, body=None):
    out = json.loads(api.handle(method, url, json.dumps(body) if body is not None else None))
    return out["status"], out["body"]


def first(game_id):
    return get(game_id).puzzles()[0]["puzzle"]


def test_games_are_listed():
    status, body = call("GET", "/api/games")
    assert status == 200 and [g["id"] for g in body] == CSP_GAMES
    assert all(g["example"] and g["rules"] and "mac" in g["algorithms"] for g in body)


@pytest.mark.parametrize("game_id", CSP_GAMES)
def test_solve_race_check_hint_for_every_game(game_id):
    puzzle = first(game_id)
    status, body = call("POST", f"/api/games/{game_id}/solve", {"puzzle": puzzle, "algorithm": "mac", "explain": True})
    assert status == 200 and body["status"] == "solved" and body["events"][-1] == ["S"]
    assert len(body["values"]) == len(body["layout"]["domains"]) and body["explanation"]
    status, body = call("POST", f"/api/games/{game_id}/race", {"puzzle": puzzle, "algorithms": ["fc", "mac", "cdcl"]})
    assert status == 200 and [r["algorithm"] for r in body["results"]] == ["fc", "mac", "cdcl"]
    assert len({json.dumps(r["values"]) for r in body["results"]}) == 1
    status, body = call("POST", f"/api/games/{game_id}/check", {"puzzle": puzzle})
    assert status == 200 and body["unique"] and body["grade"] in ("easy", "medium", "hard", "extreme")
    status, body = call("POST", f"/api/games/{game_id}/hint", {"puzzle": puzzle, "entries": {}})
    assert status == 200 and body["text"]


def test_puzzles_filter_by_size_and_difficulty():
    status, body = call("GET", "/api/games/kenken/puzzles?size=5&difficulty=hard&limit=2")
    assert status == 200 and 1 <= len(body) <= 2 and all(p["size"] == 5 and p["difficulty"] == "hard" for p in body)


def test_generate_a_live_puzzle():
    status, body = call("POST", "/api/games/futoshiki/generate", {"size": 4, "difficulty": "easy", "seed": 3})
    assert status == 200 and body["unique"] and get("futoshiki").is_unique(get("futoshiki").parse(body["puzzle"]))


@pytest.mark.parametrize("method, url, body, status", [
    ("POST", "/api/games/chess/solve", {"puzzle": "x"}, 404),
    ("POST", "/api/games/kakuro/solve", {"puzzle": "not kakuro"}, 422),
    ("POST", "/api/games/kenken/solve", {"puzzle": "4", "algorithm": "dpll"}, 422),
    ("POST", "/api/games/kenken/race", {"puzzle": "4", "algorithms": []}, 422),
    ("POST", "/api/games/nonogram/generate", {"size": 99}, 422),
    ("POST", "/api/games/zebra/generate", {"difficulty": "impossible"}, 422),
    ("POST", "/api/games/kenken/hint", {"puzzle": "PLACEHOLDER", "entries": {"0": 99}}, 422),
    ("POST", "/api/games/kenken/hint", {"puzzle": "PLACEHOLDER", "entries": {"x": 1}}, 422),
    ("POST", "/api/minesweeper/analyze", {"rows": 3, "cols": 3, "mines": 1, "revealed": {"0": 3}}, 422),
    ("POST", "/api/minesweeper/play", {"rows": 99, "cols": 9, "mines": 10}, 422),
    ("POST", "/api/minesweeper/play", {"agent": "oracle"}, 422),
    ("POST", "/api/import", {"image": "bm90IGFuIGltYWdl"}, 422),
    ("GET", "/api/games/kenken/nothing", None, 404),
])
def test_bad_requests_are_rejected(method, url, body, status):
    if body and body.get("puzzle") == "PLACEHOLDER":
        body["puzzle"] = first("kenken")
    assert call(method, url, body)[0] == status


def test_kenken_hint_points_out_a_mistake():
    puzzle = first("kenken")
    truth = call("POST", "/api/games/kenken/solve", {"puzzle": puzzle, "trace": False})[1]["values"]
    wrong = 1 if truth[0] != 1 else 2
    status, body = call("POST", "/api/games/kenken/hint", {"puzzle": puzzle, "entries": {"0": wrong}})
    assert status == 200 and body["kind"] == "mistake" and body["var"] == 0


def test_minesweeper_routes():
    status, game = call("POST", "/api/minesweeper/play", {"rows": 9, "cols": 9, "mines": 10, "seed": 2})
    assert status == 200 and game["moves"] and "probs" in game["moves"][1]
    status, body = call("POST", "/api/minesweeper/analyze", {"rows": 3, "cols": 3, "mines": 1, "revealed": {"0": 1, "1": 1, "3": 1}})
    assert status == 200 and body["probs"]["4"] == 1.0 and body["mines"] == [4]


def test_snap_and_solve_route():
    image = base64.b64encode(render(EULER, 40)).decode()
    status, body = call("POST", "/api/import", {"image": f"data:image/png;base64,{image}"})
    assert status == 200 and body["puzzle"] == EULER


def test_neural_route(monkeypatch):
    status, body = call("POST", "/api/neural", {"puzzle": "." * 16})
    assert status == 422
    monkeypatch.setattr(neural, "model", lambda: None)
    assert call("POST", "/api/neural", {"puzzle": EULER}) == (200, {"available": False})
    assert call("POST", "/api/solve", {"puzzle": EULER, "algorithm": "nn"})[0] == 503


@pytest.mark.skipif(not neural.MODEL.exists(), reason="no trained network in data/models/")
def test_neural_route_with_the_trained_network():
    status, body = call("POST", "/api/neural", {"puzzle": EULER})
    assert status == 200 and body["available"] and len(body["probs"]) == 81 and len(body["probs"][0]) == 9
    assert 0 <= body["oneshot_right"] <= body["empty"] == 49


def test_fastapi_handlers_share_the_logic():
    assert [g["id"] for g in server.games()] == CSP_GAMES
    body = server.game_solve("zebra", server.GameSolveRequest(puzzle=first("zebra"), algorithm="mrv"))
    assert body["status"] == "solved" and body["layout"]["mode"] == "matrix"
    with pytest.raises(HTTPException) as error:
        server.game_solve("zebra", server.GameSolveRequest(puzzle="houses: 0"))
    assert error.value.status_code == 422
    with pytest.raises(ValidationError):
        server.MinesweeperPlayRequest(agent="oracle")
    assert server.minesweeper_analyze(server.MinesweeperAnalyzeRequest(rows=3, cols=3, mines=1, revealed={"4": 1}))["probs"]
    paths = {route.path for route in server.app.routes}
    assert {"/api/games", "/api/games/{game_id}/solve", "/api/neural", "/api/difficulty", "/api/import",
            "/api/minesweeper/play", "/api/minesweeper/analyze"} <= paths
