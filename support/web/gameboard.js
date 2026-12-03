// One board for every game, drawn from the `layout` JSON a game's Python module returns
// (support/games/*.py): grid mode (cells, clue cells, cages, < signs, nonogram clues) or matrix mode
// (Zebra: one row per value, one column per house). GameReplay is the generic trace replay.

const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const key = (r, c) => `${r},${c}`;

/** Every value any variable can take, sorted: bit i of a candidate mask stands for values[i]. */
export function valueSet(layout) {
  return [...new Set(layout.domains.flat())].sort((a, b) => a - b);
}

export class GameReplay {
  constructor(layout, result) {
    this.layout = layout;
    this.values = valueSet(layout);
    this.events = result.events;
    this.result = result;
    this.reset();
  }

  bit(value) { return 1 << this.values.indexOf(value); }

  reset() {
    const n = this.layout.domains.length;
    const givens = this.layout.givens ?? {};
    this.assigned = Array.from({ length: n }, (_, v) => (v in givens ? givens[v] : null));
    this.candidates = this.layout.domains.map((d) => d.reduce((m, v) => m | this.bit(v), 0));
    this.frames = [[]];
    this.pos = 0;
    this.nodes = this.backtracks = this.prunes = 0;
    this.solved = false;
  }

  get done() { return this.pos >= this.events.length; }

  step() {
    const event = this.events[this.pos++];
    const [kind, v, value] = event;
    if (kind === "A") {
      this.assigned[v] = value;
      this.frames.push([]);
      this.nodes++;
    } else if (kind === "P") {
      const bit = this.bit(value);
      if (this.candidates[v] & bit) {
        this.candidates[v] &= ~bit;
        this.frames.at(-1).push(v, bit);
      }
      this.prunes++;
    } else if (kind === "B") {
      const frame = this.frames.length > 1 ? this.frames.pop() : [];
      for (let i = 0; i < frame.length; i += 2) this.candidates[frame[i]] |= frame[i + 1];
      this.assigned[v] = null;
      this.backtracks++;
    } else if (kind === "S") {
      this.solved = true;
    }
    return event;
  }

  seek(pos) {
    if (pos < this.pos) this.reset();
    while (this.pos < pos && !this.done) this.step();
  }
}

export class GameBoard {
  constructor(root, layout, { onSelect = null, marks = true } = {}) {
    this.layout = layout;
    this.values = valueSet(layout);
    this.marks = marks;
    this.given = layout.givens ?? {};
    this.el = document.createElement("div");
    this.el.className = `gboard ${layout.mode} ${layout.style ?? ""}`;
    this.cells = [];
    if (layout.mode === "matrix") this.buildMatrix(); else this.buildGrid();
    if (onSelect) {
      this.el.tabIndex = 0;
      this.el.addEventListener("click", (e) => {
        const cell = e.target.closest("[data-var]");
        if (cell) onSelect(Number(cell.dataset.var), cell.dataset.col === undefined ? null : Number(cell.dataset.col));
      });
    }
    root.replaceChildren(this.el);
  }

  label(value) {
    return this.layout.labels?.[String(value)] ?? String(value);
  }

  buildGrid() {
    const L = this.layout;
    const clueRows = L.colClues ? Math.max(1, ...L.colClues.map((c) => c.length)) : 0;
    const clueCols = L.rowClues ? Math.max(1, ...L.rowClues.map((c) => c.length)) : 0;
    this.el.style.setProperty("--rows", L.rows + (clueRows ? 1 : 0));
    this.el.style.setProperty("--cols", L.cols + (clueCols ? 1 : 0));
    this.el.style.setProperty("--n", Math.max(L.rows + (clueRows ? 1 : 0), L.cols + (clueCols ? 1 : 0)));
    const varAt = new Map((L.vars ?? []).map(([r, c], v) => [key(r, c), v]));
    const blocks = new Set((L.blocks ?? []).map(([r, c]) => key(r, c)));
    const clues = new Map((L.clues ?? []).map((x) => [key(...x.cell), x]));
    const labels = new Map((L.regionLabels ?? []).map((x) => [key(...x.cell), x.text]));
    const region = (r, c) => L.regions?.[r * L.cols + c];
    if (clueRows) {
      if (clueCols) this.el.append(Object.assign(document.createElement("div"), { className: "gcell corner" }));
      for (let c = 0; c < L.cols; c++) {
        const el = document.createElement("div");
        el.className = "gcell clue-col";
        el.innerHTML = (L.colClues[c].length ? L.colClues[c] : [0]).map((n) => `<b>${n}</b>`).join("");
        this.el.append(el);
      }
    }
    for (let r = 0; r < L.rows; r++) {
      if (clueCols) {
        const el = document.createElement("div");
        el.className = "gcell clue-row";
        el.innerHTML = (L.rowClues[r].length ? L.rowClues[r] : [0]).map((n) => `<b>${n}</b>`).join("");
        this.el.append(el);
      }
      for (let c = 0; c < L.cols; c++) {
        const el = document.createElement("div");
        const k = key(r, c);
        el.className = "gcell";
        if (L.regions) {
          if (c + 1 < L.cols && region(r, c + 1) !== region(r, c)) el.classList.add("wall-right");
          if (r + 1 < L.rows && region(r + 1, c) !== region(r, c)) el.classList.add("wall-bottom");
        }
        if (varAt.has(k)) {
          const v = varAt.get(k);
          el.dataset.var = v;
          el.classList.toggle("given", v in this.given);
          el.innerHTML = `<span class="val"></span>`;
          this.cells[v] = el;
        } else if (clues.has(k)) {
          const { down, right } = clues.get(k);
          el.classList.add("block", "clue");
          el.innerHTML = `<i class="right">${right ?? ""}</i><i class="down">${down ?? ""}</i>`;
        } else if (blocks.has(k)) {
          el.classList.add("block");
        } else {
          el.classList.add("void");
        }
        if (labels.has(k)) el.insertAdjacentHTML("beforeend", `<em class="cage">${labels.get(k)}</em>`);
        this.el.append(el);
      }
    }
    for (const { a, b } of L.less ?? []) {
      // a < b between neighbours: the sign sits on the edge of the upper / left cell
      const [first, second] = a[0] < b[0] || a[1] < b[1] ? [a, b] : [b, a];
      const upper = this.cells[varAt.get(key(...first))];
      const smallerFirst = first === a;
      const sign = first[0] === second[0] ? (smallerFirst ? "<" : ">") : (smallerFirst ? "∧" : "∨");
      upper?.insertAdjacentHTML("beforeend", `<em class="sign ${first[0] === second[0] ? "h" : "v"}">${sign}</em>`);
    }
  }

  buildMatrix() {
    const L = this.layout;
    const table = document.createElement("table");
    const head = `<tr><th></th>${L.colLabels.map((x) => `<th scope="col">${x}</th>`).join("")}</tr>`;
    const starts = new Map((L.groups ?? []).map((g) => [g.start, g.name]));
    let body = "";
    L.rowLabels.forEach((label, v) => {
      if (starts.has(v)) body += `<tr class="group"><th colspan="${L.cols + 1}">${starts.get(v)}</th></tr>`;
      body += `<tr><th scope="row">${label}</th>${L.colLabels.map((_, h) =>
        `<td data-var="${v}" data-col="${h + 1}"></td>`).join("")}</tr>`;
    });
    table.innerHTML = `<thead>${head}</thead><tbody>${body}</tbody>`;
    this.el.append(table);
    this.rows = L.rowLabels.map((_, v) => [...table.querySelectorAll(`td[data-var="${v}"]`)]);
    this.cells = this.rows.map((row) => row[0].parentElement);
  }

  /** values[v]: assigned value or null; candidates[v]: bitmask over valueSet(layout). */
  paint(values, candidates, { animate = false, wrong = new Set() } = {}) {
    if (this.layout.mode === "matrix") return this.paintMatrix(values, candidates, wrong);
    values.forEach((value, v) => {
      const el = this.cells[v];
      if (!el) return;
      const span = el.querySelector(".val");
      const mask = candidates?.[v] ?? 0;
      const sig = value === null || value === undefined ? `m${mask}` : `v${value}`;
      el.classList.toggle("wrong", wrong.has(v));
      if (el.dataset.sig === sig) return;
      el.dataset.sig = sig;
      el.classList.toggle("filled", this.layout.style === "nonogram" && value === 1);
      el.classList.toggle("blank", this.layout.style === "nonogram" && value === 0);
      el.classList.toggle("solver", value !== null && value !== undefined && !(v in this.given));
      if (value !== null && value !== undefined) {
        span.textContent = this.layout.style === "nonogram" ? (value ? "" : "·") : this.label(value);
        if (animate && !calm()) span.animate([{ transform: "scale(.5)", opacity: 0 }, { transform: "scale(1)", opacity: 1 }], 160);
      } else if (this.marks && this.layout.style !== "nonogram" && mask) {
        span.innerHTML = `<span class="gmarks">${this.values.map((x, i) =>
          `<i>${mask & (1 << i) ? this.label(x) : ""}</i>`).join("")}</span>`;
      } else {
        span.textContent = "";
      }
    });
  }

  paintMatrix(values, candidates, wrong) {
    values.forEach((value, v) => {
      this.rows[v].forEach((td, h) => {
        const house = h + 1;
        const possible = candidates ? candidates[v] & (1 << this.values.indexOf(house)) : true;
        td.textContent = value === house ? "✓" : value !== null && value !== undefined ? "" : possible ? "" : "✗";
        td.className = value === house ? (wrong.has(v) ? "yes wrong" : "yes") : !possible ? "no" : "";
      });
    });
  }

  select(v) {
    this.selected = v;
    this.el.querySelectorAll(".selected").forEach((el) => el.classList.remove("selected"));
    if (v !== null && v !== undefined) this.cells[v]?.classList.add("selected");
  }

  mark(className, vars) {
    const set = new Set(vars);
    this.cells.forEach((el, v) => el?.classList.toggle(className, set.has(v)));
  }

  flash(v) {
    if (calm() || !this.cells[v]) return;
    this.cells[v].animate([{ background: "var(--rose-soft)" }, { background: "transparent" }], 260);
  }

  ripple() {
    if (calm()) return;
    this.cells.forEach((el, i) => el?.animate([{ background: "transparent" }, { background: "var(--emerald-soft)" },
      { background: "transparent" }], { duration: 650, delay: (i % 40) * 12 }));
  }
}
