"""Phase 2 experiments (support/experiments.py) on tiny inputs, and the Kaggle job packer."""
import ast
import base64
import csv
import io
import json
import re
import zipfile

import pytest

from support import benchmark, experiments, figures, kaggle_job, neural
from support.games import get


@pytest.fixture
def results(tmp_path, monkeypatch):
    """Write CSVs and figures to a temporary folder and run the sweeps in this process."""
    for module in (figures, benchmark, experiments):
        monkeypatch.setattr(module, "RESULTS", tmp_path)
    monkeypatch.setattr(experiments, "_sweep", lambda fn, jobs, workers, *rest: [fn(job) for job in jobs])
    return tmp_path


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_e6_runs_the_ladder_on_every_game(results):
    path = experiments.e6(limit=1, timeout=5, workers=1, algorithms=["fc", "mac", "cdcl"])
    rows = read(path)
    assert {r["game"] for r in rows} == {"sudoku", "kakuro", "kenken", "futoshiki", "nonogram", "zebra"}
    assert all(r["timeout_pct"] == "0.0" for r in rows)
    assert (results / "e6_games.png").exists()


def test_e9_compares_the_agents(results, monkeypatch):
    monkeypatch.setattr(experiments, "E9_BOARDS", {"beginner": (9, 9, 10)})
    rows = read(experiments.e9(games=3, workers=1))
    assert [r["agent"] for r in rows] == ["random", "rule", "probabilistic"]
    assert float(rows[0]["win_rate"]) <= float(rows[2]["win_rate"])
    assert (results / "e9_minesweeper.png").exists()


def test_e10_checks_generated_puzzles(results, monkeypatch):
    monkeypatch.setattr(get("kakuro"), "sizes", (5,))
    for game_id in ("kenken", "futoshiki", "nonogram", "zebra", "sudoku"):
        monkeypatch.setattr(get(game_id), "sizes", (get(game_id).live_sizes[0],))
    rows = read(experiments.e10(per_game=1, workers=1, budget=30))
    assert len(rows) == 5 and all(r["unique"] == "1" for r in rows if r["success"] == "1")  # Sudoku is E5


@pytest.mark.skipif(not neural.MODEL.exists(), reason="no trained network in data/models/")
def test_e7_reports_the_network_and_nmac(results, monkeypatch):
    monkeypatch.setattr(experiments, "load_rated", lambda limit=None: benchmark.load_rated(8))
    rows = read(experiments.e7(limit=8, timeout=10, workers=1))
    assert [r["bucket"] for r in rows] == ["easy", "medium", "hard", "extreme"]
    assert all(float(r["nmac_solved"]) == 1 for r in rows)  # the symbolic part keeps nmac correct
    assert (results / "e7_neural.png").exists()


def test_e8_fits_and_saves_difficulty_models(results, tmp_path, monkeypatch):
    raw = tmp_path / "raw.csv"
    rated = benchmark.load_rated(40)
    with open(raw, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["id", "puzzle", "solution", "clues", "difficulty"])
        out.writerows([f"x{i}", r["puzzle"][::-1], "", 0, r["rating"]] for i, r in enumerate(rated))  # mirrored grids
    monkeypatch.setattr(experiments, "MODELS_DIR", tmp_path / "models")
    rows = read(experiments.e8(raw, per_bucket=10, workers=1))
    assert {r["model"] for r in rows} >= {"clues", "solver", "solver+rules"}
    saved = json.loads((tmp_path / "models" / "difficulty.json").read_text(encoding="utf-8"))
    assert set(saved) == {r["model"] for r in rows}


def test_samples_writes_unique_blocks(results, tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "ROOT", tmp_path)
    monkeypatch.setattr(experiments, "GRADES", ["easy"])
    for game_id in ("kakuro", "kenken", "futoshiki", "nonogram", "zebra"):
        monkeypatch.setattr(get(game_id), "sizes", (get(game_id).live_sizes[0],))
    experiments.samples(per=1, workers=1, budget=30)
    text = (tmp_path / "data" / "zebra" / "puzzles.txt").read_text(encoding="utf-8")
    assert "## einstein-1962 famous 5" in text  # hand-written puzzles are kept
    assert len(re.findall(r"^## zebra-", text, re.M)) == 1


def test_kaggle_kernel_packs_the_code(tmp_path):
    out = kaggle_job.build("experiments", tmp_path)
    meta = json.loads((out / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["is_private"] and kaggle_job.DATASET in meta["dataset_sources"]
    assert not meta["enable_gpu"]  # pure-Python sweeps; only the training job asks for a T4
    train = json.loads((kaggle_job.build("train", tmp_path / "t") / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert train["enable_gpu"] and train["machine_shape"] == "NvidiaTeslaT4"
    script = (out / f"{meta['title']}.py").read_text(encoding="utf-8")
    ast.parse(script)
    payload = re.search(r'PAYLOAD = "([^"]+)"', script).group(1)
    names = set(zipfile.ZipFile(io.BytesIO(base64.b64decode(payload))).namelist())
    assert {"main.py", "support/games/kakuro.py", "support/experiments.py", "data/kakuro/puzzles.txt"} <= names
    assert not any("tests" in n for n in names)
