// Minesweeper tab: play yourself or let an agent play. The board lives in the browser; the server
// only answers "given what is revealed, how likely is each hidden cell to be a mine?" (/api/minesweeper/analyze).
import { post, toast } from "./api.js";

const $ = (id) => document.getElementById(id);
const BOARDS = { beginner: [9, 9, 10], intermediate: [16, 16, 40] };
const game = { rows: 9, cols: 9, count: 10, mines: new Set(), revealed: new Map(), flags: new Set(), over: false,
  probs: null, seed: 1, auto: null, guesses: 0 };

function rng(seed) {  // mulberry32: a seeded random generator, so a game can be replayed
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function neighbors(cell) {
  const r = Math.floor(cell / game.cols), c = cell % game.cols, out = [];
  for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
    const rr = r + dr, cc = c + dc;
    if ((dr || dc) && rr >= 0 && cc >= 0 && rr < game.rows && cc < game.cols) out.push(rr * game.cols + cc);
  }
  return out;
}

function placeMines(first) {
  const random = rng(game.seed);
  const safe = new Set([first, ...neighbors(first)]);
  const cells = [...Array(game.rows * game.cols).keys()].filter((c) => !safe.has(c));
  for (let i = cells.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [cells[i], cells[j]] = [cells[j], cells[i]];
  }
  game.mines = new Set(cells.slice(0, game.count));
}

function open(cell) {
  if (game.over || game.revealed.has(cell) || game.flags.has(cell)) return;
  if (!game.mines.size) placeMines(cell);
  if (game.mines.has(cell)) {
    game.over = "lost";
    game.boom = cell;
    return;
  }
  const stack = [cell];
  while (stack.length) {
    const c = stack.pop();
    if (game.revealed.has(c)) continue;
    const n = neighbors(c).filter((x) => game.mines.has(x)).length;
    game.revealed.set(c, n);
    game.flags.delete(c);
    if (n === 0) stack.push(...neighbors(c).filter((x) => !game.revealed.has(x)));
  }
  if (game.revealed.size === game.rows * game.cols - game.count) game.over = "won";
}

function draw() {
  const root = $("mines-board");
  root.style.setProperty("--cols", game.cols);
  if (root.children.length !== game.rows * game.cols) {
    root.replaceChildren(...[...Array(game.rows * game.cols).keys()].map((i) => {
      const b = document.createElement("button");
      b.dataset.cell = i;
      b.setAttribute("aria-label", `row ${Math.floor(i / game.cols) + 1}, column ${(i % game.cols) + 1}`);
      return b;
    }));
  }
  [...root.children].forEach((b, i) => {
    const n = game.revealed.get(i);
    const p = game.probs?.[i];
    b.className = n !== undefined ? `open n${n}` : game.flags.has(i) ? "flag" : "hidden";
    b.textContent = n ? n : n === 0 ? "" : game.flags.has(i) ? "⚑" : "";
    b.style.background = "";
    if (n === undefined && game.over && game.mines.has(i)) {
      b.className = i === game.boom ? "mine boom" : "mine";
      b.textContent = "✹";
    } else if (n === undefined && p !== undefined && p !== null && !game.flags.has(i)) {
      b.style.background = `color-mix(in srgb, ${p === 0 ? "var(--emerald)" : "var(--rose)"} ${p === 0 ? 45 : Math.round(15 + p * 70)}%, transparent)`;
      b.textContent = p === 0 ? "" : p === 1 ? "⚑" : `${Math.round(p * 100)}`;
      b.title = `mine probability ${(p * 100).toFixed(1)}%`;
    }
  });
  const left = game.count - game.flags.size;
  $("mines-status").textContent = game.over === "won" ? `Won ✓ with ${game.guesses} guess${game.guesses === 1 ? "" : "es"}`
    : game.over === "lost" ? "Boom ✗: that was a mine" : `${left} mines left · ${game.revealed.size} cells open`;
  $("mines-status").className = `verdict ${game.over === "won" ? "good" : game.over === "lost" ? "bad" : "idle"}`;
}

function newGame() {
  clearInterval(game.auto);
  const [rows, cols, count] = BOARDS[$("mines-size").value];
  Object.assign(game, { rows, cols, count, mines: new Set(), revealed: new Map(), flags: new Set(), over: false,
    probs: null, seed: Math.floor(Math.random() * 1e9), guesses: 0, boom: null });
  $("mines-board").replaceChildren();
  $("mines-why").textContent = "";
  draw();
}

async function analyze() {
  if (!game.revealed.size) return { probs: {}, safe: [], mines: [] };
  const revealed = Object.fromEntries(game.revealed);
  return post("/api/minesweeper/analyze", { rows: game.rows, cols: game.cols, mines: game.count, revealed });
}

async function showProbabilities() {
  try {
    const info = await analyze();
    game.probs = info.probs;
    draw();
    $("mines-why").textContent = info.safe.length ? `${info.safe.length} cell(s) are safe in every layout (green); ${info.mines.length} are certain mines.`
      : "No cell is certain: numbers are each hidden cell's exact mine probability in %.";
  } catch (error) { toast(error.message); }
}

async function agentMove() {
  if (game.over) return false;
  const agent = $("mines-agent").value;
  const hidden = [...Array(game.rows * game.cols).keys()].filter((c) => !game.revealed.has(c));
  let cell, why;
  if (!game.revealed.size) {
    cell = Math.floor(game.rows / 2) * game.cols + Math.floor(game.cols / 2);
    why = "First click: the board is built so it is always safe.";
  } else if (agent === "random") {
    cell = hidden[Math.floor(Math.random() * hidden.length)];
    why = "Random agent: any hidden cell.";
    game.guesses++;
  } else {
    const info = await analyze();
    info.mines.forEach((m) => game.flags.add(m));
    game.probs = agent === "probabilistic" ? info.probs : null;
    const options = hidden.filter((c) => !info.mines.includes(c));
    if (info.safe.length) {
      cell = info.safe[0];
      why = `Safe in every layout that fits the numbers (${info.safe.length} such cell${info.safe.length > 1 ? "s" : ""}).`;
    } else if (agent === "rule") {
      cell = options[Math.floor(Math.random() * options.length)];
      why = "Rule agent: no certain cell, so it guesses at random.";
      game.guesses++;
    } else {
      const best = Math.min(...options.map((c) => info.probs[c] ?? 1));
      cell = options.find((c) => (info.probs[c] ?? 1) === best);
      why = `No certain cell: it opens the lowest mine probability, ${(best * 100).toFixed(1)}%.`;
      game.guesses++;
    }
  }
  open(cell);
  if (game.over) game.probs = null;
  $("mines-why").textContent = why;
  draw();
  return !game.over;
}

function autoplay() {
  clearInterval(game.auto);
  let busy = false;
  game.auto = setInterval(async () => {
    if (busy) return;
    busy = true;
    try {
      if (!(await agentMove())) clearInterval(game.auto);
    } catch (error) {
      clearInterval(game.auto);
      toast(error.message);
    }
    busy = false;
  }, 260);
}

export function showMines() {
  if (!$("mines-board").children.length) newGame();
}

export function initMines() {
  $("mines-new").addEventListener("click", newGame);
  $("mines-size").addEventListener("change", newGame);
  $("mines-probs").addEventListener("click", showProbabilities);
  $("mines-step").addEventListener("click", () => agentMove().catch((e) => toast(e.message)));
  $("mines-auto").addEventListener("click", autoplay);
  $("mines-board").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    clearInterval(game.auto);
    open(Number(b.dataset.cell));
    game.probs = null;
    draw();
  });
  $("mines-board").addEventListener("contextmenu", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    e.preventDefault();
    const cell = Number(b.dataset.cell);
    if (!game.revealed.has(cell) && !game.over) game.flags[game.flags.has(cell) ? "delete" : "add"](cell);
    draw();
  });
}
