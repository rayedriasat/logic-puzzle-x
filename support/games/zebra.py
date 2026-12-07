"""Zebra (Einstein) puzzles <-> CSP: one variable per attribute value, its domain is the house it lives in.

Text format: "houses: N", then one line per attribute "name: value value ...", then one clue per line:
    same A B · not_same A B · next_to A B · right_of A B (A immediately right of B)
    left_of A B (A somewhere left of B) · at A K (A in house K)
Factors: AllDifferent per attribute (permutation: every house gets one value) and one factor per clue.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..csp import CSP, AllDifferent, Factor, NotEqual
from .base import Game, at_most, close_enough, deadline_after, minimize

RELATIONS = {
    "same": (lambda a, b: a == b, "{a} is in the same house as {b}."),
    "not_same": (lambda a, b: a != b, "{a} is not in the same house as {b}."),
    "next_to": (lambda a, b: abs(a - b) == 1, "{a} is next to {b}."),
    "right_of": (lambda a, b: a == b + 1, "{a} is directly to the right of {b}."),
    "left_of": (lambda a, b: a < b, "{a} is somewhere to the left of {b}."),
}
PHRASES = {"color": "the {v} house", "nationality": "the {v}", "drink": "the {v} drinker", "pet": "the {v} owner",
           "hobby": "the {v} fan", "food": "the {v} lover", "smoke": "the {v} smoker"}
THEMES = {
    "color": ["red", "green", "ivory", "yellow", "blue", "white"],
    "nationality": ["Englishman", "Spaniard", "Ukrainian", "Norwegian", "Japanese", "Bangladeshi"],
    "drink": ["coffee", "tea", "milk", "juice", "water", "lassi"],
    "pet": ["dog", "snail", "fox", "horse", "zebra", "cat"],
    "hobby": ["chess", "painting", "cricket", "music", "coding", "reading"],
    "food": ["biryani", "pizza", "sushi", "pasta", "tacos", "curry"],
}


@dataclass(frozen=True)
class Zebra:
    houses: int
    attributes: tuple  # (name, (values...))
    clues: tuple       # (kind, a, b): b is a value name, or a house number for "at"

    @property
    def values(self) -> list:
        return [v for _, values in self.attributes for v in values]

    def attribute_of(self, value: str) -> str:
        return next(name for name, values in self.attributes if value in values)


def sentence(model: Zebra, clue: tuple) -> str:
    kind, a, b = clue
    phrase = lambda v: PHRASES.get(model.attribute_of(v), "the {a} {v}").format(v=v, a=model.attribute_of(v))
    if kind == "at":
        text = f"{phrase(a)} is in house {b}."
    elif kind == "same" and model.attribute_of(b) == "color":
        text = f"{phrase(a)} lives in {phrase(b)}."
    else:
        text = RELATIONS[kind][1].format(a=phrase(a), b=phrase(b))
    return text[0].upper() + text[1:]


class ZebraGame(Game):
    id = "zebra"
    name = "Zebra puzzle"
    rules = "Every house has exactly one value of each attribute. Use the clues to place every value."
    sizes = (3, 4, 5)
    live_sizes = (3, 4, 5)

    def parse(self, text):
        houses, attributes, clues = None, [], []
        for raw in text.strip().splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            head, sep, rest = line.partition(":")
            if sep and head.strip() == "houses":
                houses = int(rest)
            elif sep and " " not in head.strip():
                attributes.append((head.strip(), tuple(rest.split())))
            else:
                words = line.replace("clue:", "").split()
                if len(words) != 3 or words[0] not in (*RELATIONS, "at"):
                    raise ValueError(f"bad clue: {line}")
                kind, a, b = words
                clues.append((kind, a, int(b) if kind == "at" else b))
        if not houses or not attributes:
            raise ValueError("a Zebra puzzle needs 'houses: N' and at least one attribute line")
        model = Zebra(houses, tuple(attributes), tuple(clues))
        names = model.values
        if len(set(names)) != len(names):
            raise ValueError("every value name must be unique across attributes")
        if any(len(values) != houses for _, values in attributes):
            raise ValueError(f"every attribute needs exactly {houses} values")
        for kind, a, b in clues:
            if a not in names or (kind != "at" and b not in names) or (kind == "at" and not 1 <= b <= houses):
                raise ValueError(f"clue refers to something unknown: {kind} {a} {b}")
        return model

    def to_csp(self, model):
        index = {v: i for i, v in enumerate(model.values)}
        factors = [AllDifferent([index[v] for v in values], name, permutation=True) for name, values in model.attributes]
        for clue in model.clues:
            kind, a, b = clue
            text = sentence(model, clue)
            if kind == "at":
                factors.append(Factor((index[a],), lambda x, k=b: x == k, text))
            elif kind == "not_same":
                factors.append(NotEqual(index[a], index[b], text))
            else:
                factors.append(Factor((index[a], index[b]), RELATIONS[kind][0], text))
        return CSP([range(1, model.houses + 1)] * len(index), factors, model.values)

    def say(self, csp, var, value):
        return f"{csp.names[var]} is in house {value}"

    def text(self, model):
        lines = [f"houses: {model.houses}"] + [f"{name}: {' '.join(values)}" for name, values in model.attributes]
        return "\n".join(lines + [f"{kind} {a} {b}" for kind, a, b in model.clues])

    def clue_count(self, model):
        return len(model.clues)

    def layout(self, model):
        groups, start = [], 0
        for name, values in model.attributes:
            groups.append({"name": name, "start": start, "end": start + len(values)})
            start += len(values)
        return {"mode": "matrix", "rows": len(model.values), "cols": model.houses, "rowLabels": model.values,
                "colLabels": [f"house {h}" for h in range(1, model.houses + 1)], "groups": groups,
                "domains": [list(range(1, model.houses + 1))] * len(model.values), "givens": {},
                "clueText": [sentence(model, c) for c in model.clues]}

    def generate(self, size, difficulty, rng, budget=30.0):
        """Random solution -> random true clues until unique -> drop clues while unique and in grade."""
        deadline = deadline_after(budget)
        count = min(size + 1, len(THEMES)) if size < 5 else 5
        best = None
        while time.perf_counter() < deadline:
            names = rng.sample(sorted(THEMES), count)
            attributes = tuple((n, tuple(rng.sample(THEMES[n], size))) for n in names)
            house = {v: h for _, values in attributes for h, v in enumerate(rng.sample(values, size), 1)}
            pool = _true_clues(house, size, rng, difficulty)
            clues = []
            for clue in pool:
                clues.append(clue)
                model = Zebra(size, attributes, tuple(clues))
                if len(clues) >= size and self.is_unique(model, timeout=10):
                    break
            else:
                continue
            clues = minimize(clues, lambda kept: self.is_unique(Zebra(size, attributes, tuple(kept)), timeout=10)
                             and at_most(self.grade(Zebra(size, attributes, tuple(kept))), difficulty), rng, deadline)
            model = Zebra(size, attributes, tuple(clues))
            if close_enough(self.grade(model), difficulty):
                return model
            best = best or model
        if best is None:
            raise RuntimeError("no unique Zebra puzzle found within the time budget")
        return best


def _true_clues(house: dict, size: int, rng, difficulty: str) -> list:
    """Many random clues that hold in the hidden solution; easy puzzles get more direct "at" clues."""
    values = sorted(house)
    weights = {"same": 4, "next_to": 2, "right_of": 2, "left_of": 1, "not_same": 1,
               "at": {"easy": 3, "medium": 2, "hard": 1, "extreme": 0.5}[difficulty]}
    kinds = list(weights)
    out = []
    for _ in range(400):
        kind = rng.choices(kinds, [weights[k] for k in kinds])[0]
        a = rng.choice(values)
        if kind == "at":
            out.append(("at", a, house[a]))
            continue
        options = [b for b in values if b != a and RELATIONS[kind][0](house[a], house[b])
                   and not (kind in ("same", "not_same") and _same_attribute(a, b, house))]
        if options:
            out.append((kind, a, rng.choice(options)))
    return list(dict.fromkeys(out))


def _same_attribute(a, b, house) -> bool:
    return any(a in vs and b in vs for vs in THEMES.values())


GAME = ZebraGame()
