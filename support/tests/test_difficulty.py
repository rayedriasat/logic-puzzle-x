"""Learned difficulty predictor (support/difficulty.py)."""
import json
import random

import pytest

from support import difficulty
from support.difficulty import MODELS, bucket, features, fit, predict, rate
from support.sudoku import parse

EULER = "..3.2.6..9..3.5..1..18.64....81.29..7.......8..67.82....26.95..8..2.3..9..5.1.3.."
INKALA = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."


def test_features_measure_effort():
    easy, hard = features(parse(EULER), neural=False), features(parse(INKALA), neural=False)
    assert easy["clues"] == 32 and hard["clues"] == 21
    assert hard["log_mac_backtracks"] > easy["log_mac_backtracks"]
    assert easy["guess"] == 0 and hard["guess"] > 0
    assert set(MODELS["solver+rules"]) <= set(easy)


def test_ridge_recovers_a_linear_rule():
    rng = random.Random(1)
    rows = [{"a": (a := rng.random()), "b": (b := rng.random()), "rating": 3 * a - b + 2} for _ in range(200)]
    model = fit(rows, ["a", "b"], alpha=1e-6)
    assert abs(predict(model, {"a": 0.5, "b": 0.5}) - 3.0) < 1e-3
    assert json.loads(json.dumps(model)) == model  # the model is plain JSON


def test_predictions_stay_on_the_dataset_scale():
    model = fit([{"x": 0, "rating": 0}, {"x": 1, "rating": 8}], ["x"], alpha=1e-6)
    assert predict(model, {"x": 100}) == 8.5 and predict(model, {"x": -100}) == 0


@pytest.mark.parametrize("rating, expected", [(0, "easy"), (1.5, "medium"), (3.9, "hard"), (6, "extreme")])
def test_buckets(rating, expected):
    assert bucket(rating) == expected


def test_rate_uses_the_trained_models(tmp_path, monkeypatch):
    rows = [{**features(parse(p), neural=False), "rating": r} for p, r in ((EULER, 0.0), (INKALA, 8.0))] * 3
    path = tmp_path / "difficulty.json"
    path.write_text(json.dumps({"solver": fit(rows, MODELS["solver"])}), encoding="utf-8")
    monkeypatch.setattr(difficulty, "MODEL", path)
    difficulty.models.cache_clear()
    try:
        out = rate(parse(INKALA))
        assert out["model"] == "solver" and out["rating"] > rate(parse(EULER))["rating"]
    finally:
        difficulty.models.cache_clear()


def test_rate_without_a_model_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(difficulty, "MODEL", tmp_path / "missing.json")
    difficulty.models.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            rate(parse(EULER))
    finally:
        difficulty.models.cache_clear()
