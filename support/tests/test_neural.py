"""The neuro-symbolic solver: numpy GNN inference, nmac and the network-only solver (support/neural.py)."""
import numpy as np
import pytest

from support import neural
from support.neural import SudokuGNN, unit_matrices
from support.solver import ALGORITHMS, solve
from support.sudoku import parse, solve_grid, to_csp

EULER = "..3.2.6..9..3.5..1..18.64....81.29..7.......8..67.82....26.95..8..2.3..9..5.1.3.."


def random_weights(hidden=8, steps=3, seed=0):
    rng = np.random.default_rng(seed)
    shapes = {"embed_w": (hidden, 10), "embed_b": (hidden,), "mlp1_w": (hidden, 5 * hidden), "mlp1_b": (hidden,),
              "mlp2_w": (hidden, hidden), "mlp2_b": (hidden,), "ln_g": (hidden,), "ln_b": (hidden,),
              "head_w": (9, hidden), "head_b": (9,)}
    weights = {k: rng.normal(0, 0.3, s).astype(np.float32) for k, s in shapes.items()}
    weights["steps"] = np.array(steps)
    return weights


def test_unit_matrices_average_the_markov_blanket():
    mats = unit_matrices(9)
    assert mats.shape == (3, 81, 81)
    assert np.allclose(mats.sum(axis=2), 1.0)  # each cell averages the 8 other cells of its row, column, box
    assert (mats.sum(axis=0) > 0).sum(axis=1).tolist() == [20] * 81  # 20 peers


def test_forward_pass_gives_distributions():
    net = SudokuGNN(random_weights())
    probs = net.predict(parse(EULER).cells)
    assert probs.shape == (81, 9)
    assert np.allclose(probs.sum(axis=1), 1.0)


def test_matches_pytorch_when_available(tmp_path):
    torch = pytest.importorskip("torch")
    from support.train_gnn import build_model, export
    torch.manual_seed(0)
    model = build_model(16, 4)
    export(model, tmp_path / "w.npz")
    cells = torch.tensor([parse(EULER).cells])
    expected = torch.softmax(model(cells)[-1], -1)[0].detach().numpy()
    assert np.abs(SudokuGNN.load(tmp_path / "w.npz").predict(parse(EULER).cells) - expected).max() < 1e-4


def test_nmac_without_a_network_degrades_to_mac():
    csp = to_csp(parse(EULER))
    assert "nmac" in ALGORITHMS
    assert solve(csp, "nmac").solution == solve(to_csp(parse(EULER)), "mac").solution


def test_nmac_with_a_prior_is_still_correct(monkeypatch):
    """Even a random network cannot make nmac wrong: it only changes the order of the search."""
    monkeypatch.setattr(neural, "model", lambda: SudokuGNN(random_weights()))
    result = solve_grid(parse(EULER), "nmac")
    assert result.status == "solved"
    assert result.solution == solve_grid(parse(EULER), "mac+").solution


def test_network_only_reports_wrong_grids(monkeypatch):
    monkeypatch.setattr(neural, "model", lambda: SudokuGNN(random_weights()))
    result = solve_grid(parse(EULER), "nn")
    assert result.status in ("solved", "wrong")
    assert result.stats["passes"] == 1 and result.stats["nodes"] == 81 - sum(1 for v in parse(EULER).cells if v)
    if result.status == "wrong":
        assert result.solution is None


def test_missing_model_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(neural, "model", lambda: None)
    with pytest.raises(RuntimeError):
        neural.predict_grid(parse(EULER))
    with pytest.raises(ValueError):
        monkeypatch.setattr(neural, "model", lambda: SudokuGNN(random_weights()))
        neural.predict_grid(parse("." * 16))


def test_entropy_features(monkeypatch):
    monkeypatch.setattr(neural, "model", lambda: SudokuGNN(random_weights()))
    feats = neural.entropy_features(parse(EULER))
    assert 0 <= feats["nn_entropy"] <= np.log(9) + 1e-6
    assert 0 <= feats["nn_confident"] <= 1


@pytest.mark.skipif(not neural.MODEL.exists(), reason="no trained network in data/models/")
def test_trained_network_beats_chance():
    probs = neural.predict_grid(parse(EULER))
    truth = solve_grid(parse(EULER), "mac").solution
    empty = [i for i, v in enumerate(parse(EULER).cells) if not v]
    right = sum(int(probs[i].argmax()) + 1 == truth[i] for i in empty)
    assert right / len(empty) > 0.9  # chance is 1/9


@pytest.mark.skipif(not neural.MODEL.exists(), reason="no trained network in data/models/")
def test_one_pass_solves_an_easy_puzzle_and_nn_uses_it():
    cells, order = neural.one_pass(parse(EULER))
    assert cells == [v for _, v in sorted(solve_grid(parse(EULER), "mac").solution.items())]
    assert len(order) == 49 and solve_grid(parse(EULER), "nn").status == "solved"
