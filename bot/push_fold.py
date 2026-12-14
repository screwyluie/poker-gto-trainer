"""Calling (or not) when facing a preflop all-in.

The old logic used one fixed, very tight range (about QQ+/AK) whatever the
stacks, so short-stack shoves were nearly always folded to. Here a bot works
it out the way a strong player would:

  1. Estimate the shover's range from their position and stack depth
     (standard push/fold widths), widened if they have been shoving a lot.
  2. Look up the bot hand's all-in equity against that range
     (bot/data/shove_equity.json, from tools/gen_shove_equity.py).
  3. Call when the equity beats the pot odds, with a safety margin for every
     player still to act behind (they could wake up with a big hand) and for
     anyone who has already called.
"""
from __future__ import annotations

import bisect
import json
import os
from functools import lru_cache

_DATA = os.path.join(os.path.dirname(__file__), "data", "shove_equity.json")

# Open-shove range widths (% of hands) by position and effective stack (bb).
# Roughly the chip-EV push/fold widths for a 6-handed table.
_STACK_BUCKETS = [8, 12, 17, 25, 40]          # upper bounds; above 40bb -> last column
_OPEN_SHOVE = {
    "early": [22, 15, 11, 8, 5, 4],
    "middle": [27, 18, 13, 10, 6, 4],
    "CO": [38, 25, 18, 14, 8, 4],
    "BTN": [50, 35, 27, 20, 12, 5],
    "SB": [65, 50, 42, 33, 20, 6],
}
_POS_GROUP = {"UTG": "early", "UTG+1": "early", "MP": "middle", "MP1": "middle", "MP2": "middle",
              "LJ": "middle", "HJ": "middle", "CO": "CO", "BTN": "BTN", "SB": "SB", "BTN/SB": "SB",
              "BB": "SB"}


@lru_cache(maxsize=1)
def _table():
    with open(_DATA) as f:
        return json.load(f)


def shove_width(position: str, eff_bb: float, reshove: bool = False,
                observed_pct: float | None = None) -> float:
    """Estimated % of hands the shover does this with."""
    col = bisect.bisect_left(_STACK_BUCKETS, eff_bb)
    width = _OPEN_SHOVE[_POS_GROUP.get(position, "middle")][col]
    if reshove:                       # shoving over someone's raise: a bit tighter
        width = max(4, width * 0.7)
    if observed_pct is not None:      # they've been shoving a lot: believe it
        width = max(width, observed_pct)
    return min(100.0, width)


def equity_vs_width(hand: str, width: float) -> float:
    """All-in equity of a hand class (e.g. 'AKs', '77', 'T9o') vs the top `width`% of hands."""
    t = _table()
    widths, eq = t["widths"], t["equity"].get(hand)
    if not eq:
        return 0.3
    if width <= widths[0]:
        return eq[0]
    if width >= widths[-1]:
        return eq[-1]
    i = bisect.bisect_left(widths, width)
    w0, w1 = widths[i - 1], widths[i]
    f = (width - w0) / (w1 - w0)
    return eq[i - 1] + f * (eq[i] - eq[i - 1])


def call_vs_shove(hand: str, pot: int, to_call: int, width: float,
                  players_behind: int = 0, callers: int = 0) -> dict[str, float]:
    """{"call": p, "fold": 1-p} for facing an all-in with `to_call` to put in."""
    if to_call <= 0:
        return {"call": 1.0, "fold": 0.0}
    need = to_call / (pot + to_call)
    eq = equity_vs_width(hand, width)
    # Others can still wake up behind us, and an earlier caller usually has a
    # good hand too: ask for a bit more equity in those spots.
    margin = 0.025 * players_behind + 0.06 * callers
    edge = eq - need - margin
    p_call = max(0.0, min(1.0, 0.5 + edge / 0.04))     # mixes only within ±2% of break-even
    return {"call": round(p_call, 3), "fold": round(1 - p_call, 3)}


class OpponentModel:
    """Counts how often each seat shoves preflop, shared by all the bots at a table."""

    PRIOR_HANDS = 8                   # how much evidence before we believe the counts

    def __init__(self):
        self.hands: dict[int, int] = {}
        self.shoves: dict[int, int] = {}

    def new_hand(self, seats):
        for s in seats:
            self.hands[s] = self.hands.get(s, 0) + 1

    def saw_preflop_shove(self, seat: int):
        self.shoves[seat] = self.shoves.get(seat, 0) + 1

    def shove_pct(self, seat: int, base: float) -> float | None:
        """Observed shove frequency (%), blended with `base` until there's enough data."""
        h = self.hands.get(seat, 0)
        if not h:
            return None
        k = self.PRIOR_HANDS
        return 100.0 * (self.shoves.get(seat, 0) + base / 100.0 * k) / (h + k)
