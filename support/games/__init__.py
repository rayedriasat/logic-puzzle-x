"""Game registry: every puzzle family on the shared factor-graph engine (plan.md section 13).

The API, the arcade tab and experiment E6 only talk to `get(game_id)`. Minesweeper is not in the
registry: it is played by agents (support/games/minesweeper.py), not solved from a full clue set.
"""
from __future__ import annotations

from importlib import import_module

CSP_GAMES = ["sudoku", "kakuro", "kenken", "futoshiki", "nonogram", "zebra"]


def get(game_id: str):
    if game_id not in CSP_GAMES:
        raise KeyError(f"unknown game: {game_id}")
    return import_module(f"{__name__}.{game_id}").GAME


def catalog() -> list:
    return [get(g).describe() for g in CSP_GAMES]
