"""Position-aware 6-max 100bb preflop charts.

Approximations of widely published solver charts (2.5bb opens, ~3x 3-bets).
Each chart maps a hand to raise/call frequencies; hands not listed fold.
Weights like "AQs:0.5" mean the hand takes that action 50% of the time,
which is how solver strategies mix at the edges of ranges.

Scenarios:
  open_raise  - nobody has raised yet (limpers are isolated with the same range)
  vs_raise    - facing a single open; depends on who opened
  vs_3bet     - we opened and got 3-bet (or face a 3-bet cold)
  4bet        - facing a 4-bet
  allin       - facing a shove / very large bet
"""

_RANKS = "23456789TJQKA"
POSITIONS_6MAX = ["BTN", "SB", "BB", "UTG", "MP", "CO"]  # clockwise from the button
EARLY = {"UTG", "MP", "UTG+1", "LJ", "HJ", "MP1", "MP2"}


def _hand(r1, r2, kind):
    if r1 == r2:
        return r1 + r2
    hi, lo = (r1, r2) if _RANKS.index(r1) > _RANKS.index(r2) else (r2, r1)
    return hi + lo + kind


def parse_range(text: str) -> dict[str, float]:
    """'22+,A2s+,KQo:0.5,JJ-66,AJs-A9s' -> {hand: weight}."""
    out = {}
    for token in filter(None, (t.strip() for t in text.split(","))):
        weight = 1.0
        if ":" in token:
            token, w = token.split(":")
            weight = float(w)
        if "-" in token:
            a, b = token.split("-")
            if a[0] == a[1]:
                hi, lo = sorted((_RANKS.index(a[0]), _RANKS.index(b[0])), reverse=True)
                hands = [_RANKS[i] * 2 for i in range(lo, hi + 1)]
            else:
                kind = a[2] if len(a) > 2 else ""
                hi, lo = sorted((_RANKS.index(a[1]), _RANKS.index(b[1])), reverse=True)
                hands = [_hand(a[0], _RANKS[i], kind) for i in range(lo, hi + 1)]
        elif token.endswith("+"):
            base = token[:-1]
            if base[0] == base[1]:
                hands = [r * 2 for r in _RANKS[_RANKS.index(base[0]):]]
            else:
                kind = base[2] if len(base) > 2 else ""
                hands = [_hand(base[0], _RANKS[i], kind)
                         for i in range(_RANKS.index(base[1]), _RANKS.index(base[0]))]
        else:
            hands = [token]
        for h in hands:
            out[h] = weight
    return out


def _chart(raise_range: str, call_range: str = "") -> dict[str, tuple[float, float]]:
    raises, calls = parse_range(raise_range), parse_range(call_range)
    chart = {}
    for h in set(raises) | set(calls):
        r = raises.get(h, 0.0)
        c = min(calls.get(h, 0.0), 1.0 - r)
        chart[h] = (r, c)
    return chart


# --- Opening (raise first in) -------------------------------------------------
OPEN = {
    "UTG": _chart("55+,44:0.5,A2s+,K8s+,K7s:0.5,Q9s+,J9s+,T9s,98s,87s:0.5,76s:0.5,65s:0.5,"
                  "ATo+,KQo,KJo:0.3"),
    "MP": _chart("44+,33:0.5,A2s+,K6s+,Q9s+,Q8s:0.5,J9s+,T8s+,98s,87s,76s,65s,54s:0.5,"
                 "A9o+,KJo+,QJo,KTo:0.5"),
    "CO": _chart("22+,A2s+,K4s+,Q7s+,J8s+,T7s+,97s+,86s+,75s+,65s,54s,"
                 "A8o+,A5o:0.5,KTo+,QTo+,JTo,K9o:0.5"),
    "BTN": _chart("22+,A2s+,K2s+,Q3s+,J5s+,T6s+,96s+,85s+,74s+,64s+,53s+,43s,"
                  "A2o+,K8o+,K7o:0.5,Q9o+,Q8o:0.5,J8o+,T8o+,98o,87o:0.5"),
    "SB": _chart("22+,A2s+,K2s+,Q5s+,J7s+,T7s+,97s+,86s+,75s+,65s,54s,"
                 "A2o+,K8o+,Q9o+,J9o+,T9o"),
    # Heads-up button (also the small blind): opens most hands
    "BTN/SB": _chart("22+,A2s+,K2s+,Q2s+,J3s+,T5s+,95s+,85s+,74s+,63s+,53s+,43s,"
                     "A2o+,K3o+,Q6o+,J7o+,T7o+,97o+,87o,76o:0.5"),
    # BB with the option in a limped pot: raise strong hands, check the rest
    "BB": _chart("88+,ATs+,KTs+,QJs,AJo+,KQo"),
}

# --- Facing a single open -----------------------------------------------------
VS_RAISE = {
    # in position (MP/CO/BTN) vs an early open
    ("IP", "early"): _chart(
        "QQ+,AKs,AKo,AQs:0.5,A5s:0.5,A4s:0.3,KQs:0.3",
        "JJ-66,AQs,AJs,ATs,KQs,KJs,QJs,JTs,T9s,98s,AQo:0.5"),
    # in position (BTN) vs CO open
    ("IP", "late"): _chart(
        "TT+,AQs+,AKo,AQo:0.5,A5s,A4s,A3s:0.5,KQs:0.5,KJs:0.5,K9s:0.3,QJs:0.3,76s:0.3,65s:0.3",
        "99-22,AJs-A6s,KTs+,QTs+,J9s+,T8s+,97s+,87s,76s,65s,54s,KQo,AJo,ATo:0.5,KJo:0.5,QJo:0.5"),
    # small blind: 3-bet or fold
    ("SB", "early"): _chart("TT+,AJs+,AKo,AQo:0.5,KQs,A5s,A4s:0.5"),
    ("SB", "late"): _chart("88+,ATs+,KTs+,QTs+,JTs,T9s,98s:0.5,87s:0.5,76s:0.5,A5s-A2s,"
                           "AJo+,KQo,KJo:0.5,ATo:0.5"),
    # big blind defends wide because it is already invested and closes the action
    ("BB", "early"): _chart(
        "QQ+,AKs,AKo:0.7,AQs:0.4,A5s:0.5,A4s:0.4,K9s:0.2,T8s:0.2,65s:0.2",
        "JJ-22,A2s+,K6s+,Q8s+,J8s+,T8s+,97s+,86s+,75s+,64s+,54s,ATo+,KJo+,QJo,KTo:0.5"),
    ("BB", "late"): _chart(
        "JJ+,AQs+,AKo,AQo:0.5,A5s,A4s,A3s:0.5,KJs:0.5,K9s:0.4,Q9s:0.3,J9s:0.3,T8s:0.3,76s:0.3,65s:0.3",
        "TT-22,A2s+,K2s+,Q2s+,J4s+,T6s+,95s+,85s+,74s+,63s+,52s+,43s,32s,"
        "A2o+,K7o+,Q8o+,J8o+,T8o+,97o+,87o,76o,65o"),
}

# --- Facing a 3-bet after opening ---------------------------------------------
VS_3BET = {
    "early": _chart("KK+,AKs,AKo:0.5,A5s:0.3",
                    "QQ-TT,AKo,AQs,AJs,KQs,JTs:0.3"),
    "late": _chart("QQ+,AKs,AKo:0.7,A5s:0.5,A4s:0.4",
                   "JJ-77,AQs-ATs,KQs,KJs,QJs,JTs,T9s,98s:0.5,AQo,AJo:0.3"),
}

# --- Facing a 4-bet / shove ---------------------------------------------------
VS_4BET = _chart("KK+,AKs,QQ:0.3", "QQ,AKo,AKs,JJ:0.3")
VS_ALLIN = _chart("", "QQ+,AKs,AKo,JJ:0.5")


def raiser_position(state) -> str:
    """Position name of the last raiser this round ('' if unknown)."""
    seat = getattr(state, "last_raiser_seat", None)
    if seat is None:
        return ""
    if hasattr(state, "position_name"):
        return state.position_name(seat)
    n = len(state.players)
    if n == 6:
        return POSITIONS_6MAX[(seat - state.dealer_seat) % n]
    return ""


def _group(pos: str) -> str:
    return "early" if pos in EARLY else "late"


def preflop_strategy(hand: str, position: str, scenario: str,
                     raiser_pos: str = "") -> dict[str, float]:
    """Return {"raise": p, "call": p, "fold": p} for a preflop decision."""
    if scenario == "open_raise":
        chart = OPEN.get(position, OPEN["MP"])
    elif scenario == "vs_raise":
        group = _group(raiser_pos) if raiser_pos else "early"
        seat = "BB" if position == "BB" else "SB" if position == "SB" else "IP"
        chart = VS_RAISE[(seat, group)]
    elif scenario == "vs_3bet":
        chart = VS_3BET[_group(position) if position in EARLY else "late"] \
            if position not in ("BB",) else VS_3BET["early"]
    elif scenario == "4bet":
        chart = VS_4BET
    else:  # allin
        chart = VS_ALLIN

    r, c = chart.get(hand, (0.0, 0.0))
    return {"raise": r, "call": c, "fold": max(0.0, 1.0 - r - c)}


def scenario_from_bet_ratio(facing_raise: bool, bet_ratio: float) -> str:
    """Same thresholds as bot.strategy_query.build_query."""
    if not facing_raise or bet_ratio <= 1.0:
        return "open_raise"
    if bet_ratio <= 5.0:
        return "vs_raise"
    if bet_ratio <= 15.0:
        return "vs_3bet"
    if bet_ratio < 50:
        return "4bet"
    return "allin"
