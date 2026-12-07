// Runs the solver's Python code (support/api.py) in the browser with Pyodide, so a static host
// like GitHub Pages can serve the whole app. Only the static build (python main.py site) uses it.
// Messages in: {id, method, url, body}. Messages out: {id, status, body} or {id, status: 0, error}.
// The "full" distribution, not npm/pyodide: the npm package has no package wheels, so numpy 404s there.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.7/full/pyodide.mjs";

const ROOT = "/home/pyodide/lpx";
// numpy is only needed by the neural network and the difficulty model, so it loads on first use.
const NEURAL = ["nmac", "nn"];
const needsNumpy = (url, { algorithm, algorithms } = {}) => url.startsWith("/api/neural") || url.startsWith("/api/difficulty")
  || NEURAL.includes(algorithm) || (algorithms ?? []).some((a) => NEURAL.includes(a));

let pyodide = null;
let numpyLoaded = false;

const ready = (async () => {
  pyodide = await loadPyodide();
  const bundle = await fetch(new URL("py.zip", self.location.href));
  if (!bundle.ok) throw new Error(`Could not load py.zip (${bundle.status})`);
  pyodide.unpackArchive(await bundle.arrayBuffer(), "zip", { extractDir: ROOT });
  pyodide.runPython(`import sys; sys.path.insert(0, "${ROOT}")`);
  return pyodide.pyimport("support.api");
})();

self.onmessage = async ({ data: { id, method, url, body } }) => {
  try {
    const api = await ready;
    if (url.startsWith("/api/import")) {
      // Pillow and matplotlib's fonts would add tens of megabytes to the page; the local app has them.
      self.postMessage({ id, status: 503, body: { detail: "Snap & Solve runs in the local app (python main.py)." } });
      return;
    }
    if (!numpyLoaded && needsNumpy(url, body ? JSON.parse(body) : undefined)) {
      await pyodide.loadPackage("numpy");  // logs, but does not throw, when the download fails
      if (!pyodide.loadedPackages.numpy) throw new Error("Could not download numpy for the neural network; reload to retry.");
      numpyLoaded = true;
    }
    const { status, body: out } = JSON.parse(api.handle(method, url, body ?? null));
    self.postMessage({ id, status, body: out });
  } catch (error) {
    self.postMessage({ id, status: 0, error: String(error?.message ?? error) });
  }
};
