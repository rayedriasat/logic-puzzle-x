# Data

Datasets used by LogicPuzzleX. Large raw downloads live in `data/raw/`, which is git-ignored (the course manual excludes large data files); only small, cited samples are committed.

| Path | Contents | Source |
|---|---|---|
| `sudoku/famous.txt` | 3 well-known 9×9 puzzles, each checked to have exactly one solution | Project Euler #96 (grid 01); "AI Escargot" by A. Inkala (2006); A. Inkala's 2012 "world's hardest Sudoku" |
| `sudoku/rated_sample.csv` | Stratified sample of 1000 rated puzzles (250 per bucket), columns `id,puzzle,rating,bucket` | D. Radcliffe, ["3 million Sudoku puzzles with ratings"](https://www.kaggle.com/datasets/radcliffe/3-million-sudoku-puzzles-with-ratings), Kaggle, CC0-1.0 |
| `sudoku/generated/<N>.txt` | Puzzles from our generator, `<grid> <grade>` per line, for N = 4, 6, 9, 16 | `python main.py bench --exp generate` |
| `kakuro/`, `kenken/`, `futoshiki/`, `nonogram/` `puzzles.txt` | About 30 puzzles per game across sizes and grades, each checked to have exactly one solution | Our generic generator: `python main.py bench --exp samples --limit 2` |
| `zebra/puzzles.txt` | The 1962 "Zebra puzzle" (*Life International*, 17 Dec 1962) plus generated 3-5 house puzzles | Public domain puzzle; our generator |
| `models/sudoku_gnn.npz` | Weights of the recurrent graph neural network (about 100k parameters, numpy arrays); `.json` holds its training curve | `support/train_gnn.py` on Kaggle T4 GPUs, trained on the dataset above |
| `models/difficulty.json` | Ridge-regression difficulty models (feature means, scales, coefficients) | Experiment E8 |
| `results/` | Benchmark CSVs and report figures, plus `machine.txt` (where they ran) and `kaggle_run.txt` / `kaggle_run2.txt` (the runs behind them) | `python main.py bench` |

## Rebuilding the rated sample

The dataset's rating is the mean search-tree depth of an automated solver, from 0 to 8.5. Buckets: `easy` = 0, `medium` ≤ 2, `hard` ≤ 4, `extreme` > 4. Sampling is seeded, so these commands reproduce the committed file:

```bash
kaggle datasets download radcliffe/3-million-sudoku-puzzles-with-ratings -p data/raw --unzip
python main.py bench --exp sample --raw data/raw/sudoku-3m.csv
```

## Rebuilding the results

Run in this order; `e2` reads `e1.csv`, and `e4` and `e5` read what `generate` writes. The committed results used these settings on Kaggle T4 sessions (the solvers are pure Python, so only the CPU matters). `sample`, `e1`, `e2` and `e3` come from one run, and `generate`, `e4` and `e5` from a later run on the same machine type; `results/kaggle_run.txt` records both:

```bash
python main.py bench --exp generate --limit 100
python main.py bench --exp e5
python main.py bench --exp e4 --limit 40 --timeout 10 --algos bt,fc,mrv,lcv,mac,mac+,dpll
python main.py bench --exp e3 --limit 200 --timeout 10
python main.py bench --exp e1 --limit 1000 --timeout 10 --algos bt,fc,mrv,lcv,mac,mac+,dpll
python main.py bench --exp e2
```

## Phase 2: models and experiments E6-E10

Heavy runs go to Kaggle. `support/kaggle_job.py` packs `main.py`, `support/` and `data/` (not `raw/`) into a private script kernel with the rated-puzzle dataset attached, runs each step under a time budget and copies `data/results/` and `data/models/` to the kernel output after every step:

```bash
python -m support.kaggle_job --job train --out build/kaggle-train          # T4 GPU: GNN training, then E7 and E8
kaggle kernels push -p build/kaggle-train
python -m support.kaggle_job --job experiments --out build/kaggle-exp      # CPU: E6, E9, E10
kaggle kernels push -p build/kaggle-exp
kaggle kernels output rayedriasat/logicpuzzlex-phase2-train -p build/out   # then copy output/data/ into data/
```

The steps they run, which also work locally on a smaller scale:

```bash
python -m support.train_gnn --data data/raw/sudoku-3m.csv --minutes 120 --limit 1500000 --batch 512 --exclude data/sudoku/rated_sample.csv
python main.py bench --exp e7 --limit 1000 --timeout 10      # network alone vs MAC / MAC+ / neural MAC
python main.py bench --exp e8 --limit 3000 --raw data/raw/sudoku-3m.csv   # 3000 puzzles per bucket
python main.py bench --exp e6 --limit 20 --timeout 10        # every algorithm on every game
python main.py bench --exp e9 --limit 200                    # games per Minesweeper agent and board
python main.py bench --exp e10 --limit 6                     # generator runs per game and size
```

E7 evaluates on `sudoku/rated_sample.csv`, and training excludes those puzzles (`--exclude`), so the test set is unseen. E8 samples its own puzzles from the raw file, also excluding the rated sample, and splits them 80/20.

## Formats

**Sudoku (`.txt`)**: one puzzle per line, `<grid> <name or grade>`. The grid is row-major with `.` for empty cells (81 characters for 9×9); digits above 9 are the letters A–P. Lines starting with `#` are comments.

**Kakuro (`.txt`)**: one row per line, cells separated by spaces. `#` is a black cell, `.` a white cell, and `D\R` a clue cell with down-sum `D` and right-sum `R` (`-` when absent). Example row: `# 16\- 24\- #`.

**Other games (`<game>/puzzles.txt`)**: blocks that start with `## <id> <difficulty> <size>`; every following line up to the next `## ` is the puzzle text. Lines before the first block are comments. Each game's text format is documented at the top of its module in `support/games/` and shown by the Arcade's Editor:

- *KenKen*: the size N, N rows of cage letters, then one `<letter> <target><op>` line per cage (`+ - * /`, nothing for a one-cell cage).
- *Futoshiki*: 2N-1 lines; cell rows use `<`, `>` or `|` between cells, sign rows use `^` (upper smaller), `v` (upper larger) or `-`.
- *Nonogram*: `rows:` then `cols:` clues; lines separated by `/`, numbers by spaces, `0` for an empty line.
- *Zebra*: `houses: N`, one `attribute: values...` line each, then clues `same | not_same | next_to | right_of | left_of A B` or `at A K`.
