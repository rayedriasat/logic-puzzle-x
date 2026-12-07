"""Snap & Solve: read a 9x9 Sudoku from a cropped screenshot (plan.md section 14.6).

Course link: Vol. 1, k-nearest neighbours. Cells are binarized with Otsu's threshold, empty cells are
found by ink density, and each digit is matched to templates rendered from several fonts (with small
shifts, scales and stroke changes) by k-NN on 20x20 pixel vectors. Needs only Pillow and numpy.
"""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIDE = 20         # template and feature size (pixels)
K = 3
INK_EMPTY = 0.02  # cells with less ink than this (after trimming the borders) are empty


def _otsu(gray: np.ndarray) -> float:
    hist = np.bincount(gray.ravel().astype(np.uint8), minlength=256).astype(float)
    total, sum_all = hist.sum(), (np.arange(256) * hist).sum()
    best, threshold, w0, sum0 = -1.0, 128.0, 0.0, 0.0
    for t in range(256):
        w0 += hist[t]
        if w0 == 0 or w0 == total:
            continue
        sum0 += t * hist[t]
        m0, m1 = sum0 / w0, (sum_all - sum0) / (total - w0)
        between = w0 * (total - w0) * (m0 - m1) ** 2
        if between > best:
            best, threshold = between, t
    return threshold


def _features(ink: np.ndarray) -> np.ndarray | None:
    """Crop to the ink, pad to a square, resize to SIDE x SIDE, normalize to unit length."""
    ys, xs = np.nonzero(ink)
    if len(ys) == 0:
        return None
    crop = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    side = max(h, w) + 4
    square = np.zeros((side, side), dtype=np.uint8)
    square[(side - h) // 2:(side - h) // 2 + h, (side - w) // 2:(side - w) // 2 + w] = crop * 255
    vec = np.asarray(Image.fromarray(square).resize((SIDE, SIDE), Image.BILINEAR), dtype=np.float32).ravel()
    return vec / (np.linalg.norm(vec) + 1e-6)


def _fonts() -> list:
    """TrueType fonts shipped with matplotlib (always installed) plus common system fonts if present."""
    import matplotlib
    found = sorted((Path(matplotlib.get_data_path()) / "fonts" / "ttf").glob("DejaVu*.ttf"))
    for name in ("arial.ttf", "arialbd.ttf", "calibri.ttf", "times.ttf", "verdana.ttf", "segoeui.ttf"):
        path = Path("C:/Windows/Fonts") / name
        if path.exists():
            found.append(path)
    return [p for p in found if not any(k in p.name for k in ("Oblique", "Italic", "Display"))]  # Display: no digits


@lru_cache(maxsize=1)
def templates() -> tuple:
    """(vectors, labels): digits 1-9 in every font at a few sizes, offsets and stroke widths."""
    vectors, labels = [], []
    for path in _fonts():
        for size in (28, 40):
            font = ImageFont.truetype(str(path), size)
            for digit in range(1, 10):
                for dx, dy in ((0, 0), (2, 1)):
                    img = Image.new("L", (64, 64), 0)
                    ImageDraw.Draw(img).text((14 + dx, 6 + dy), str(digit), fill=255, font=font)
                    for blur in (False, True):
                        im = img.filter(ImageFilter.MaxFilter(3)) if blur else img
                        vec = _features(np.asarray(im) > 127)
                        if vec is not None:
                            vectors.append(vec)
                            labels.append(digit)
    return np.array(vectors), np.array(labels)


def classify(vec: np.ndarray) -> tuple:
    """k-NN vote with cosine similarity: (digit, share of the k votes it got)."""
    vectors, labels = templates()
    nearest = np.argsort(-(vectors @ vec))[:K]
    votes = np.bincount(labels[nearest], minlength=10)
    digit = int(votes.argmax())
    return digit, float(votes[digit] / K)


def read_grid(data: bytes) -> dict:
    """Image bytes -> {"puzzle": 81 characters, "confidence": per cell}. Raises ValueError on a bad image."""
    try:
        image = Image.open(io.BytesIO(data)).convert("L")
    except Exception as error:  # Pillow raises several types for unreadable input
        raise ValueError("could not read the image") from error
    if min(image.size) < 90:
        raise ValueError("image is too small: crop it to the Sudoku grid, at least 90 pixels a side")
    gray = np.asarray(image, dtype=np.float32)
    dark = gray < _otsu(gray)
    if dark.mean() > 0.5:  # light digits on a dark background
        dark = ~dark
    rows, cols = np.nonzero(dark.mean(1) > 0.5)[0], np.nonzero(dark.mean(0) > 0.5)[0]
    top, bottom = (rows.min(), rows.max()) if len(rows) >= 2 else (0, dark.shape[0] - 1)
    left, right = (cols.min(), cols.max()) if len(cols) >= 2 else (0, dark.shape[1] - 1)
    grid = dark[top:bottom + 1, left:right + 1]
    h, w = grid.shape
    cells, confidence = [], []
    for r in range(9):
        for c in range(9):
            y0, y1 = int(r * h / 9), int((r + 1) * h / 9)
            x0, x1 = int(c * w / 9), int((c + 1) * w / 9)
            my, mx = (y1 - y0) // 6, (x1 - x0) // 6  # trim the grid lines
            ink = grid[y0 + my:y1 - my, x0 + mx:x1 - mx]
            vec = _features(ink) if ink.mean() > INK_EMPTY else None
            if vec is None:
                cells.append(".")
                confidence.append(1.0)
            else:
                digit, share = classify(vec)
                cells.append(str(digit))
                confidence.append(round(share, 2))
    return {"puzzle": "".join(cells), "confidence": confidence}


def render(puzzle: str, cell: int = 48, font_path=None) -> bytes:
    """PNG of a puzzle (used by the tests and the UI's example image)."""
    side = cell * 9
    img = Image.new("L", (side + 1, side + 1), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(font_path or _fonts()[0]), int(cell * 0.62))
    for i in range(10):
        width = 3 if i % 3 == 0 else 1
        draw.line([(i * cell, 0), (i * cell, side)], fill=0, width=width)
        draw.line([(0, i * cell), (side, i * cell)], fill=0, width=width)
    for i, ch in enumerate(puzzle):
        if ch not in ".0":
            r, c = divmod(i, 9)
            box = draw.textbbox((0, 0), ch, font=font)
            draw.text((c * cell + (cell - box[2] + box[0]) / 2 - box[0], r * cell + (cell - box[3] + box[1]) / 2 - box[1]),
                      ch, fill=0, font=font)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
