// Search tree of a solver trace, like the DFS figures in class: one node per assignment ("A"),
// children are the assignments tried below it, a "B" closes a node as a dead end, "S" marks the path
// to the solution. Drawn once as SVG; during replay only a cursor moves (cheap at any speed).
const NS = "http://www.w3.org/2000/svg";
const CAP = 3000; // nodes drawn; deeper searches show their first CAP nodes

export function buildTree(events) {
  const nodes = [{ parent: -1, depth: 0, children: [], event: -1, status: "root" }];
  const stack = [0];
  let truncated = false;
  events.forEach((event, i) => {
    const [kind, v, value] = event;
    if (kind === "A") {
      if (nodes.length >= CAP) { truncated = true; stack.push(-1); return; }
      const parent = stack.at(-1) === -1 ? 0 : stack.at(-1);
      const id = nodes.length;
      nodes.push({ parent, depth: nodes[parent].depth + 1, children: [], event: i, v, value, status: "open" });
      nodes[parent].children.push(id);
      stack.push(id);
    } else if (kind === "B" && stack.length > 1) {
      const id = stack.pop();
      if (id > 0) nodes[id].status = "dead";
    } else if (kind === "S") {
      stack.forEach((id) => { if (id > 0) nodes[id].status = "solution"; });
    }
  });
  return { nodes, truncated };
}

function place(nodes) {
  let next = 0;
  const visit = (id) => {
    const node = nodes[id];
    if (!node.children.length) { node.x = next++; return; }
    node.children.forEach(visit);
    node.x = (nodes[node.children[0]].x + nodes[node.children.at(-1)].x) / 2;
  };
  visit(0);
  return Math.max(1, next);
}

export class SearchTree {
  constructor(root) {
    this.root = root;
  }

  draw(events, name = (v) => `X${v}`) {
    const { nodes, truncated } = buildTree(events);
    this.nodes = nodes;
    const width = place(nodes);
    const depth = Math.max(1, ...nodes.map((n) => n.depth));
    const sx = (x) => 8 + (x / Math.max(1, width - 1)) * 284;
    const sy = (d) => 8 + (d / depth) * 184;
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 300 200");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Search tree: ${nodes.length - 1} nodes, depth ${depth}`);
    const lines = nodes.slice(1).map((n) => {
      const p = nodes[n.parent];
      return `<line x1="${sx(p.x)}" y1="${sy(p.depth)}" x2="${sx(n.x)}" y2="${sy(n.depth)}" class="t-${n.status}"/>`;
    }).join("");
    const r = nodes.length > 600 ? 0.9 : nodes.length > 150 ? 1.6 : 2.6;
    const dots = nodes.slice(1).map((n) =>
      `<circle cx="${sx(n.x)}" cy="${sy(n.depth)}" r="${r}" class="t-${n.status}"><title>${name(n.v)} = ${n.value}</title></circle>`).join("");
    svg.innerHTML = `<g>${lines}${dots}</g><circle class="t-cursor" r="${r + 2.4}" cx="-10" cy="-10"/>`;
    this.cursor = svg.querySelector(".t-cursor");
    this.sx = sx;
    this.sy = sy;
    this.byEvent = nodes.slice(1).map((n, i) => [n.event, i + 1]);
    const dead = nodes.filter((n) => n.status === "dead").length;
    const caption = document.createElement("p");
    caption.className = "caption";
    caption.textContent = `${nodes.length - 1} nodes · depth ${depth} · ${dead} dead ends${truncated ? ` · first ${CAP} nodes shown` : ""}`;
    this.root.replaceChildren(svg, caption);
  }

  /** Move the cursor to the latest assignment at or before replay position `pos`. */
  at(pos) {
    if (!this.byEvent?.length) return;
    let lo = 0, hi = this.byEvent.length - 1, found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (this.byEvent[mid][0] < pos) { found = mid; lo = mid + 1; } else hi = mid - 1;
    }
    const node = found < 0 ? null : this.nodes[this.byEvent[found][1]];
    this.cursor.setAttribute("cx", node ? this.sx(node.x) : -10);
    this.cursor.setAttribute("cy", node ? this.sy(node.depth) : -10);
  }
}
