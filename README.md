<div align="center">

# LogicPuzzleX

### A Unified Constraint Satisfaction Engine for Logic Puzzles, with Clause Learning, Neural Value Ordering and Probabilistic Inference

**One constraint engine. Many puzzles. Watch it think.**

An AI playground that solves **Sudoku, Kakuro, KenKen, Futoshiki, Nonograms and Zebra puzzles** with one constraint satisfaction engine, plays **Minesweeper** by probabilistic inference, and adds a **graph neural network** that guides the search. It shows its reasoning live in the browser.

*CSE 440: Artificial Intelligence · North South University · Section 1 · Group 2*

[![CI](https://github.com/rayedriasat/logic-puzzle-x/actions/workflows/ci.yml/badge.svg)](https://github.com/rayedriasat/logic-puzzle-x/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-local%20server-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Pyodide](https://img.shields.io/badge/Pyodide-runs%20in%20the%20browser-654FF0?logo=webassembly&logoColor=white)](https://pyodide.org)

### 🌐 [Live website: rayedriasat.github.io/logic-puzzle-x](https://rayedriasat.github.io/logic-puzzle-x/)

[![Watch the LogicPuzzleX demo on the website](others/src/launch_poster.jpg)](https://rayedriasat.github.io/logic-puzzle-x/)

**[▶ Watch the demo](https://rayedriasat.github.io/logic-puzzle-x/)** · **[🧩 Open the app](https://rayedriasat.github.io/logic-puzzle-x/app.html)**

**[📄 Final report](others/Group_2_Final_report.pdf)** · **[📊 Final slides](others/final_presentation.pptx)** · **[🎬 One-minute demo](others/demo_video.mp4)**

</div>

> **Status: both phases are complete.** Phase 1 built the Sudoku track; Phase 2 added five more games, clause learning, a neuro-symbolic solver, a difficulty model, a Minesweeper agent, smart hints and the Arcade. The roadmap is in [plan.md](plan.md) (§12–§19 for Phase 2).

## Course deliverables

All in [`others/`](others/), as the CSE 440 course manual requires ([checklist](others/README.md)).

| Deliverable | File |
|---|---|
| Final report (8 pages, IEEE double column) | [`others/Group_2_Final_report.pdf`](others/Group_2_Final_report.pdf) |
| Final presentation | [`others/final_presentation.pptx`](others/final_presentation.pptx) |
| One-minute demo video | [`others/demo_video.mp4`](others/demo_video.mp4) |
| Update report (2 pages, IEEE double column) | [`others/update_report.pdf`](others/update_report.pdf) |
| Update presentation | [`others/update_presentation.pptx`](others/update_presentation.pptx) |
| Report sources (LaTeX) and app screenshots | [`others/src/`](others/src/) |

## Highlights

| Feature | What it does |
|---|---|
| One engine, six puzzle families | Sudoku (4×4 to 16×16), Kakuro, KenKen, Futoshiki, Nonogram and Zebra are all factor graphs; each game is a parser, a factor list and a board layout ([support/games/](support/games/)) |
| Watch it think | Animated replay of any solver on any game, with a sentence for every step and a live **search tree** (path to the solution in green, dead ends in red) |
| Algorithm race | Four algorithms on the same puzzle at the same event rate, for every game |
| Clause learning | A CDCL SAT solver (watched literals, first-UIP learning, restarts) that reaches every game through one generic CNF encoding, and proves 16×16 Sudoku uniqueness that DPLL could not |
| Neuro-symbolic Sudoku | A graph neural network trained on 1.5M puzzles passes messages between each cell and its 20 peers; MAC uses its beliefs as the value order (`nmac`) and stays exact |
| Learned difficulty | Ridge models over clue count, solver effort, deduction rules and the network's uncertainty, compared on held-out puzzles |
| Minesweeper agent | Exact mine probabilities from the frontier's factor graph; the probabilistic agent against rule-based and random play |
| Smart hints | For any half-filled board: points out mistakes, or names the next forced cell and the constraints that force it |
| Snap & Solve | Reads a Sudoku from a screenshot (k-nearest neighbours on rendered digit templates) |
| Generator and editor | Unique puzzles for every game, graded easy → extreme; type your own puzzle and the editor counts its solutions |
| Logic track | Sudoku → CNF, DPLL, uniqueness by entailment (KB ∪ {¬s} unsatisfiable ⇒ KB ⊨ s) |
| Benchmarks | Ten reproducible experiments (E1–E10); heavy runs on Kaggle |

## Screenshots

Real screenshots of the running app (`python main.py`).

| | | |
|---|---|---|
| ![Kakuro replay with the search tree](others/src/screens/c_07_kakuro_watch.png) | ![KenKen smart hint](others/src/screens/c_08_kenken_hint.png) | ![Futoshiki race](others/src/screens/c_11_futoshiki_race.png) |
| Kakuro: forward checking replay, the search tree marks 1,096 dead ends | KenKen: a smart hint names the forced cell and the cage that forces it | Futoshiki: four solvers race at one event rate |
| ![GNN confidence heat map](others/src/screens/c_13_neural.png) | ![Minesweeper probabilities](others/src/screens/c_14_mines_probs.png) | ![Sudoku replay](others/src/screens/c_03_watch_mac.png) |
| Neural: the network's confidence and MAC vs Neural MAC | Minesweeper: exact mine probabilities | Watch it think: MAC on the "world's hardest" Sudoku |

## How it works

Each puzzle becomes a **factor graph**: variables `X_i` with domains, and factors `f_j(x) ∈ {0, 1}`. A complete assignment `x` solves the puzzle when

```text
weight(x) = f_1(x) · f_2(x) · … · f_m(x) = 1
```

A 9×9 Sudoku has 81 variables and 810 binary "≠" factors. The other games only bring new factors, and each factor knows how to prune its own domains:

| Game | Variables | Factors |
|---|---|---|
| Sudoku | cells, 1..N | all-different per row, column and box |
| Kakuro | white cells, 1..9 | one sum-and-all-different factor per run (exact support for short runs) |
| KenKen | cells, 1..N | Latin square + one arithmetic cage factor (+ − × ÷) per cage |
| Futoshiki | cells, 1..N | Latin square + "less than" factors (bounds propagation) |
| Nonogram | cells, {0, 1} | one line factor per row and column (a line solver over all block placements) |
| Zebra | each attribute value, its house 1..5 | all-different per attribute + one factor per clue (same house, next to, left of…) |
| Minesweeper | hidden frontier cells, {0, 1} | one count factor per revealed number |

The solver climbs an **algorithm ladder**, the same for every game:

| ID | Technique |
|---|---|
| `bt` | Naive backtracking (depth-first over partial assignments) |
| `fc` | + Forward checking |
| `mrv` | + Minimum remaining values (degree tie-break) |
| `lcv` | + Least constraining value |
| `mac` | Maintaining arc consistency (AC-3 after every assignment) |
| `mac+` | + Global all-different reasoning (hidden singles) |
| `dpll` | Sudoku as CNF, solved with DPLL (unit propagation) |
| `cdcl` | Any game as CNF, solved with conflict-driven clause learning |
| `nmac` | MAC with the graph neural network's value order (Sudoku 9×9) |
| `nn` | The network alone: fill its most confident cell, repeat (no guarantee) |

## Results

Measured on a 4-vCPU Kaggle session with a 10 s limit per run; each time is the median of 3 runs. The solvers are pure Python, so the times compare techniques and say little about absolute speed. The raw data and figures are in [data/results/](data/results/), and the Benchmarks tab shows the same numbers.

**E1: what each technique buys** (1000 rated puzzles, 250 per difficulty bucket)

| Algorithm | Median nodes | Median ms | Timed out |
|---|---:|---:|---:|
| `bt` | 17,890 | 4,185 | 32.9% |
| `fc` | 5,446 | 406 | 2.3% |
| `mrv` | 210 | 27 | 0% |
| `lcv` | 219 | 30 | 0% |
| `mac` | 113 | 44 | 0% |
| `mac+` | 58 | 24 | 0% |
| `dpll` | 448 | 103 | 0% |

The `bt` and `fc` figures are lower bounds, because a run that hits the limit counts only the nodes it reached.

![Search nodes per algorithm in each difficulty bucket](data/results/e1_nodes.png)

How the predictions in our plan held up:

| Prediction | Result |
|---|---|
| MRV gives the largest single jump | **Confirmed.** 23× fewer nodes than forward checking (paired median). No other step reaches 3×. |
| Naive backtracking times out on the hardest bucket while MAC solves everything in milliseconds | **Half right.** MAC solved all 1000 (median 44 ms, worst 634 ms). But `bt` timed out on 30% of easy puzzles and 36% of extreme ones, so its failures barely follow difficulty. |
| With `mac+`, most easy puzzles need no search | **Confirmed.** Zero backtracks on 100% of easy, 42% of medium, 33% of hard and 18% of extreme puzzles. |
| Effort correlates with difficulty, but imperfectly | **Confirmed.** Spearman ρ runs from 0.118 (`bt`) to 0.475 (`mac+`). The rating comes from an automated solver rather than from people, so this is not direct evidence about human difficulty. `bt` and `fc` are scored only on the puzzles they solved. |

Two results we did not predict: LCV adds nothing here (paired median 1.00×), and MAC roughly halves the nodes yet runs slower than MRV (44 ms against 27 ms). Hidden singles are what pay off: `mac+` is the fastest configuration, and its slowest puzzle took 67 ms.

**E3: one puzzle, three formulations** (200 rated puzzles)

| Formulation | Algorithm | Variables | Factors or clauses | Median nodes | Median ms |
|---|---|---:|---:|---:|---:|
| Binary ≠ | `mac` | 81 | 810 | 124 | 49 |
| Global AllDifferent | `mac` | 81 | 27 | 124 | 24 |
| Global + hidden singles | `mac+` | 81 | 27 | 58 | 25 |
| CNF | `dpll` | 729 | 11,745 | 441 | 108 |
| Extended CNF | `dpll` | 729 | 11,988 | 73 | 34 |

Global factors keep the same search and halve the time. The 243 redundant clauses of the extended CNF cut DPLL's nodes sixfold.

**E4: scaling up** (generated puzzles: 10 at 4×4, 12 at 6×6, 40 at 9×9, 8 at 16×16)

Every algorithm handles 9×9, and only `bt` times out there (12.5%). At 16×16 only `mac+` finishes, in a median 208 ms; the other six hit the limit on all 8 puzzles. E6 below extends this comparison to the other games.

![Median solve time against grid size](data/results/e4_scale.png)

**E5: generator quality** (100 9×9 puzzles per requested grade)

| Requested | Hit rate | Median clues | Median seconds | Proved unique |
|---|---:|---:|---:|---:|
| Easy | 100% | 38 | 0.54 | 100% |
| Medium | 100% | 31 | 0.82 | 100% |
| Hard | 100% | 25 | 1.88 | 100% |
| Extreme | 67% | 24 | 16.65 | 100% |

An Extreme request that misses returns the closest grade instead; all 33 misses came back Hard. Uniqueness is proved by DPLL entailment up to 9×9; at 16×16, where DPLL cannot finish the proof, the Phase 2 CDCL solver proves it (about 0.1 s per puzzle). Clue counts follow the generator's target for each grade, so they are a setting and not a finding.

### Phase 2 results (E6–E10)

Kaggle runs: GNN training, E7 and E8 on a T4 GPU session; E6, E9 and E10 on a 4-vCPU session ([data/results/kaggle_run2.txt](data/results/kaggle_run2.txt)).

**E6: one engine, every game** (20 sample puzzles per game, 10 s limit). Median search nodes:

| Game | `bt` | `fc` | `mrv` | `mac` | `mac+` | `cdcl` |
|---|---:|---:|---:|---:|---:|---:|
| Sudoku (4×4 to 16×16) | 4,585 (45% timed out) | 2,758 (40%) | 560 (40%) | 216 (40%) | 105 | 86 |
| Kakuro | 17,052 (35%) | 68 | 226 | 16 | 16 | 16 |
| KenKen | 2,226 | 74 | 88 | 25 | 25 | 25 |
| Futoshiki | 47,092 (35%) | 51 | 38 | 21 | 20 | 20 |
| Nonogram | 170,038 (50%) | 100 | 64 | 64 | 64 | 64 |
| Zebra | 464 | 92 | 32 | 20 | 20 | 22 |

With no game-specific search code, the same ladder holds in every game: naive backtracking times out on a third to half of the puzzles in four games, while MAC's median stays between 16 and 64 nodes on every game except Sudoku. Only `mac+` and clause learning (`cdcl`) finish every puzzle, including the 16×16 Sudokus. The ladder is not monotone everywhere: on Kakuro, MRV searches more than plain forward checking (226 against 68 median nodes). On Nonograms, every algorithm that propagates gives the same count, because the line factors already decide most cells.

![Median nodes per game and algorithm](data/results/e6_games.png)

**E7: neuro-symbolic Sudoku** (the graph neural network, 101k parameters, trained for 2 h on 1.5M puzzles that exclude the test set; tested on the 1000 rated puzzles)

| Bucket | Cells right (one pass) | Puzzle right (one pass) | Puzzle right (one cell per pass) | MAC backtracks | MAC+ backtracks | Neural MAC backtracks |
|---|---:|---:|---:|---:|---:|---:|
| Easy | 99.9% | 99.2% | 1.6% | 69.8 | 0.0 | 1.3 |
| Medium | 94.6% | 74.8% | 6.0% | 81.9 | 1.6 | 4.9 |
| Hard | 88.6% | 51.2% | 8.4% | 106.9 | 4.5 | 12.1 |
| Extreme | 82.6% | 30.4% | 8.0% | 149.5 | 10.8 | 40.4 |

Backtracks are means. Three findings:
- **The network guides search well.** Used as MAC's value order, it cuts MAC's backtracks 52× on easy puzzles and 3.7× on extreme ones. Neural MAC solved all 1000, as it must, since propagation and search stay exact. Hidden singles (`mac+`) still backtrack less, and `mac+` runs faster (median 28–30 ms against 38–40 ms).
- **Alone, it is right in proportion to difficulty**: whole puzzles from 99% (easy) down to 30% (extreme) in a single forward pass.
- **Re-running it one cell at a time is much worse**, which we did not expect. Nearly full grids never appear in the training data (dataset puzzles leave 50+ cells empty). On grids with one empty cell its accuracy collapses: digits 4 and 6 drop to 0%. The `nn` solver therefore uses one pass; training on partly filled grids is the fix for future work.

![Network accuracy and backtracks per bucket](data/results/e7_neural.png)

**E8: what predicts difficulty?** (ridge regression; 12,000 rated puzzles, 3,000 per bucket, split 80/20; none from the E7 test set)

| Features | Spearman ρ (test) | MAE (rating 0–8.5) |
|---|---:|---:|
| Clue count | −0.002 | 1.46 |
| Network uncertainty (+ clues) | 0.705 | 1.01 |
| Solver effort (mac, mac+) | 0.635 | 1.10 |
| Solver effort + deduction rules | 0.802 | 0.93 |
| All | **0.864** | **0.79** |

Clue count says nothing about difficulty here. The network's uncertainty alone beats raw solver effort, and the mix of deduction rules (naked singles, hidden singles, guesses) adds the most.

![Difficulty model comparison](data/results/e8_difficulty.png)

**E9: Minesweeper agents** (200 games per agent and board; the first click is always safe)

| Board | Random | Rule (propagation only) | Probabilistic (exact inference) |
|---|---:|---:|---:|
| Beginner 9×9, 10 mines | 0% | 78.5% | **94.5%** |
| Intermediate 16×16, 40 mines | 0% | 49.5% | **85.5%** |
| Expert 16×30, 99 mines | 0% | 1.5% | **45.5%** |

Exact marginals matter most where guessing is unavoidable. On expert boards the rule agent must guess 3.7 times per game and almost always loses; the probabilistic agent guesses 2.7 times, at the safest cells, and wins 30 times as often. A median expert game costs 14 s of exact enumeration in pure Python.

![Win rate per agent](data/results/e9_minesweeper.png)

**E10: one generator for every game** (6 runs per game and size, 60 s budget, medium grade requested)

Every KenKen, Futoshiki, Nonogram and Zebra run produced a puzzle proved unique, in under 0.6 s (median). Kakuro is the hard case: a random fill rarely has a unique solution, so the generator repairs the fill by local search. That takes a median 11 s at 5×5 and 6×6 and 23 s at 7×7; at 8×8, 3 of 6 runs hit the budget. The 8×8 samples in `data/` were generated offline with a longer budget.

## The AI playground

`python main.py`, then open the app:

| Tab | What to try |
|---|---|
| **Arcade** | Pick a game. *Play* with smart hints, *Watch it think* with narration and the search tree, *Race* four algorithms, *Editor* to type a puzzle and check that it has exactly one solution, *Generate* a new one |
| **Neural** | The network's confidence over the current Sudoku as a heat-map, network-only vs Neural MAC vs MAC, predicted difficulty, Snap & Solve |
| **Minesweeper** | Play yourself, show every hidden cell's exact mine probability, or let an agent play |
| Play · Watch it think · Race · Explain · Generate | The Phase 1 Sudoku tabs, now with the CDCL, Neural MAC and network-only solvers |
| **Benchmarks** | E1–E10 tables and charts |

## Quick start

Requires Python 3.12. With [uv](https://docs.astral.sh/uv/):

```bash
uv venv --python 3.12
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
uv pip install -r requirements.txt
python main.py
```

With plain pip:

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

The overview page opens at <http://127.0.0.1:8000> and the app is at `/app.html`; API docs are at `/docs`.

## Usage

```text
python main.py                                   # launch the web app
python main.py solve "<puzzle>" --algo mac       # solve from the command line (add --explain for the reasoning)
python main.py solve data/zebra/puzzles.txt --type zebra --explain   # any game: --type kakuro|kenken|futoshiki|nonogram|zebra
python main.py bench --exp e1                    # run an experiment, write data/results/ (e1-e10, see data/README.md)
python main.py generate --difficulty hard        # create a puzzle with a unique solution (add --type and --size)
python main.py site                              # build the static website for GitHub Pages into site/
python -m support.kaggle_job --job train --out build/k   # pack the heavy runs into a Kaggle kernel
python -m pytest -q                              # run the tests
```

## Deploy

The website (an overview page with the demo video, plus the app at `app.html`) is published to **GitHub Pages** for free. Pages only serves static files, so the static build runs the solver's Python code in the visitor's browser with [Pyodide](https://pyodide.org) (WebAssembly). No server is needed. The first visit downloads about 12 MB of Pyodide, and solving runs roughly 3× slower than under `python main.py`.

[.github/workflows/pages.yml](.github/workflows/pages.yml) builds and publishes the site on every push to `main`. One-time setup: in the repo, open **Settings → Pages** and set **Build and deployment → Source** to **GitHub Actions**. The site is live at <https://rayedriasat.github.io/logic-puzzle-x/>.

To build and preview it locally:

```bash
python main.py site                 # writes site/
python -m http.server -d site       # open http://localhost:8000
```

How it fits together: [support/api.py](support/api.py) holds the API logic that both front ends use. The FastAPI server ([support/server.py](support/server.py)) wraps it for local use. [support/site.py](support/site.py) zips it with the solver modules and `data/sudoku/` into `py.zip`, precomputes `benchmarks.json`, and sets `config.js` so that `api.js` sends requests to Web Workers ([support/web/pyworker.js](support/web/pyworker.js)) rather than to `/api`.

## Repository structure

Organized as the course manual requires:

```text
├── main.py            # entry point: serve | solve | bench | generate | site
├── README.md          # this file
├── requirements.txt   # Python libraries
├── data/              # datasets, sample puzzles per game, trained models, results (see data/README.md)
├── support/           # all other code: CSP engine, SAT, AI modules, web UI, tests
│   └── games/         # one module per game, on the shared engine
└── others/            # course deliverables (see "Course deliverables" above)
    ├── Group_2_Final_report.pdf
    ├── final_presentation.pptx
    ├── demo_video.mp4
    ├── update_report.pdf
    ├── update_presentation.pptx
    └── src/           # report LaTeX sources, app screenshots, website launch video
```

## Code tour

This table is the route for our 4-minute code walkthrough.

| Step | File | What to look at |
|---|---|---|
| 1 | [main.py](main.py) | CLI and how the app starts |
| 2 | [support/csp.py](support/csp.py) | Factor graph model, `weight(x)`, `delta` |
| 3 | [support/solver.py](support/solver.py) | One backtracking search; `ALGORITHMS` is the whole ladder |
| 4 | [support/propagation.py](support/propagation.py) | Forward checking, AC-3, hidden singles |
| 5 | [support/trace.py](support/trace.py) | The event log the UI replays |
| 6 | [support/sudoku.py](support/sudoku.py) | Puzzle → factors |
| 7 | [support/sat.py](support/sat.py) | CNF encoding, DPLL, uniqueness by entailment |
| 8 | [support/explain.py](support/explain.py) · [support/generator.py](support/generator.py) | Deductions in English; unique graded puzzles |
| 9 | [support/benchmark.py](support/benchmark.py) · [support/figures.py](support/figures.py) | Experiments E1–E5 |
| 10 | [support/api.py](support/api.py) · [support/server.py](support/server.py) · [support/web/](support/web/) | API and UI (`replay.js` drives every animation); `index.html` is the overview page, `app.html` the app |
| 11 | [support/games/base.py](support/games/base.py) · [support/games/](support/games/) | The game interface; each game is a parser, factors and a layout (`kakuro.py` shows a custom `revise`) |
| 12 | [support/cdcl.py](support/cdcl.py) | Any factor graph → CNF; clause learning with watched literals |
| 13 | [support/neural.py](support/neural.py) · [support/train_gnn.py](support/train_gnn.py) | The graph neural network in numpy; its PyTorch training script |
| 14 | [support/difficulty.py](support/difficulty.py) · [support/hints.py](support/hints.py) · [support/imagein.py](support/imagein.py) | Learned difficulty, smart hints and narration, screenshot import |
| 15 | [support/games/minesweeper.py](support/games/minesweeper.py) | Exact mine probabilities; the three agents |
| 16 | [support/experiments.py](support/experiments.py) · [support/kaggle_job.py](support/kaggle_job.py) | Experiments E6–E10 and the Kaggle runner |
| 17 | [support/api_games.py](support/api_games.py) · [support/web/arcade.js](support/web/arcade.js) · [support/web/gameboard.js](support/web/gameboard.js) | Phase 2 API; one board renderer and replay for every game |
| 18 | [support/tests/](support/tests/) | pytest suite, run by CI on every push |

## Team

| Name | Student ID | Phase 1 | Phase 2 |
|---|---|---|---|
| Rayed Riasat Rabbi | 2311649042 | Puzzle modeling, propagation, generator | Plan, game interface, the five new game engines, neural solver integration, API and Arcade integration |
| Md Shihabul Alam Shihab | 2233115642 | CSP engine and search | CDCL and the generic CNF, hint engine, GNN and difficulty pipelines, Kaggle runs |
| Rifat Imtiaze Ruddro | 2311474642 | Logic track, explanations, experiments | Tests, Minesweeper agent, datasets, experiment figures, docs |
| Sayma Akhter Snigdha | 1620838042 | Web app, demo video, integration | Arcade, Neural and Minesweeper tabs, UI polish, README |

## References

Full list (30 references) in our [final report](others/Group_2_Final_report.pdf). Key sources: Russell & Norvig, *AIMA* (Ch. 6–7); Mackworth (1977) on AC-3; Haralick & Elliott (1980) on forward checking; Davis, Logemann & Loveland (1962) on DPLL; Simonis (2005) and Lynce & Ouaknine (2006) on Sudoku as CSP and SAT; the CSE 440 course notes.

## Acknowledgements

Course: CSE 440, North South University. AI tools: Claude (Anthropic) helped draft the project plan and the repository scaffold, and assisted with the Phase 2 implementation; the team reviewed, tested and ran every part. Phase 2 references: Marques-Silva & Sakallah (1999) on CDCL; Moskewicz et al. (2001) on watched literals and VSIDS; Palm, Paquet & Winther (2018), *Recurrent Relational Networks*, for message passing on Sudoku; Pelánek (2014) on difficulty rating; Studholme (2000) on Minesweeper as a CSP.
