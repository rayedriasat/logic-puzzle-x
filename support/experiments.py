"""Phase 2 experiments E6-E10 (plan.md section 16): CSVs and figures in data/results/.

E6 the algorithm ladder on every game · E7 neuro-symbolic Sudoku · E8 learned difficulty
E9 Minesweeper agents · E10 the generic generator. Heavy runs go to Kaggle (support/kaggle_job.py).
"""
from __future__ import annotations

import csv
import json
import random
import statistics
import time

import numpy as np

from . import figures
from .benchmark import ROOT, SEED, _aggregate, _sweep, _write, bucket, load_rated, spearman
from .figures import RESULTS
from .generator import GRADES
from .sudoku import parse, solve_grid

MODELS_DIR = ROOT / "data" / "models"
E6_ALGOS = ["bt", "fc", "mrv", "lcv", "mac", "mac+", "cdcl"]
E7_ALGOS = ["mac", "mac+", "nmac"]


# --- E6: one engine, every game ------------------------------------------------------------------

def _e6_run(job: tuple) -> dict:
    from .games import get
    game_id, size, index, text, algo, timeout = job
    game = get(game_id)
    result = game.solve(game.parse(text), algo, timeout=timeout)
    return {"game": game_id, "size": size, "id": index, "algo": algo, "status": result.status,
            **{k: result.stats[k] for k in ("nodes", "backtracks", "checks", "prunes", "ms")}}


def e6(limit, timeout, workers, algorithms=None) -> object:
    """Every algorithm on the sample and generated puzzles of every CSP game."""
    from .games import CSP_GAMES, get
    algorithms = algorithms or E6_ALGOS
    jobs = []
    for game_id in CSP_GAMES:
        game = get(game_id)
        for p in game.puzzles()[:limit]:
            jobs += [(game_id, p["size"], p["id"], p["puzzle"], a, timeout) for a in algorithms
                     if a in game.algorithms]
    rows = _sweep(_e6_run, jobs, workers)
    table = [{"game": g, "algo": a, **_aggregate(group)} for g in CSP_GAMES for a in algorithms
             if (group := [r for r in rows if r["game"] == g and r["algo"] == a])]
    figures.e6_games(table, algorithms)
    return _write("e6.csv", table)


# --- E7: neuro-symbolic Sudoku -------------------------------------------------------------------

def _e7_run(job: tuple) -> dict:
    from . import neural
    row, timeout = job
    grid = parse(row["puzzle"])
    truth = solve_grid(grid, "mac+").solution
    probs = neural.predict_grid(grid)
    empty = [i for i, v in enumerate(grid.cells) if not v]
    right = sum(int(probs[i].argmax()) + 1 == truth[i] for i in empty)
    filled, passes = neural.neural_solve(grid)
    out = {"id": row["id"], "bucket": row["bucket"], "rating": row["rating"],
           "cell_acc": round(right / max(1, len(empty)), 4), "oneshot_ok": right == len(empty),
           "iterative_ok": all(filled[i] == truth[i] for i in range(81)), "passes": passes}
    for algo in E7_ALGOS:
        result = solve_grid(grid, algo, timeout=timeout)
        out.update({f"{algo}_status": result.status, f"{algo}_nodes": result.stats["nodes"],
                    f"{algo}_backtracks": result.stats["backtracks"], f"{algo}_ms": result.stats["ms"]})
    return out


def e7(limit, timeout, workers) -> object:
    rows = _sweep(_e7_run, [(r, timeout) for r in load_rated(limit)], workers)
    _write("e7_runs.csv", rows)
    table = []
    for b in GRADES:
        group = [r for r in rows if r["bucket"] == b]
        if not group:
            continue
        entry = {"bucket": b, "puzzles": len(group),
                 "cell_acc": round(statistics.mean(r["cell_acc"] for r in group), 4),
                 "oneshot_solved": round(statistics.mean(bool(r["oneshot_ok"]) for r in group), 3),
                 "iterative_solved": round(statistics.mean(bool(r["iterative_ok"]) for r in group), 3)}
        for a in E7_ALGOS:
            entry[f"{a}_median_nodes"] = statistics.median(r[f"{a}_nodes"] for r in group)
            entry[f"{a}_mean_backtracks"] = round(statistics.mean(r[f"{a}_backtracks"] for r in group), 2)
            entry[f"{a}_median_ms"] = round(statistics.median(r[f"{a}_ms"] for r in group), 2)
            entry[f"{a}_solved"] = round(statistics.mean(r[f"{a}_status"] == "solved" for r in group), 3)
        table.append(entry)
    figures.e7_neural(table, E7_ALGOS)
    return _write("e7.csv", table)


# --- E8: learned difficulty ----------------------------------------------------------------------

def _e8_features(row: dict) -> dict:
    from .difficulty import features
    return {"id": row["id"], "rating": float(row["rating"]), **features(parse(row["puzzle"]))}


def sample_raw(raw, per_bucket: int, exclude=()) -> list:
    """Reservoir-sample `per_bucket` rows of each rating bucket from the 3M-puzzle CSV."""
    rng = random.Random(SEED + 8)
    exclude = set(exclude)
    kept = {b: [] for b in GRADES}
    seen = dict.fromkeys(GRADES, 0)
    with open(raw, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["puzzle"] in exclude:
                continue
            b = bucket(float(row["difficulty"]))
            seen[b] += 1
            item = {"id": row["id"], "puzzle": row["puzzle"], "rating": row["difficulty"]}
            if len(kept[b]) < per_bucket:
                kept[b].append(item)
            elif (j := rng.randrange(seen[b])) < per_bucket:
                kept[b][j] = item
    return [r for b in GRADES for r in kept[b]]


def e8(raw, per_bucket, workers) -> object:
    from .difficulty import MODELS, fit, predict
    exclude = [r["puzzle"] for r in load_rated()]
    rows = _sweep(_e8_features, sample_raw(raw, per_bucket, exclude), workers)
    _write("e8_features.csv", rows)
    rng = random.Random(SEED)
    rng.shuffle(rows)
    cut = int(0.8 * len(rows))
    train, test = rows[:cut], rows[cut:]
    trained, table = {}, []
    for name, feats in MODELS.items():
        if not all(f in rows[0] for f in feats):
            continue
        model = fit(train, feats)
        trained[name] = model
        pred = [predict(model, r) for r in test]
        truth = [r["rating"] for r in test]
        table.append({"model": name, "features": len(feats), "train": len(train), "test": len(test),
                      "spearman": round(spearman(truth, pred), 3),
                      "mae": round(float(np.mean(np.abs(np.array(truth) - pred))), 3)})
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (MODELS_DIR / "difficulty.json").write_text(json.dumps(trained, indent=1), encoding="utf-8")
    best = max(table, key=lambda t: t["spearman"])["model"]
    figures.e8_difficulty(table, [r["rating"] for r in test], [predict(trained[best], r) for r in test], best)
    return _write("e8.csv", table)


# --- E9: Minesweeper agents ----------------------------------------------------------------------

E9_BOARDS = {"beginner": (9, 9, 10), "intermediate": (16, 16, 40), "expert": (16, 30, 99)}


def _e9_run(job: tuple) -> dict:
    from .games.minesweeper import play_game
    board, agent, seed = job
    rows, cols, mines = E9_BOARDS[board]
    start = time.perf_counter()
    result = play_game(rows, cols, mines, agent, seed)
    return {"board": board, "agent": agent, "seed": seed, "won": result["won"], "moves": len(result["moves"]),
            "guesses": result["guesses"], "ms": round((time.perf_counter() - start) * 1000, 1)}


def e9(games, workers) -> object:
    from .games.minesweeper import AGENTS
    jobs = [(b, a, SEED + i) for b in E9_BOARDS for a in AGENTS for i in range(games)]
    rows = _sweep(_e9_run, jobs, workers)
    table = [{"board": b, "agent": a, "games": len(group),
              "win_rate": round(statistics.mean(bool(r["won"]) for r in group), 3),
              "mean_guesses": round(statistics.mean(r["guesses"] for r in group), 2),
              "median_ms": statistics.median(r["ms"] for r in group)}
             for b in E9_BOARDS for a in AGENTS if (group := [r for r in rows if r["board"] == b and r["agent"] == a])]
    figures.e9_minesweeper(table)
    return _write("e9.csv", table)


# --- E10: the generic generator ------------------------------------------------------------------

def _e10_run(job: tuple) -> dict:
    from .games import get
    game_id, size, difficulty, seed, budget = job
    game = get(game_id)
    start = time.perf_counter()
    try:
        model = game.generate(size, difficulty, random.Random(seed), budget)
        unique = len(game.solve(model, "mac+", limit=2, timeout=30).solutions) == 1
        clues = game.clue_count(model)
        ok = True
    except RuntimeError:
        ok, unique, clues = False, False, 0
    return {"game": game_id, "size": size, "difficulty": difficulty, "ok": ok, "unique": unique, "clues": clues,
            "seconds": round(time.perf_counter() - start, 2)}


def e10(per_game, workers, budget=60.0) -> object:
    """Generator success, uniqueness, clues and time for the new games (E5 already covers Sudoku)."""
    from .games import CSP_GAMES, get
    games = [g for g in CSP_GAMES if g != "sudoku"]
    jobs = []
    for game_id in games:
        game = get(game_id)
        for size in game.sizes:
            jobs += [(game_id, size, "medium", SEED + i, budget) for i in range(per_game)]
    rows = _sweep(_e10_run, jobs, workers)
    table = [{"game": g, "size": s, "runs": len(group), "success": round(statistics.mean(r["ok"] for r in group), 3),
              "unique": round(statistics.mean(r["unique"] for r in group), 3),
              "median_clues": statistics.median(r["clues"] for r in group),
              "median_seconds": statistics.median(r["seconds"] for r in group)}
             for g in games for s in get(g).sizes
             if (group := [r for r in rows if r["game"] == g and r["size"] == s])]
    return _write("e10.csv", table)


# --- sample puzzles for every game (data/<game>/puzzles.txt) -------------------------------------

def _sample_run(job: tuple) -> dict | None:
    from .games import get
    game_id, size, difficulty, seed, budget = job
    game = get(game_id)
    try:
        model = game.generate(size, difficulty, random.Random(seed), budget)
    except RuntimeError:
        return {"game": game_id, "text": None}
    return {"game": game_id, "size": size, "grade": game.grade(model), "seed": seed, "text": game.text(model)}


def samples(per, workers, budget=120.0) -> object:
    """`per` puzzles per game, size and difficulty; hand-written "famous" blocks are kept."""
    from .games import CSP_GAMES, get
    jobs = [(g, size, d, SEED + 1000 * k + i, budget) for k, g in enumerate(CSP_GAMES) if g != "sudoku"
            for size in get(g).sizes for d in GRADES for i in range(per)]
    rows = [r for r in _sweep(_sample_run, jobs, workers) if r["text"]]
    for game_id in {r["game"] for r in rows}:
        game = get(game_id)
        keep = [p for p in game.puzzles() if p["difficulty"] == "famous"]
        path = ROOT / "data" / game_id / "puzzles.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        blocks = [f"# {game.name} puzzles: blocks start with \"## <id> <difficulty> <size>\" (support/games/base.py).",
                  "# Generated by: python main.py bench --exp samples (each checked to have exactly one solution)."]
        blocks += [f"## {p['id']} famous {p['size']}\n{p['puzzle']}" for p in keep]
        found = sorted((r for r in rows if r["game"] == game_id), key=lambda r: (r["size"], GRADES.index(r["grade"]), r["seed"]))
        blocks += [f"## {game_id}-{r['size']}-{r['grade']}-{r['seed']} {r['grade']} {r['size']}\n{r['text']}"
                   for r in found]
        path.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    return ROOT / "data"


def run(experiment, limit=200, timeout=10.0, workers=None, raw=None, algorithms=None):
    RESULTS.mkdir(parents=True, exist_ok=True)
    raw = raw or ROOT / "data" / "raw" / "sudoku-3m.csv"
    return {"e6": lambda: e6(limit, timeout, workers, algorithms), "e7": lambda: e7(limit, timeout, workers),
            "e8": lambda: e8(raw, limit, workers), "e9": lambda: e9(limit, workers),
            "e10": lambda: e10(limit, workers), "samples": lambda: samples(limit, workers)}[experiment]()
