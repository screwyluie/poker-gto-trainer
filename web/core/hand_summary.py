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


# ---- your hand and what you're drawing to (the "Draws" training aid) ----------

_RANKS, _SUITS = "23456789TJQKA", "shdc"
_FULL_DECK = [r + s for r in _RANKS for s in _SUITS]
DRAW_NAME = ["Royal Flush", "Straight Flush", "Quads", "Full House", "Flush", "Straight", "Trips", "Two Pair",
             "Pair", "High Card"]
MIN_SHOW = 0.005         # don't list real long shots (under half a percent)
# hand families: within one, only the best hand a run-out makes counts (trips inside a
# full house isn't a second thing to hit); flushes, straights and paired hands are separate
FAMILIES = ({0, 1, 4}, {5}, {2, 3, 6, 7, 8})
_draw_cache: dict = {}


def _made(cards: list[str], hole: list[str]) -> set[int]:
    """Hand classes (ours, 0..9) these 5-7 cards contain that use at least one of
    your hole cards: a pair on the board isn't your pair."""
    ranks = Counter(c[0] for c in cards)
    hr = {c[0] for c in hole}
    out = set()
    # flush / straight flush
    for st in "shdc":
        suited = [c for c in cards if c[1] == st]
        if len(suited) >= 5 and any(c[1] == st for c in hole):
            out.add(4)
            sv = {_rv(c) for c in suited}
            hs = {_rv(c) for c in hole if c[1] == st}
            for top in range(12, 2, -1):
                run = set(range(top - 4, top + 1)) if top >= 4 else {12, 0, 1, 2, 3}
                if top == 3:
                    run = {12, 0, 1, 2, 3}
                if run <= sv and run & hs:
                    out.add(0 if top == 12 else 1)
                    break
    # straight
    rv = {_rv(c) for c in cards}
    hv = {_rv(c) for c in hole}
    for top in range(12, 2, -1):
        run = {12, 0, 1, 2, 3} if top == 3 else set(range(top - 4, top + 1))
        if run <= rv and run & hv:
            out.add(5)
            break
    # pairs, trips, quads, boats
    groups = {r: n for r, n in ranks.items() if n >= 2}
    mine = {r: n for r, n in groups.items() if r in hr}
    if any(n >= 4 for n in mine.values()):
        out.add(2)
    trips_mine = [r for r, n in mine.items() if n >= 3]
    trips_any = [r for r, n in groups.items() if n >= 3]
    if trips_mine:
        out.add(6)
    if mine:
        out.add(8)
        if len(groups) >= 2:
            out.add(7)
    # full house: trips plus another pair, with your card in one of them
    for t in trips_any:
        if any(r != t for r in groups) and (t in hr or any(r != t and r in hr for r in groups)):
            out.add(3)
    # one hand per family: trips inside a full house isn't a second thing to hit
    keep = set()
    for fam in FAMILIES:
        got = out & fam
        if got:
            keep.add(min(got))
    return keep


def hand_and_draws(hole: list[str], board: list[str]) -> dict | None:
    """Your best hand now and the better hands still possible by the river.

    {"hand", "cat", "board_plays", "draws": [{"cat", "name", "pct", "backdoor"}]}
    Draws are whole hand types, not cards: a flush draw shows as "Flush 35%". Chances
    are for making that hand by the river; "backdoor" means it needs both cards.
    """
    if not hole or len(hole) != 2:
        return None
    key = (tuple(hole), tuple(board))
    if key in _draw_cache:
        return _draw_cache[key]
    now = best_hand(hole, board)
    # the made part is all board cards (a pair on the board with your kicker still counts)
    board_plays = len(board) >= 3 and now["cat"] < 9 and now["cat"] not in _made(list(hole) + list(board), hole)
    out = {"hand": now["name"], "cat": now["cat"], "board_plays": board_plays, "draws": []}
    to_come = 5 - len(board)
    if len(board) >= 3 and to_come > 0:
        seen = set(hole) | set(board)
        deck = [c for c in _FULL_DECK if c not in seen]
        base = list(hole) + list(board)
        cur = now["cat"]
        # chance to make at least each better hand by the river, using your cards:
        # "Pair 24%" counts every run-out where you pair up, including the ones that
        # give you two pair or trips (the rule-of-4 number players expect)
        def tally(cards_list):
            c = Counter()
            for extra in cards_list:
                c.update(_made(base + list(extra), hole))
            return c
        next_hits = tally((c,) for c in deck)
        if to_come == 1:
            hits, total = next_hits, len(deck)
        else:
            pairs = list(combinations(deck, 2))
            hits, total = tally(pairs), len(pairs)
        def at_least(counter, cat):
            fam = next(f for f in FAMILIES if cat in f)
            return sum(counter[k] for k in fam if k <= cat)
        # weakest first: Pair, Two Pair, Trips, Straight, Flush...
        for cat in sorted((k for fam in FAMILIES for k in fam if k < cur), reverse=True):
            pct = at_least(hits, cat) / total
            if pct < MIN_SHOW or not hits.get(cat):     # never ends as just this hand: skip
                continue
            out["draws"].append({"cat": cat, "name": DRAW_NAME[cat], "pct": round(pct * 100, 1),
                                 "backdoor": to_come == 2 and not at_least(next_hits, cat)})
    if len(_draw_cache) > 512:
        _draw_cache.clear()
    _draw_cache[key] = out
    return out
