// Arcade tab: every game on one generic board. Modes: Play (smart hints), Watch (replay + narration +
// search tree), Race (four algorithms at one event rate) and Editor (custom puzzles, uniqueness check).
import { get, post, toast } from "./api.js";
import { GameBoard, GameReplay, valueSet } from "./gameboard.js";
import { Player } from "./replay.js";
import { SearchTree } from "./searchtree.js";

const $ = (id) => document.getElementById(id);
export const ALGO_LABELS = {
  bt: "Naive", fc: "Forward checking", mrv: "MRV", lcv: "MRV + LCV", mac: "MAC", "mac+": "MAC+",
  cdcl: "SAT (CDCL)", dpll: "SAT (DPLL)", nmac: "Neural MAC", nn: "Network only",
};
const GRADES = ["easy", "medium", "hard", "extreme"];

const state = {
  games: [], game: null, text: "", layout: null, solution: null, entries: {}, selected: null, mode: "play",
  replay: null, player: null, steps: [], tree: null, board: null, algorithm: "mac", race: null,
};

const describe = () => state.games.find((g) => g.id === state.game);

function chips(root, items, current, onPick) {
  root.replaceChildren(...items.map(([value, label]) => {
    const b = document.createElement("button");
    b.textContent = label;
    b.dataset.value = value;
    b.setAttribute("aria-pressed", value === current);
    b.addEventListener("click", () => {
      root.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b));
      onPick(value);
    });
    return b;
  }));
}

// --- loading puzzles -------------------------------------------------------------------------------

async function loadText(text, label = "") {
  const body = await post(`/api/games/${state.game}/check`, { puzzle: text });
  state.text = body.text;
  state.layout = body.layout;
  state.solution = null;
  state.entries = {};
  state.selected = null;
  state.lastHint = null;
  $("arcade-hint").textContent = "";
  $("arcade-apply").hidden = true;
  $("arcade-info").textContent = `${label ? `${label} · ` : ""}${body.clues} clues · ${
    body.unique ? `unique ✓ · graded ${body.grade}` : body.solutions === 0 ? "no solution" : "more than one solution"}`;
  $("arcade-editor-text").value = body.text;
  showMode(state.mode);
}

async function pickGame(id) {
  state.player?.pause();
  state.game = id;
  const game = describe();
  $("arcade-rules").textContent = game.rules;
  $("arcade-size").innerHTML = game.live_sizes.map((n) => `<option value="${n}">${n}</option>`).join("");
  const list = await get(`/api/games/${id}/puzzles?limit=200`);
  $("arcade-puzzle").innerHTML = list.map((p, i) =>
    `<option value="${i}">${p.id} · ${p.difficulty} · ${p.size}</option>`).join("");
  $("arcade-puzzle").onchange = () => loadText(list[$("arcade-puzzle").value].puzzle, list[$("arcade-puzzle").value].id)
    .catch((e) => toast(e.message));
  chips($("arcade-algos"), game.algorithms.map((a) => [a, ALGO_LABELS[a] ?? a]), "mac", (a) => { state.algorithm = a; });
  state.algorithm = "mac";
  $("arcade-race-picks").innerHTML = [0, 1, 2, 3].map((i) => `<select aria-label="Racer ${i + 1}">${
    game.algorithms.map((a) => `<option value="${a}"${a === ["bt", "fc", "mrv", "mac"][i] ? " selected" : ""}>${ALGO_LABELS[a] ?? a}</option>`).join("")}</select>`).join("");
  if (list.length) await loadText(list[0].puzzle, list[0].id);
  else $("arcade-info").textContent = "No sample puzzles yet: press Generate.";
}

async function generate() {
  const button = $("arcade-generate");
  button.disabled = true;
  $("arcade-info").textContent = "Generating a puzzle with exactly one solution…";
  try {
    const body = await post(`/api/games/${state.game}/generate`, {
      size: Number($("arcade-size").value), difficulty: $("arcade-difficulty").value,
    });
    await loadText(body.puzzle, `generated ${body.grade}`);
  } catch (error) {
    toast(error.message);
    $("arcade-info").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

// --- modes -----------------------------------------------------------------------------------------

function showMode(mode) {
  state.mode = mode;
  state.player?.pause();
  ["play", "watch", "race", "editor"].forEach((m) => { $(`arcade-${m}-panel`).hidden = m !== mode; });
  $("arcade-transport-wrap").hidden = mode !== "watch";
  $("arcade-narration").hidden = mode !== "watch";
  $("arcade-race").hidden = mode !== "race";
  $("arcade-board").hidden = mode === "race";
  if (!state.layout) return;
  if (mode === "play" || mode === "editor") drawPlay();
  if (mode === "watch") drawEmptyReplay();
}

function playValues() {
  const n = state.layout.domains.length;
  const givens = state.layout.givens ?? {};
  return Array.from({ length: n }, (_, v) => (v in givens ? givens[v] : state.entries[v] ?? null));
}

function drawPlay(wrong = new Set()) {
  state.board = new GameBoard($("arcade-board"), state.layout, { onSelect: select, marks: false });
  state.board.paint(playValues(), null, { wrong });
  state.board.select(state.selected);
  buildPad();
}

function buildPad() {
  const values = valueSet(state.layout);
  const pad = $("arcade-pad");
  pad.hidden = state.layout.mode === "matrix" || state.layout.style === "nonogram";
  pad.style.setProperty("--pad-cols", Math.min(5, Math.ceil(Math.sqrt(values.length + 1))));
  pad.replaceChildren(...values.map((x) => {
    const b = document.createElement("button");
    b.textContent = state.layout.labels?.[x] ?? x;
    b.addEventListener("click", () => enter(x));
    return b;
  }));
}

function select(v, column) {
  if (state.mode !== "play" || v in (state.layout.givens ?? {})) return;
  if (state.layout.mode === "matrix") {  // Zebra: clicking a house puts the value there (again: clear it)
    if (state.entries[v] === column) delete state.entries[v]; else state.entries[v] = column;
    state.board.paint(playValues(), null);
    return;
  }
  if (state.layout.style === "nonogram") {  // cycle: empty -> shaded -> blank -> empty
    const now = state.entries[v];
    if (now === undefined) state.entries[v] = 1; else if (now === 1) state.entries[v] = 0; else delete state.entries[v];
    state.board.paint(playValues(), null);
    return;
  }
  state.selected = v;
  state.board.select(v);
}

function enter(value) {
  const v = state.selected;
  if (v === null || v in (state.layout.givens ?? {})) return;
  if (value === null) delete state.entries[v]; else state.entries[v] = value;
  state.board.paint(playValues(), null);
  $("arcade-hint").textContent = "";
}

async function solution() {
  if (!state.solution) {
    const body = await post(`/api/games/${state.game}/solve`, { puzzle: state.text, algorithm: "mac+", trace: false });
    state.solution = body.values;
  }
  return state.solution;
}

async function check() {
  try {
    const truth = await solution();
    if (!truth) return toast("This puzzle has no solution.");
    const wrong = new Set(Object.entries(state.entries).filter(([v, x]) => truth[v] !== x).map(([v]) => Number(v)));
    const filled = Object.keys(state.entries).length + Object.keys(state.layout.givens ?? {}).length;
    drawPlay(wrong);
    $("arcade-hint").textContent = wrong.size ? `${wrong.size} cell${wrong.size > 1 ? "s are" : " is"} wrong (marked).`
      : filled === truth.length ? "Solved! Every cell is right." : "Everything so far is right.";
  } catch (error) { toast(error.message); }
}

async function hint() {
  try {
    const body = await post(`/api/games/${state.game}/hint`, { puzzle: state.text, entries: state.entries });
    $("arcade-hint").textContent = body.text;
    state.lastHint = body;
    if (body.var !== undefined) {
      state.board.mark("hinted", [body.var]);
      if (body.kind === "mistake") drawPlay(new Set(body.vars));
    }
    $("arcade-apply").hidden = !["forced", "hidden", "choice"].includes(body.kind);
  } catch (error) { toast(error.message); }
}

function applyHint() {
  const h = state.lastHint;
  if (!h || h.var === undefined) return;
  state.entries[h.var] = h.value;
  state.board.paint(playValues(), null);
  state.board.mark("hinted", []);
  $("arcade-apply").hidden = true;
}

async function reveal() {
  try {
    const truth = await solution();
    truth?.forEach((x, v) => { if (!(v in (state.layout.givens ?? {}))) state.entries[v] = x; });
    drawPlay();
    state.board.ripple();
  } catch (error) { toast(error.message); }
}

// --- watch -----------------------------------------------------------------------------------------

function drawEmptyReplay() {
  state.board = new GameBoard($("arcade-board"), state.layout);
  const replay = new GameReplay(state.layout, { events: [] });
  state.board.paint(replay.assigned, replay.candidates);
  $("arcade-narration-text").textContent = "Pick an algorithm and press Solve.";
}

function paintReplay(animate = false) {
  const r = state.replay;
  state.board.paint(r.assigned, r.candidates, { animate });
  $("arcade-scrub").value = r.pos;
  $("arcade-scrub-label").textContent = `${r.pos.toLocaleString()} / ${r.events.length.toLocaleString()}`;
  $("arcade-stats").textContent = `${r.nodes.toLocaleString()} nodes · ${r.backtracks.toLocaleString()} backtracks · ${r.prunes.toLocaleString()} prunes`;
  state.tree?.at(r.pos);
  let lo = 0, hi = state.steps.length - 1, found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (state.steps[mid].event < r.pos) { found = mid; lo = mid + 1; } else hi = mid - 1;
  }
  const step = state.steps[found];
  $("arcade-narration-kind").textContent = step ? step.kind : "";
  $("arcade-narration-kind").dataset.kind = step?.kind ?? "";
  $("arcade-narration-text").textContent = step ? step.text : "Propagating the clues before the first assignment…";
}

function setPlaying(on) {
  $("arcade-play").textContent = on ? "⏸" : "▶";
  $("arcade-play").setAttribute("aria-label", on ? "Pause" : "Play");
}

async function watch() {
  state.player?.pause();
  $("arcade-solve").disabled = true;
  $("arcade-verdict").textContent = "Solving…";
  try {
    const body = await post(`/api/games/${state.game}/solve`, { puzzle: state.text, algorithm: state.algorithm, explain: true });
    state.replay = new GameReplay(body.layout, body);
    state.steps = body.explanation ?? [];
    state.board = new GameBoard($("arcade-board"), body.layout);
    state.tree = new SearchTree($("arcade-tree"));
    const names = body.layout.mode === "matrix" ? (v) => body.layout.rowLabels[v]
      : (v) => `r${body.layout.vars[v][0] + 1}c${body.layout.vars[v][1] + 1}`;
    state.tree.draw(body.events, names);
    state.player = new Player([state.replay], (batches) => {
      paintReplay(state.player.speed < 60);
      if (!batches) { setPlaying(false); if (state.replay.solved) state.board.ripple(); }
    });
    state.player.speed = Math.max(6, Math.min(4000, body.events.length / 12));
    $("arcade-scrub").max = body.events.length;
    const ms = body.stats.ms.toLocaleString(undefined, { maximumFractionDigits: 1 });
    $("arcade-verdict").textContent = { solved: `Solved in ${ms} ms`, unsat: "No solution", timeout: "Gave up at the time limit",
      wrong: "The network's grid breaks a constraint" }[body.status] + (body.truncated ? " · replay capped" : "");
    $("arcade-verdict").className = `verdict ${body.status === "solved" ? "good" : "bad"}`;
    paintReplay();
    setPlaying(true);
    state.player.play();
  } catch (error) {
    toast(error.message);
    $("arcade-verdict").textContent = error.message;
  } finally {
    $("arcade-solve").disabled = false;
  }
}

function transport(action) {
  const { player, replay } = state;
  if (!replay) return;
  if (action === "play") {
    if (player.playing) { player.pause(); setPlaying(false); } else {
      if (replay.done) replay.reset();
      setPlaying(true);
      player.play();
    }
    return;
  }
  player.pause();
  setPlaying(false);
  if (action === "start") replay.reset();
  if (action === "end") replay.seek(replay.events.length);
  if (action === "back") replay.seek(Math.max(0, replay.pos - 1));
  if (action === "forward" && !replay.done) replay.step();
  paintReplay();
}

// --- race ------------------------------------------------------------------------------------------

async function race() {
  state.race?.pause();
  const algorithms = [...$("arcade-race-picks").querySelectorAll("select")].map((s) => s.value);
  $("arcade-race-start").disabled = true;
  $("arcade-race-status").textContent = "Running every solver…";
  try {
    const body = await post(`/api/games/${state.game}/race`, { puzzle: state.text, algorithms });
    const entries = body.results.map((result) => {
      const card = document.createElement("article");
      card.className = "race-card";
      card.innerHTML = `<header><h3>${ALGO_LABELS[result.algorithm] ?? result.algorithm}</h3><span class="rank"></span></header>
        <div class="race-board"></div><p class="race-stats"><span class="nodes">0</span> nodes · <span class="backs">0</span> backtracks</p>`;
      return { card, result, board: new GameBoard(card.querySelector(".race-board"), body.layout),
        replay: new GameReplay(body.layout, result), place: 0 };
    });
    $("arcade-race").replaceChildren(...entries.map((e) => e.card));
    let finished = 0;
    state.race = new Player(entries.map((e) => e.replay), (batches) => {
      entries.forEach((e) => {
        e.board.paint(e.replay.assigned, e.replay.candidates);
        e.card.querySelector(".nodes").textContent = e.replay.nodes.toLocaleString();
        e.card.querySelector(".backs").textContent = e.replay.backtracks.toLocaleString();
        if (e.replay.done && !e.place) {
          e.place = ++finished;
          const ok = e.result.status === "solved" && !e.result.truncated;
          e.card.querySelector(".rank").textContent = ok ? `#${finished}` : e.result.status === "timeout" ? "timed out" : "cut off";
          e.card.classList.toggle("won", ok && finished === 1);
        }
      });
      if (!batches) $("arcade-race-status").textContent = "Race over: same puzzle, same event rate.";
    });
    state.race.speed = Number($("arcade-race-speed").value);
    state.race.play();
    $("arcade-race-status").textContent = "Same puzzle, same event rate.";
  } catch (error) {
    toast(error.message);
    $("arcade-race-status").textContent = error.message;
  } finally {
    $("arcade-race-start").disabled = false;
  }
}

// --- editor ----------------------------------------------------------------------------------------

async function checkEditor(use) {
  const text = $("arcade-editor-text").value;
  try {
    const body = await post(`/api/games/${state.game}/check`, { puzzle: text });
    $("arcade-editor-verdict").className = `verdict ${body.unique ? "good" : "bad"}`;
    $("arcade-editor-verdict").textContent = body.unique ? `Valid and unique · graded ${body.grade} · ${body.clues} clues`
      : body.solutions === 0 ? "Valid, but it has no solution" : "Valid, but it has more than one solution";
    new GameBoard($("arcade-board"), body.layout).paint(body.layout.domains.map((_, v) => body.layout.givens?.[v] ?? null), null);
    if (use) await loadText(text, "your puzzle");
  } catch (error) {
    $("arcade-editor-verdict").className = "verdict bad";
    $("arcade-editor-verdict").textContent = error.message;
  }
}

export function arcadeKeydown(event) {
  if (state.mode === "watch") {
    if (event.key === " ") { transport("play"); return true; }
    if (event.key === "ArrowLeft") { transport("back"); return true; }
    if (event.key === "ArrowRight") { transport("forward"); return true; }
    return false;
  }
  if (state.mode !== "play" || !state.layout || state.selected === null) return false;
  if (event.key === "Backspace" || event.key === "Delete" || event.key === "0" && !valueSet(state.layout).includes(0)) {
    enter(null);
    return true;
  }
  const value = Number(event.key);
  if (!Number.isNaN(value) && valueSet(state.layout).includes(value)) { enter(value); return true; }
  return false;
}

export async function showArcade() {
  if (state.games.length) return;
  try {
    state.games = await get("/api/games");
    chips($("arcade-games"), state.games.map((g) => [g.id, g.name]), "kakuro", (id) => pickGame(id).catch((e) => toast(e.message)));
    chips($("arcade-modes"), [["play", "Play"], ["watch", "Watch it think"], ["race", "Race"], ["editor", "Editor"]], "play", showMode);
    $("arcade-difficulty").innerHTML = GRADES.map((g) => `<option${g === "medium" ? " selected" : ""}>${g}</option>`).join("");
    await pickGame("kakuro");
  } catch (error) {
    toast(error.message);
  }
}

export function initArcade() {
  $("arcade-generate").addEventListener("click", generate);
  $("arcade-hint-btn").addEventListener("click", hint);
  $("arcade-apply").addEventListener("click", applyHint);
  $("arcade-check").addEventListener("click", check);
  $("arcade-reveal").addEventListener("click", reveal);
  $("arcade-restart").addEventListener("click", () => { state.entries = {}; drawPlay(); $("arcade-hint").textContent = ""; });
  $("arcade-erase").addEventListener("click", () => enter(null));
  $("arcade-solve").addEventListener("click", watch);
  $("arcade-play").addEventListener("click", () => transport("play"));
  $("arcade-start").addEventListener("click", () => transport("start"));
  $("arcade-back").addEventListener("click", () => transport("back"));
  $("arcade-forward").addEventListener("click", () => transport("forward"));
  $("arcade-end").addEventListener("click", () => transport("end"));
  $("arcade-scrub").addEventListener("input", (e) => {
    state.player?.pause();
    setPlaying(false);
    state.replay?.seek(Number(e.target.value));
    if (state.replay) paintReplay();
  });
  $("arcade-race-start").addEventListener("click", race);
  $("arcade-editor-check").addEventListener("click", () => checkEditor(false));
  $("arcade-editor-use").addEventListener("click", () => checkEditor(true));
  $("arcade-editor-example").addEventListener("click", () => { $("arcade-editor-text").value = describe()?.example || state.text; });
}
