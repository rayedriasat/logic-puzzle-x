// Neural tab: what the graph neural network believes about the current Sudoku, how far it gets alone,
// how it guides MAC (nmac), what the difficulty model predicts, and Snap & Solve (screenshot import).
import { post, store, toast, toPuzzle } from "./api.js";
import { ALGO_LABELS } from "./arcade.js";
import { Board } from "./board.js";
import { DIGITS, digitOf } from "./replay.js";

const $ = (id) => document.getElementById(id);
let board = null;
let last = null;

function drawBoard() {
  const puzzle = store.puzzle;
  board = new Board($("neural-board"), puzzle, { marks: false });
  board.paint(Int32Array.from(puzzle.grid, digitOf), new Int32Array(puzzle.size ** 2));
  board.cells.forEach((el) => { el.style.background = ""; });
  $("neural-out").textContent = puzzle.size === 9 ? "Ask the network what it believes about each empty cell."
    : "The network was trained on 9×9 Sudoku: pick a 9×9 puzzle.";
}

function heat(body, showTruth) {
  const puzzle = store.puzzle;
  board.cells.forEach((el, i) => {
    if (puzzle.grid[i] !== ".") return;
    const p = body.confidence[i];
    el.textContent = DIGITS[body.top[i] - 1];
    el.style.background = `color-mix(in srgb, var(--cyan) ${Math.round(p * 55)}%, transparent)`;
    el.style.color = p > 0.9 ? "var(--text)" : "var(--muted)";
    el.title = `network: ${DIGITS[body.top[i] - 1]} with p = ${p.toFixed(2)}`;
    el.classList.toggle("conflict", Boolean(showTruth && body.truth && body.top[i] !== body.truth[i]));
  });
}

async function ask() {
  if (store.puzzle.size !== 9) return toast("The network was trained on 9×9 Sudoku");
  $("neural-ask").disabled = true;
  try {
    const body = await post("/api/neural", { puzzle: store.puzzle.grid });
    if (!body.available) {
      $("neural-out").textContent = "No trained network in data/models/ (see plan.md §14.2).";
      return;
    }
    last = body;
    heat(body, false);
    $("neural-out").innerHTML = `One pass: <b>${body.oneshot_right} / ${body.empty}</b> empty cells right ·
      mean entropy ${body.nn_entropy.toFixed(2)} nats · ${(100 * body.nn_confident).toFixed(0)}% of cells above p = 0.9<br>
      One cell at a time instead (${body.passes} passes): <b>${body.iterative_solved ? "solved ✓" : "wrong ✗"}</b>.
      That is usually worse: nearly full grids never appear in training, so late passes are out of distribution (E7).
      Brighter cells are more confident; "Show mistakes" marks the cells it gets wrong in one pass.`;
  } catch (error) {
    toast(error.message);
  } finally {
    $("neural-ask").disabled = false;
  }
}

async function compare() {
  $("neural-compare").disabled = true;
  $("neural-table").textContent = "Running four solvers…";
  try {
    const algorithms = store.puzzle.size === 9 ? ["mac", "mac+", "nmac", "nn"] : ["mac", "mac+", "cdcl", "dpll"];
    const { results } = await post("/api/race", { puzzle: store.puzzle.grid, algorithms });
    $("neural-table").innerHTML = `<table><thead><tr><th>Solver</th><th>Result</th><th>Nodes</th><th>Backtracks</th><th>ms</th></tr></thead><tbody>${
      results.map((r) => `<tr><td>${ALGO_LABELS[r.algorithm]}</td><td>${r.status}</td><td>${r.stats.nodes.toLocaleString()}</td>
        <td>${r.stats.backtracks.toLocaleString()}</td><td>${r.stats.ms.toFixed(1)}</td></tr>`).join("")}</tbody></table>
      <p class="caption">Neural MAC keeps MAC's propagation and search (so it is always right) but orders values by the network's belief.</p>`;
  } catch (error) {
    $("neural-table").textContent = error.message;
  } finally {
    $("neural-compare").disabled = false;
  }
}

async function rate() {
  try {
    const body = await post("/api/difficulty", { puzzle: store.puzzle.grid });
    $("neural-rating").innerHTML = `Predicted rating <b>${body.rating}</b> (${body.bucket}) from the <code>${body.model}</code> model ·
      ${body.features.clues} clues · per empty cell: ${body.features.hidden.toFixed(2)} hidden-single steps,
      ${body.features.guess.toFixed(2)} guesses`;
  } catch (error) {
    $("neural-rating").textContent = error.message;
  }
}

function snap(file) {
  if (!file) return;
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const body = await post("/api/import", { image: reader.result });
      const low = body.confidence.filter((c) => c < 0.67).length;
      store.setPuzzle(toPuzzle(body.puzzle, "Snapped puzzle"));
      $("neural-snap-out").textContent = `Read ${[...body.puzzle].filter((c) => c !== ".").length} digits` +
        (low ? `; ${low} of them with a split vote, check them` : "") + ". It is now the current puzzle.";
    } catch (error) {
      $("neural-snap-out").textContent = error.message;
    }
  };
  reader.readAsDataURL(file);
}

export function showNeural() {
  drawBoard();
}

export function initNeural() {
  $("neural-ask").addEventListener("click", ask);
  $("neural-truth").addEventListener("click", () => { if (last) heat(last, true); });
  $("neural-compare").addEventListener("click", compare);
  $("neural-rate").addEventListener("click", rate);
  $("neural-snap").addEventListener("change", (e) => snap(e.target.files[0]));
  store.onPuzzle(() => {
    last = null;
    $("neural-table").textContent = "";
    $("neural-rating").textContent = "";
    if (!$("view-neural").hidden) drawBoard();
  });
}
