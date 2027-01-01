"""Best five-card hand for each player at the end of a hand, in plain words.

Works on card strings like "Ah", "Td". With fewer than three board cards (the
hand ended before the flop) only pairs and high cards are possible, so those are
described from the cards there are.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from treys import Card, Evaluator

_ev = Evaluator()

RANK_ORDER = "23456789TJQKA"
RANK_WORD = {"2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six", "7": "Seven", "8": "Eight",
             "9": "Nine", "T": "Ten", "J": "Jack", "Q": "Queen", "K": "King", "A": "Ace"}
RANK_PLURAL = {**{r: w + "s" for r, w in RANK_WORD.items()}, "6": "Sixes"}

# our own 0..9 class, best first, so the browser can sort and colour
CATEGORY = ["Royal Flush", "Straight Flush", "Four of a Kind", "Full House", "Flush", "Straight",
            "Three of a Kind", "Two Pair", "One Pair", "High Card"]


def _rv(c: str) -> int:
    return RANK_ORDER.index(c[0])


def _straight_high(ranks: list[int]) -> int | None:
    """Highest card of a 5-card straight in these ranks (ace-low counts: five high)."""
    s = sorted(set(ranks))
    if len(s) != 5:
        return None
    if s[-1] - s[0] == 4:
        return s[-1]
    if s == [0, 1, 2, 3, 12]:
        return 3
    return None


def _describe(cards: list[str]) -> tuple[int, str]:
    """(category index, description) for up to five cards."""
    ranks = [_rv(c) for c in cards]
    counts = Counter(ranks)
    groups = sorted(counts.items(), key=lambda kv: (-kv[1], -kv[0]))
    flush = len(cards) == 5 and len({c[1] for c in cards}) == 1
    high = _straight_high(ranks) if len(cards) == 5 else None
    W = lambda r: RANK_WORD[RANK_ORDER[r]]
    P = lambda r: RANK_PLURAL[RANK_ORDER[r]]
    if flush and high is not None:
        if high == 12:
            return 0, "Royal Flush"
        return 1, f"Straight Flush, {W(high)} high"
    if groups[0][1] == 4:
        return 2, f"Four {P(groups[0][0])}"
    if groups[0][1] == 3 and len(groups) > 1 and groups[1][1] >= 2:
        return 3, f"Full House, {P(groups[0][0])} full of {P(groups[1][0])}"
    if flush:
        return 4, f"Flush, {W(max(ranks))} high"
    if high is not None:
        return 5, f"Straight, {W(high)} high"
    if groups[0][1] == 3:
        return 6, f"Three {P(groups[0][0])}"
    if groups[0][1] == 2 and len(groups) > 1 and groups[1][1] == 2:
        return 7, f"Two Pair, {P(groups[0][0])} and {P(groups[1][0])}"
    if groups[0][1] == 2:
        return 8, f"Pair of {P(groups[0][0])}"
    return 9, f"High Card, {W(max(ranks))}"


def _order(cards: list[str]) -> list[str]:
    """Best five in reading order: the made part first (trips before the pair), then kickers."""
    counts = Counter(_rv(c) for c in cards)
    out = sorted(cards, key=lambda c: (-counts[_rv(c)], -_rv(c)))
    if len(cards) == 5 and sorted(_rv(c) for c in cards) == [0, 1, 2, 3, 12]:
        out = out[1:] + out[:1]            # the wheel reads 5-4-3-2-A
    return out


def best_hand(hole: list[str], board: list[str]) -> dict:
    """{"cat", "name", "cards" (best five, or fewer before the flop), "score" (lower is better)}."""
    allc = list(hole) + list(board)
    if len(allc) < 5:
        # before the flop: only a pair or high card; score so pairs beat high cards,
        # then by rank, then kicker
        cat, name = _describe(allc)
        cards = _order(allc)
        ranks = sorted((_rv(c) for c in allc), reverse=True)
        score = (10000 if cat == 9 else 5000) - sum(r * 13 ** (3 - i) for i, r in enumerate(ranks[:4])) // 10
        return {"cat": cat, "name": name, "cards": cards, "score": score}
    best, best_five = None, None
    for five in combinations(allc, 5):
        s = _ev.evaluate([Card.new(c) for c in five[:3]], [Card.new(c) for c in five[3:]])
        if best is None or s < best:
            best, best_five = s, list(five)
    cat, name = _describe(best_five)
    return {"cat": cat, "name": name, "cards": _order(best_five), "score": best}


def summarize(players: list[dict], board: list[str]) -> list[dict]:
    """players: [{"seat", "name", "cards", "folded", "won"}] -> best hands, strongest first.

    "best" marks whoever holds the strongest hand on this board (ties share it).
    """
    out = []
    for p in players:
        if not p.get("cards"):
            continue
        h = best_hand(p["cards"], board)
        out.append({"seat": p["seat"], "name": p["name"], "hole": p["cards"], "folded": bool(p.get("folded")),
                    "won": p.get("won", 0), "hand": h["name"], "cat": h["cat"], "cards": h["cards"],
                    "score": h["score"]})
    out.sort(key=lambda h: h["score"])
    if out:
        top = out[0]["score"]
        for h in out:
            h["best"] = h["score"] == top
    return out
