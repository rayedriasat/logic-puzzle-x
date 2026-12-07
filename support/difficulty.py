"""Learned difficulty predictor: which features explain human-rated Sudoku difficulty?

Course link: Vol. 1 linear models / least squares (ridge regression on standardized features).
Features: clue count, solver effort (mac, mac+), the deduction rules the explainer finds, and the GNN's
uncertainty. Trained in experiments.e8 on Kaggle; weights live in data/models/difficulty.json.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .explain import explain
from .sudoku import solve_grid
from .trace import Tracer

MODEL = Path(__file__).resolve().parents[1] / "data" / "models" / "difficulty.json"
SOLVER = ["log_mac_nodes", "log_mac_backtracks", "log_macp_nodes", "log_macp_backtracks"]
RULES = ["naked", "hidden", "guess"]
NEURAL = ["nn_entropy", "nn_confident"]
MODELS = {  # name -> features (E8 compares them)
    "clues": ["clues"],
    "solver": ["clues", *SOLVER],
    "solver+rules": ["clues", *SOLVER, *RULES],
    "neural": ["clues", *NEURAL],
    "all": ["clues", *SOLVER, *RULES, *NEURAL],
}
BUCKETS = [(0.0, "easy"), (2.0, "medium"), (4.0, "hard")]  # same cut points as benchmark.bucket


def features(grid, neural: bool = True) -> dict:
    out = {"clues": sum(1 for v in grid.cells if v)}
    mac = solve_grid(grid, "mac", timeout=10)
    tracer = Tracer(max_events=200_000)
    macp = solve_grid(grid, "mac+", tracer, timeout=10)
    out.update(log_mac_nodes=np.log1p(mac.stats["nodes"]), log_mac_backtracks=np.log1p(mac.stats["backtracks"]),
               log_macp_nodes=np.log1p(macp.stats["nodes"]), log_macp_backtracks=np.log1p(macp.stats["backtracks"]))
    kinds = [s["kind"] for s in explain(tracer.events, grid)]
    empty = max(1, 81 - out["clues"])
    out.update({k: kinds.count(k) / empty for k in RULES})
    if neural:
        from . import neural as nn
        if nn.available():
            out.update(nn.entropy_features(grid))
    return {k: float(v) for k, v in out.items()}


def fit(rows: list, names: list, alpha: float = 1.0) -> dict:
    """Ridge regression of `rating` on standardized features; returns a JSON-able model."""
    x = np.array([[r[n] for n in names] for r in rows], dtype=float)
    y = np.array([r["rating"] for r in rows], dtype=float)
    mean, std = x.mean(0), x.std(0) + 1e-9
    z = (x - mean) / std
    coef = np.linalg.solve(z.T @ z + alpha * np.eye(len(names)), z.T @ (y - y.mean()))
    return {"features": names, "mean": mean.tolist(), "std": std.tolist(), "coef": coef.tolist(),
            "intercept": float(y.mean())}


def predict(model: dict, feats: dict) -> float:
    x = np.array([feats[n] for n in model["features"]])
    z = (x - np.array(model["mean"])) / np.array(model["std"])
    return float(np.clip(z @ np.array(model["coef"]) + model["intercept"], 0, 8.5))


def bucket(rating: float) -> str:
    return next((name for cut, name in BUCKETS if rating <= cut), "extreme")


@lru_cache(maxsize=1)
def models() -> dict:
    return json.loads(MODEL.read_text(encoding="utf-8")) if MODEL.exists() else {}


def rate(grid) -> dict:
    """Predicted rating for a 9x9 grid with the best trained model that has all its features."""
    trained = models()
    if not trained or grid.size != 9:
        raise RuntimeError("no trained difficulty model for this grid (data/models/difficulty.json)")
    feats = features(grid)
    name = next(n for n in ("all", "solver+rules", "solver", "clues") if n in trained
                and all(f in feats for f in trained[n]["features"]))
    rating = predict(trained[name], feats)
    return {"rating": round(rating, 2), "bucket": bucket(rating), "model": name,
            "features": {k: round(v, 3) for k, v in feats.items()}}
