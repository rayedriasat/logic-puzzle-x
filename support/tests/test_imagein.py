"""Snap & Solve: reading a Sudoku from a screenshot (support/imagein.py)."""
import io

import pytest
from PIL import Image

from support.imagein import _fonts, _otsu, read_grid, render, templates

EULER = "..3.2.6..9..3.5..1..18.64....81.29..7.......8..67.82....26.95..8..2.3..9..5.1.3.."
INKALA = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."


def as_jpeg(png: bytes) -> bytes:
    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(out, "JPEG", quality=70)
    return out.getvalue()


@pytest.mark.parametrize("puzzle", [EULER, INKALA])
@pytest.mark.parametrize("cell", [32, 56])
def test_screenshots_round_trip(puzzle, cell):
    for font in _fonts()[:4]:
        assert read_grid(as_jpeg(render(puzzle, cell, font)))["puzzle"] == puzzle


def test_dark_mode_screenshots_are_inverted():
    png = render(EULER, 40)
    inverted = Image.eval(Image.open(io.BytesIO(png)), lambda x: 255 - x)
    out = io.BytesIO()
    inverted.save(out, "PNG")
    assert read_grid(out.getvalue())["puzzle"] == EULER


def test_templates_cover_every_digit():
    vectors, labels = templates()
    assert set(labels.tolist()) == set(range(1, 10))
    assert vectors.shape[1] == 400


def test_otsu_splits_two_levels():
    import numpy as np
    gray = np.array([10] * 50 + [240] * 50, dtype=np.float32)
    assert 10 <= _otsu(gray) < 240


def test_bad_images_are_value_errors():
    with pytest.raises(ValueError):
        read_grid(b"not an image")
    tiny = io.BytesIO()
    Image.new("L", (40, 40), 255).save(tiny, "PNG")
    with pytest.raises(ValueError):
        read_grid(tiny.getvalue())
