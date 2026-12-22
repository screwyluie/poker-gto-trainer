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
import math
import json
import os
from functools import lru_cache

_DATA = os.path.join(os.path.dirname(__file__), "data", "shove_equity.json")

# Open-shove range widths (% of hands) by position and effective stack (bb).
# Roughly the chip-EV push/fold widths for a 6-handed table.
_STACK_BUCKETS = [5, 8, 12, 17, 25, 40]       # upper bounds; above 40bb -> last column
_OPEN_SHOVE = {
    # A bit tighter than chip-EV push charts: busting ends the game, so the
    # marginal shoves aren't worth it (heads-up stays wide, see below)
    "early": [25, 18, 12, 9, 8, 5, 4],
    "middle": [30, 22, 15, 11, 10, 6, 4],
    "CO": [40, 30, 20, 15, 14, 8, 4],
    "BTN": [52, 40, 28, 22, 20, 12, 5],
    "SB": [65, 52, 40, 33, 30, 20, 6],
}
# Heads-up the button (= small blind) shoves far wider: roughly the Nash push range
_HU_STACK_BUCKETS = [3, 5, 8, 12, 17, 25, 40]
_HU_SHOVE = [100, 92, 80, 64, 52, 42, 28, 10]
_POS_GROUP = {"UTG": "early", "UTG+1": "early", "MP": "middle", "MP1": "middle", "MP2": "middle",
              "LJ": "middle", "HJ": "middle", "CO": "CO", "BTN": "BTN", "SB": "SB", "BTN/SB": "SB",
              "BB": "SB"}


@lru_cache(maxsize=1)
def _table():
    with open(_DATA) as f:
        return json.load(f)


def shove_width(position: str, eff_bb: float, reshove: bool = False,
                observed_pct: float | None = None, players: int = 6) -> float:
    """Estimated % of hands the shover does this with (`players` = dealt in)."""
    if players == 2 and position != "BB":
        width = _HU_SHOVE[bisect.bisect_left(_HU_STACK_BUCKETS, eff_bb)]
    else:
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


# ---------------------------------------------------------------- short stacks
# At 100bb the bots play from their preflop charts. Once the effective stack gets
# short, min-raising and flat-calling just bleed chips, so they switch to the
# standard short-stack game:
#   * first in with <= OPEN_SHOVE_BB: shove the top N% of hands for the position
#     and stack depth (push/fold), otherwise fold
#   * first in with up to RESHOVE_BB: raise small (2bb) with the playing range;
#     up to ALLIN_FIRST_IN_BB the very strongest part shoves instead (less of
#     it the deeper the stack), above that nothing shoves first in
#   * facing a single open with <= RESHOVE_BB: whichever of fold / call /
#     re-shove wins the most chips (fold equity + equity when called for the
#     shove, equity at the price for the call); the best hands prefer the shove
# Facing an all-in is handled by call_vs_shove above.

OPEN_SHOVE_BB = 8
ALLIN_FIRST_IN_BB = 12
RESHOVE_BB = 20
SMALL_RAISE_BB = 2
PREMIUM_PCT = 8          # top 8% of hands (TT+, AJ+, ...) prefer the all-in


@lru_cache(maxsize=1)
def _rank_pct():
    """hand class -> (start%, end%) of its slice of all 1326 combos, strongest first."""
    out, cum = {}, 0.0
    for h in _table()["order"]:
        n = 6 if len(h) == 2 else 4 if h[2] == "s" else 12
        out[h] = (cum, cum + 100 * n / 1326)
        cum += 100 * n / 1326
    return out


def in_top(hand: str, width: float) -> float:
    """How much of this hand class falls inside the top `width`% (0..1)."""
    lo, hi = _rank_pct().get(hand, (100.0, 100.0))
    if width >= hi:
        return 1.0
    if width <= lo:
        return 0.0
    return (width - lo) / (hi - lo)


def open_shove_advice(hand: str, position: str, eff_bb: float, players: int = 6) -> dict | None:
    """First in with a short stack: {"all_in", "raise" (2bb), "fold"} probabilities.

    None above RESHOVE_BB (the normal charts take over).
    """
    if eff_bb > RESHOVE_BB:
        return None
    width = shove_width(position, eff_bb, players=players)
    p_in = in_top(hand, width)
    if eff_bb <= OPEN_SHOVE_BB:
        return {"all_in": round(p_in, 3), "raise": 0.0, "fold": round(1 - p_in, 3)}
    # 8-12bb: the strongest 30% of the range (at 8bb) down to none (at 12bb) shoves;
    # everything else in the range raises small
    share = max(0.0, 0.3 * (ALLIN_FIRST_IN_BB - eff_bb) / (ALLIN_FIRST_IN_BB - OPEN_SHOVE_BB))
    p_shove = in_top(hand, width * share) if share else 0.0
    return {"all_in": round(p_shove, 3), "raise": round(p_in - p_shove, 3), "fold": round(1 - p_in, 3)}


HU_OPEN_WIDTH = 80.0     # heads-up the button opens most hands


@lru_cache(maxsize=32)
def open_width(position: str, players: int = 6) -> float:
    """% of hands the bots open-raise from a position (their own chart)."""
    if players == 2:
        return HU_OPEN_WIDTH
    from bot.preflop_ranges import OPEN
    chart = OPEN.get(position, OPEN["MP"])
    n = lambda h: 6 if len(h) == 2 else 4 if h[2] == "s" else 12
    return 100 * sum(v[0] * n(h) for h, v in chart.items()) / 1326


def reshove_advice(hand: str, opener_pos: str, pot: int, add: int, opener_add: int,
                   bb: int, behind: int = 0, callers: int = 0, players: int = 6,
                   can_bust: bool = True, to_call: int = 0) -> dict:
    """{"all_in": p, "fold": 1-p} facing one open raise with a short stack.

    pot: chips in the middle now; add: chips we'd put in by shoving;
    opener_add: chips the opener needs to call it.
    """
    wo = open_width(opener_pos, players)
    # How much of their range the opener calls with depends on their price:
    # needing ~45% equity they call about half, needing ~25% nearly everything.
    # Anyone behind can wake up, and a caller has to fold too.
    need = opener_add / max(1, pot + add + opener_add)
    call_frac = max(0.35, min(0.95, 1.6 - 2.5 * need))
    wc = max(3.0, wo * call_frac)
    fold_eq = (1 - call_frac) * (0.95 ** behind) * (0.5 ** callers)
    eq = equity_vs_width(hand, wc)
    ev = fold_eq * pot + (1 - fold_eq) * (eq * (pot + add + opener_add) - add)
    # Busting ends the game, so marginal stack-off spots aren't worth it: ask for
    # a small edge before risking the stack. Not when we cover the opener.
    if can_bust:
        ev -= 0.3 * bb + 0.02 * add
    evs = {"fold": 0.0, "all_in": ev}
    if 0 < to_call < add:
        # Calling: equity vs the whole opening range at this price, discounted
        # because we won't always get to realize it (out of position, players
        # still to act behind who can squeeze)
        # (weak hands realize much less of their equity than strong ones).
        eq_call = equity_vs_width(hand, wo)
        realize = max(0.5, min(0.95, 0.55 + 0.8 * (eq_call - 0.3))) * (0.9 ** behind) * (0.8 ** callers)
        evs["call"] = realize * eq_call * (pot + to_call) - to_call
    if ev > 0 and _rank_pct().get(hand, (100, 100))[1] <= PREMIUM_PCT:
        evs.pop("call", None)        # the best hands get it in
    return _soft_choice(evs, bb)


def _soft_choice(evs: dict, bb: int) -> dict:
    """Mostly the highest-EV option; options within ~0.15bb of it share the mix."""
    best = max(evs.values())
    w = {k: math.exp((v - best) / (0.05 * bb)) for k, v in evs.items()}
    w = {k: v for k, v in w.items() if v >= 0.02}
    tot = sum(w.values())
    out = {k: round(w.get(k, 0.0) / tot, 3) for k in ("all_in", "call", "fold") if k in evs}
    return out
