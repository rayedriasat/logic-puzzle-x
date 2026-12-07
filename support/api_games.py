"""The Phase 2 JSON API, framework-free like support/api.py: games, neural, difficulty, Minesweeper, import.

support/server.py exposes these as FastAPI routes; support/api.handle() routes the same paths for the
in-browser (Pyodide) build. Bad input raises api.ApiError.
"""
from __future__ import annotations

import base64
import random

from .api import ApiError
from .games import CSP_GAMES, catalog, get
from .hints import hint, narrate
from .trace import Tracer

MAX_TEXT = 4096
SOLVE_TIMEOUT = 10.0
RACE_TIMEOUT = 4.0
GENERATE_BUDGET = 25.0
MAX_IMAGE = 4 * 1024 * 1024


def _check(ok: bool, detail: str, status: int = 422) -> None:
    if not ok:
        raise ApiError(detail, status)


def _game(game_id: str):
    _check(game_id in CSP_GAMES, f"unknown game: {game_id}", 404)
    return get(game_id)


def _model(game, text):
    _check(isinstance(text, str) and 0 < len(text) <= MAX_TEXT, f"puzzle must be text of at most {MAX_TEXT} characters")
    try:
        return game.parse(text)
    except ValueError as error:
        raise ApiError(str(error)) from error


def games() -> list:
    return catalog()


def puzzles(game_id: str, difficulty=None, size=None, limit: int = 50) -> list:
    found = [p for p in _game(game_id).puzzles()
             if (not difficulty or p["difficulty"] == difficulty) and (not size or p["size"] == int(size))]
    return found[:max(0, int(limit))]


def _run(game, model, algorithm, trace=True, timeout=SOLVE_TIMEOUT, explain=False) -> dict:
    _check(algorithm in game.algorithms, f"{game.name} does not support algorithm {algorithm}")
    tracer = Tracer(max_events=100_000 if trace else 0)
    try:
        result = game.solve(model, algorithm, tracer, timeout)
    except (ValueError, RuntimeError) as error:  # e.g. the CNF refuses a huge factor, or no trained network
        raise ApiError(str(error)) from error
    solution = result.solution
    body = {"game": game.id, "algorithm": algorithm, "status": result.status, "stats": result.stats,
            "values": [solution[v] for v in range(len(solution))] if solution else None,
            "events": tracer.events, "truncated": tracer.truncated}
    if explain and trace:
        body["explanation"] = narrate(game, game.to_csp(model), tracer.events)
    return body


def solve(game_id, puzzle, algorithm="mac", trace=True, explain=False, timeout=SOLVE_TIMEOUT) -> dict:
    game = _game(game_id)
    model = _model(game, puzzle)
    _check(isinstance(timeout, (int, float)) and 0 < timeout <= 30, "timeout must be in (0, 30] seconds")
    return {**_run(game, model, algorithm, trace, float(timeout), explain), "layout": game.layout(model)}


def race(game_id, puzzle, algorithms) -> dict:
    game = _game(game_id)
    model = _model(game, puzzle)
    _check(isinstance(algorithms, list) and 1 <= len(algorithms) <= 4, "algorithms must list 1 to 4 algorithm ids")
    return {"layout": game.layout(model), "results": [_run(game, model, a, True, RACE_TIMEOUT) for a in algorithms]}


def check(game_id, puzzle) -> dict:
    """Editor feedback: does it parse, how many solutions (0, 1 or 2+), and how hard is it."""
    game = _game(game_id)
    model = _model(game, puzzle)
    result = game.solve(model, "mac+", limit=2, timeout=SOLVE_TIMEOUT)
    count = len(result.solutions)
    body = {"valid": True, "layout": game.layout(model), "text": game.text(model), "clues": game.clue_count(model),
            "solutions": count, "unique": result.status == "solved" and count == 1, "status": result.status}
    if body["unique"]:
        body["grade"] = game.grade(model)
    return body


def generate(game_id, size=None, difficulty="medium", seed=None) -> dict:
    game = _game(game_id)
    size = size or game.live_sizes[0]
    _check(size in game.live_sizes, f"size must be one of {list(game.live_sizes)} for {game.name}")
    _check(difficulty in ("easy", "medium", "hard", "extreme"), f"unknown difficulty: {difficulty}")
    try:
        model = game.generate(size, difficulty, random.Random(seed), GENERATE_BUDGET)
    except RuntimeError as error:
        raise ApiError(str(error), 503) from error
    return {"game": game.id, "size": size, "puzzle": game.text(model), "layout": game.layout(model),
            "grade": game.grade(model), "requested": difficulty, "clues": game.clue_count(model), "unique": True}


def smart_hint(game_id, puzzle, entries) -> dict:
    game = _game(game_id)
    model = _model(game, puzzle)
    _check(isinstance(entries, dict), "entries must map variable ids to values")
    csp = game.to_csp(model)
    try:
        clean = {int(k): int(v) for k, v in entries.items()}
    except (TypeError, ValueError) as error:
        raise ApiError("entries must map variable ids to values") from error
    _check(all(0 <= k < csp.n and v in csp.domains[k] for k, v in clean.items() if k not in csp.given),
           "an entry is outside the board or its domain")
    return hint(game, model, {k: v for k, v in clean.items() if k not in csp.given})


# --- neural, difficulty, import ------------------------------------------------------------------

def neural(puzzle) -> dict:
    from . import neural as nn
    from .api import parse_puzzle

    grid = parse_puzzle(puzzle)
    _check(grid.size == 9, "the network was trained on 9x9 Sudoku")
    if not nn.available():
        return {"available": False}
    probs = nn.predict_grid(grid)
    filled, passes = nn.neural_solve(grid)
    truth = get("sudoku").solve(grid, "mac+", timeout=SOLVE_TIMEOUT).solution
    empty = [i for i, v in enumerate(grid.cells) if not v]
    top = [int(p.argmax()) + 1 for p in probs]
    return {"available": True, "probs": [[round(float(x), 3) for x in row] for row in probs], "top": top,
            "confidence": [round(float(p.max()), 3) for p in probs], "iterative": filled, "passes": passes,
            "truth": [truth[i] for i in range(81)] if truth else None,
            "oneshot_right": sum(top[i] == truth[i] for i in empty) if truth else None, "empty": len(empty),
            "iterative_solved": bool(truth) and all(filled[i] == truth[i] for i in range(81)),
            **nn.entropy_features(grid)}


def difficulty(puzzle) -> dict:
    from .api import parse_puzzle
    from .difficulty import rate

    grid = parse_puzzle(puzzle)
    try:
        return rate(grid)
    except RuntimeError as error:
        raise ApiError(str(error), 503) from error


def import_image(data_base64) -> dict:
    from .imagein import read_grid

    _check(isinstance(data_base64, str) and len(data_base64) <= MAX_IMAGE * 4 // 3 + 4, "image must be base64, at most 4 MB")
    try:
        data = base64.b64decode(data_base64.split(",")[-1], validate=False)
        return read_grid(data)
    except ValueError as error:
        raise ApiError(str(error)) from error


# --- Minesweeper ---------------------------------------------------------------------------------

def _board_args(rows, cols, mines, new_game=False):
    _check(all(isinstance(x, int) for x in (rows, cols, mines)), "rows, cols and mines must be integers")
    room = rows * cols - (9 if new_game else 1)  # a new game keeps the first click and its neighbours mine-free
    _check(2 <= rows <= 30 and 2 <= cols <= 30 and 1 <= mines <= room, "board must be 2-30 a side, and the mines must fit")


def minesweeper_play(rows=9, cols=9, mines=10, agent="probabilistic", seed=None) -> dict:
    from .games.minesweeper import AGENTS, play_game

    _board_args(rows, cols, mines, new_game=True)
    _check(agent in AGENTS, f"agent must be one of {AGENTS}")
    _check(rows * cols <= 256 or agent != "probabilistic", "the probabilistic agent replays boards up to 256 cells")
    return play_game(rows, cols, mines, agent, seed, record=True)


def minesweeper_analyze(rows, cols, mines, revealed) -> dict:
    from .games.minesweeper import analyze

    _board_args(rows, cols, mines)
    _check(isinstance(revealed, dict), "revealed must map cell ids to numbers")
    try:
        known = {int(k): int(v) for k, v in revealed.items()}
    except (TypeError, ValueError) as error:
        raise ApiError("revealed must map cell ids to numbers") from error
    _check(all(0 <= k < rows * cols and 0 <= v <= 8 for k, v in known.items()), "a revealed cell is off the board")
    try:
        return analyze(rows, cols, mines, known)
    except ValueError as error:
        raise ApiError(str(error)) from error


def route(method: str, path: str, query: dict, body: dict):
    """The Phase 2 routes for support/api.handle(); None when the path is not one of them."""
    parts = path.strip("/").split("/")  # api, games, <id>, <action>
    if method == "GET" and parts == ["api", "games"]:
        return games()
    if len(parts) == 4 and parts[1] == "games":
        game_id, action = parts[2], parts[3]
        if method == "GET" and action == "puzzles":
            return puzzles(game_id, query.get("difficulty"), query.get("size"), int(query.get("limit", 50)))
        if method == "POST":
            calls = {
                "solve": lambda: solve(game_id, body.get("puzzle"), body.get("algorithm", "mac"),
                                       bool(body.get("trace", True)), bool(body.get("explain", False)),
                                       body.get("timeout", SOLVE_TIMEOUT)),
                "race": lambda: race(game_id, body.get("puzzle"), body.get("algorithms")),
                "check": lambda: check(game_id, body.get("puzzle")),
                "generate": lambda: generate(game_id, body.get("size"), body.get("difficulty", "medium"), body.get("seed")),
                "hint": lambda: smart_hint(game_id, body.get("puzzle"), body.get("entries", {})),
            }
            if action in calls:
                return calls[action]()
    if method == "POST":
        simple = {
            "/api/neural": lambda: neural(body.get("puzzle")),
            "/api/difficulty": lambda: difficulty(body.get("puzzle")),
            "/api/import": lambda: import_image(body.get("image")),
            "/api/minesweeper/play": lambda: minesweeper_play(body.get("rows", 9), body.get("cols", 9),
                                                              body.get("mines", 10), body.get("agent", "probabilistic"),
                                                              body.get("seed")),
            "/api/minesweeper/analyze": lambda: minesweeper_analyze(body.get("rows"), body.get("cols"),
                                                                    body.get("mines"), body.get("revealed")),
        }
        if path in simple:
            return simple[path]()
    return None
