"""Train the recurrent Sudoku GNN (support/neural.py) with PyTorch and export numpy weights.

Runs on Kaggle T4 GPUs (support/kaggle_job.py); locally only as a smoke test:
    python -m support.train_gnn --data puzzles.csv --minutes 1 --limit 2000 --out data/models/sudoku_gnn.npz
The CSV needs `puzzle` and `solution` columns (81 characters, "." or "0" for empty). PyTorch is not in
requirements.txt on purpose: the app only needs the exported .npz.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path

import numpy as np

from .neural import unit_matrices


def load(path, limit=None, exclude=()) -> tuple:
    """(puzzles, solutions) as int8 arrays of shape (N, 81); puzzles listed in `exclude` are skipped."""
    exclude = set(exclude)
    xs, ys = [], []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            p = row["puzzle"].replace(".", "0")
            if p in exclude:
                continue
            xs.append(np.frombuffer(p.encode(), np.uint8) - 48)
            ys.append(np.frombuffer(row["solution"].encode(), np.uint8) - 48)
            if limit and len(xs) >= limit:
                break
    return np.array(xs, dtype=np.int8), np.array(ys, dtype=np.int8)


def build_model(hidden: int, steps: int):
    import torch
    from torch import nn

    class GNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.steps = steps
            self.register_buffer("mats", torch.tensor(unit_matrices(9)))
            self.embed = nn.Linear(10, hidden)
            self.mlp1 = nn.Linear(5 * hidden, hidden)
            self.mlp2 = nn.Linear(hidden, hidden)
            self.ln = nn.LayerNorm(hidden)
            self.head = nn.Linear(hidden, 9)

        def forward(self, cells, steps=None):
            """cells (B, 81) ints -> list of logits (B, 81, 9), one per step (deep supervision)."""
            x = self.embed(nn.functional.one_hot(cells.long(), 10).float())
            h, outs = x, []
            for _ in range(steps or self.steps):
                messages = torch.einsum("kij,bjh->kbih", self.mats, h)
                z = torch.cat([h, messages[0], messages[1], messages[2], x], dim=-1)
                h = self.ln(h + self.mlp2(torch.relu(self.mlp1(z))))
                outs.append(self.head(h))
            return outs

    return GNN()


def export(net, path: Path) -> None:
    sd = {k: v.detach().float().cpu().numpy() for k, v in net.state_dict().items()}
    np.savez_compressed(path, embed_w=sd["embed.weight"], embed_b=sd["embed.bias"],
                        mlp1_w=sd["mlp1.weight"], mlp1_b=sd["mlp1.bias"], mlp2_w=sd["mlp2.weight"],
                        mlp2_b=sd["mlp2.bias"], ln_g=sd["ln.weight"], ln_b=sd["ln.bias"],
                        head_w=sd["head.weight"], head_b=sd["head.bias"], steps=np.array(net.steps))


def evaluate(net, xs, ys, device, batch=1024) -> dict:
    """Cell accuracy on empty cells and whole-puzzle accuracy of the last step's argmax."""
    import torch

    net.eval()
    right = total = solved = 0
    with torch.no_grad():
        for i in range(0, len(xs), batch):
            x = torch.tensor(xs[i:i + batch], device=device)
            y = torch.tensor(ys[i:i + batch], device=device).long() - 1
            pred = net(x)[-1].argmax(-1)
            empty = x == 0
            right += ((pred == y) & empty).sum().item()
            total += empty.sum().item()
            solved += ((pred == y) | ~empty).all(1).sum().item()
    net.train()
    return {"cell_acc": round(right / max(total, 1), 4), "puzzle_acc": round(solved / len(xs), 4)}


def train(xs, ys, out: Path, minutes: float, hidden=128, steps=24, batch=256, lr=2e-3, val=None, log=print) -> dict:
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(440)
    net = build_model(hidden, steps).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-4)
    scaler = torch.amp.GradScaler(enabled=device == "cuda")
    rng = np.random.default_rng(440)
    deadline = time.time() + minutes * 60
    start, step, history = time.time(), 0, []
    log(f"device={device} params={sum(p.numel() for p in net.parameters())} train={len(xs)}")
    while time.time() < deadline:
        frac = min(1.0, (time.time() - start) / (minutes * 60))
        for g in opt.param_groups:
            g["lr"] = lr * 0.5 * (1 + math.cos(math.pi * frac))  # cosine over the time budget
        idx = rng.integers(0, len(xs), batch)
        x = torch.tensor(xs[idx], device=device)
        y = torch.tensor(ys[idx], device=device).long() - 1
        with torch.autocast(device_type=device, enabled=device == "cuda"):
            outs = net(x)
            loss = sum(torch.nn.functional.cross_entropy(o.reshape(-1, 9), y.reshape(-1)) for o in outs) / len(outs)
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        scaler.step(opt)
        scaler.update()
        step += 1
        if step % 500 == 0:
            entry = {"step": step, "minutes": round((time.time() - start) / 60, 1), "loss": round(loss.item(), 4)}
            if val is not None:
                entry.update(evaluate(net, *val, device))
            history.append(entry)
            log(json.dumps(entry))
            export(net, out)  # keep the latest weights in case the run is cut off
    export(net, out)
    final = {"steps": step, **(evaluate(net, *val, device) if val is not None else {})}
    log(json.dumps({"final": final}))
    return {"final": final, "history": history}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", required=True, help="CSV with puzzle and solution columns")
    parser.add_argument("--out", default="data/models/sudoku_gnn.npz")
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--limit", type=int, help="max training rows")
    parser.add_argument("--val", type=int, default=5000, help="held-out rows for validation")
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--batch", type=int, default=256)
    parser.add_argument("--exclude", help="CSV whose puzzles stay out of training (the E7 test set)")
    args = parser.parse_args(argv)
    exclude = []
    if args.exclude:
        with open(args.exclude, newline="", encoding="utf-8") as f:
            exclude = [r["puzzle"].replace(".", "0") for r in csv.DictReader(f)]
    xs, ys = load(args.data, args.limit + args.val if args.limit else None, exclude)
    val = (xs[:args.val], ys[:args.val]) if args.val else None
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    report = train(xs[args.val:], ys[args.val:], out, args.minutes, args.hidden, args.steps, args.batch, val=val)
    out.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
