"""Neuro-symbolic Sudoku: a recurrent graph neural network on the factor graph guides MAC.

Course link: Vol. 3 factor graphs / Markov blanket (the network passes messages along the 20 peer edges);
Vol. 1 learning from data. Trained with PyTorch in support/train_gnn.py; inference here is plain numpy.
`nn` = network only (no guarantee), `nmac` = MAC whose value order and MRV tie-break come from the network.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[1] / "data" / "models" / "sudoku_gnn.npz"


@lru_cache(maxsize=None)
def unit_matrices(size: int = 9) -> np.ndarray:
    """(3, n, n): row, column and box mean-aggregation over the other cells of each unit."""
    from .sudoku import box_shape, units

    n = size * size
    mats = np.zeros((3, n, n), dtype=np.float32)
    for name, cells in units(size, box_shape(size)):
        kind = ("row", "col", "box").index(name.split()[0])
        for a in cells:
            for b in cells:
                if a != b:
                    mats[kind, a, b] = 1.0 / (size - 1)
    return mats


def _layer_norm(x, gain, bias, eps=1e-5):
    mean = x.mean(-1, keepdims=True)
    var = x.var(-1, keepdims=True)
    return (x - mean) / np.sqrt(var + eps) * gain + bias


def one_hot(cells, size: int = 9) -> np.ndarray:
    x = np.zeros((len(cells), size + 1), dtype=np.float32)
    x[np.arange(len(cells)), list(cells)] = 1.0
    return x


class SudokuGNN:
    """numpy mirror of train_gnn.GNN: embed -> `steps` shared message-passing updates -> digit head."""

    def __init__(self, weights: dict, steps: int | None = None):
        self.w = {k: np.asarray(v, dtype=np.float32) for k, v in weights.items()}
        self.steps = int(steps or self.w.pop("steps", np.array(24)))
        self.w.pop("steps", None)
        self.size = self.w["head_w"].shape[0]

    @classmethod
    def load(cls, path=MODEL) -> "SudokuGNN":
        with np.load(path) as data:
            return cls(dict(data))

    def predict(self, cells) -> np.ndarray:
        """Probabilities (n, size): row i is the distribution over digits 1..size for cell i."""
        w, mats = self.w, unit_matrices(self.size)
        x = one_hot(cells, self.size) @ w["embed_w"].T + w["embed_b"]
        h = x
        for _ in range(self.steps):
            messages = [m @ h for m in mats]
            z = np.concatenate([h, *messages, x], axis=1)
            z = np.maximum(z @ w["mlp1_w"].T + w["mlp1_b"], 0) @ w["mlp2_w"].T + w["mlp2_b"]
            h = _layer_norm(h + z, w["ln_g"], w["ln_b"])
        logits = h @ w["head_w"].T + w["head_b"]
        logits -= logits.max(1, keepdims=True)
        p = np.exp(logits)
        return p / p.sum(1, keepdims=True)


@lru_cache(maxsize=1)
def model() -> SudokuGNN | None:
    """The trained network, or None when data/models/sudoku_gnn.npz is missing."""
    return SudokuGNN.load() if MODEL.exists() else None


def available() -> bool:
    return model() is not None


def _require() -> SudokuGNN:
    net = model()
    if net is None:
        raise RuntimeError("no trained network: run support/train_gnn.py (see plan.md section 14.2)")
    return net


def predict_grid(grid) -> np.ndarray:
    """Network distribution for a 9x9 Grid; givens are one-hot at their digit."""
    if grid.size != 9:
        raise ValueError("the network was trained on 9x9 Sudoku")
    probs = _require().predict(grid.cells)
    for cell, v in enumerate(grid.cells):
        if v:
            probs[cell] = 0
            probs[cell, v - 1] = 1
    return probs


def one_pass(grid) -> tuple:
    """Network only, one forward pass: every empty cell gets its top digit. Returns (cells, fill order).

    The order is most confident first, so a replay shows the network's certainty falling.
    """
    probs = predict_grid(grid)
    empty = sorted((i for i, v in enumerate(grid.cells) if not v), key=lambda i: -probs[i].max())
    cells = list(grid.cells)
    for i in empty:
        cells[i] = int(probs[i].argmax()) + 1
    return cells, empty


def neural_solve(grid, max_passes: int = 81) -> tuple:
    """Network only, iterative: fill the most confident empty cell, re-run. Returns (cells, passes).

    Kept for experiment E7, which found it worse than one pass: nearly full grids never occur in the
    training data (dataset puzzles leave 50+ cells empty), so late passes run out of distribution.
    """
    cells = list(grid.cells)
    net = _require()
    passes = 0
    while 0 in cells and passes < max_passes:
        probs = net.predict(cells)
        passes += 1
        empty = [i for i, v in enumerate(cells) if not v]
        best = max(empty, key=lambda i: probs[i].max())
        cells[best] = int(probs[best].argmax()) + 1
    return cells, passes


def entropy_features(grid) -> dict:
    """Network uncertainty over the empty cells: mean entropy (nats) and share of cells above 0.9."""
    probs = predict_grid(grid)
    empty = [i for i, v in enumerate(grid.cells) if not v]
    if not empty:
        return {"nn_entropy": 0.0, "nn_confident": 1.0}
    p = probs[empty]
    ent = -(p * np.log(p + 1e-12)).sum(1)
    return {"nn_entropy": float(ent.mean()), "nn_confident": float((p.max(1) > 0.9).mean())}


def attach_prior(csp, grid) -> None:
    """Give the CSP the network's distribution; the solver's `nmac` heuristics read csp.prior."""
    csp.prior = predict_grid(grid).tolist()  # plain floats: the search reads them at every node
