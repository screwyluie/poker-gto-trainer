"""Look up pre-solved TexasSolver flop strategies for the hero's current decision.

Supported spots: 100bb single-raised pots where BTN or CO opened, everyone else
folded, and the big blind called. Anything else returns None (panel shows
"No data").

The game's bets rarely match the solved tree's sizes exactly, so each bet or
raise is matched to the tree option with the closest size relative to the pot
at the start of the street.
"""
import gzip
import json
import math
import os
from functools import lru_cache

from solver.flops import canonicalize, flop_key, map_cards

DEFAULT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "solver_postflop", "100bb", "srp")
OPENERS = ("BTN", "CO")
# A game bet/raise more than this factor away from every solved size has no
# good match in the tree (e.g. a 3x raise when only all-in was solved).
MAX_SIZE_MISMATCH = math.log(2.5)


@lru_cache(maxsize=32)
def _load(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)


def _amount(action):
    parts = action.split()
    return float(parts[1]) if len(parts) > 1 else 0.0


def _kind(action):
    return action.split()[0]


def _detect_spot(log):
    """Return (opener_seat, opener_pos, bb_seat) for a BTN/CO open + BB call, else None."""
    voluntary = [e for e in log if e["street"] == "preflop" and e["type"] != "fold"]
    if len(voluntary) != 2:
        return None
    first, second = voluntary
    if first["type"] != "raise" or first["pos"] not in OPENERS:
        return None
    if second["type"] != "call" or second["pos"] != "BB":
        return None
    return first["seat"], first["pos"], second["seat"]


def _choose(node, entry, commits, tree_pot, game_pot):
    """Pick the tree action matching a logged game action."""
    actions = node.get("a", [])
    kinds = {_kind(a): a for a in actions}
    t = entry["type"]
    if t == "all_in" and entry["commit_after"] <= entry["facing"]:
        t = "call"  # all-in for less than (or exactly) the bet is a call
    if t in ("fold", "check", "call"):
        return kinds.get(t.upper())

    # bet / raise / all-in raise: closest size relative to the street's starting pot
    p = node["p"]
    game_metric = max(entry["commit_after"], 1) / max(game_pot, 1)
    best, best_diff = None, None
    for a in actions:
        if _kind(a) not in ("BET", "RAISE"):
            continue
        tree_metric = (commits[p] + _amount(a)) / tree_pot
        diff = abs(math.log(tree_metric / game_metric))
        if best is None or diff < best_diff:
            best, best_diff = a, diff
    if best is not None and best_diff > MAX_SIZE_MISMATCH:
        return None
    return best


def _label(action, p, commits, tree_pot, stack):
    kind = _kind(action)
    if kind in ("CHECK", "CALL", "FOLD"):
        return kind.lower(), None
    amt = _amount(action)
    after = commits[p] + amt
    if after >= stack - 1e-6:
        return "all-in", ("allin", None)
    if kind == "BET":
        frac = amt / (tree_pot + commits[0] + commits[1])
        return f"bet {frac * 100:.0f}%", ("bet", frac)
    ratio = after / max(commits[1 - p], 1)
    return f"raise {ratio:.1f}x", ("raise", ratio)


class PostflopLibrary:
    def __init__(self, data_dir=DEFAULT_DIR):
        self.data_dir = data_dir

    def lookup(self, log, hero_seat, hero_cards, board, pot_now, current_bet,
               hero_stack, eff_stack_bb):
        """Return a GTOPanel advice dict, or None when there is no solved data.

        log: action log entries (dicts) for this hand, see GameClient._log_action.
        hero_cards / board: card strings like "Ah".
        pot_now: pot including bets already made this street.
        current_bet: the bet the hero is facing this street (0 if none).
        """
        if len(board) != 3:
            return None
        spot_info = _detect_spot(log)
        if not spot_info:
            return None
        opener_seat, opener_pos, bb_seat = spot_info
        if hero_seat not in (opener_seat, bb_seat):
            return None
        if not 60 <= eff_stack_bb <= 150:
            return None

        canon, perm = canonicalize(board)
        spot = f"{opener_pos}_BB"
        path = os.path.join(self.data_dir, spot, flop_key(canon) + ".json.gz")
        if not os.path.exists(path):
            return None
        data = _load(path)
        meta, node = data["meta"], data["tree"]
        tree_pot, stack = float(meta["pot"]), float(meta["stack"])

        def solver_id(seat):
            return 0 if seat == opener_seat else 1  # 0 = IP (opener), 1 = OOP (BB)

        flop_log = [e for e in log if e["street"] == "flop"]
        game_pot = flop_log[0]["pot_before"] if flop_log else pot_now
        commits = {0: 0.0, 1: 0.0}
        for entry in flop_log:
            if node is None or node.get("p") != solver_id(entry["seat"]):
                return None
            action = _choose(node, entry, commits, tree_pot, game_pot)
            if action is None:
                return None
            p = node["p"]
            if _kind(action) == "CALL":
                commits[p] = commits[1 - p]
            else:
                commits[p] += _amount(action)
            node = node.get("c", {}).get(action)

        hero_id = solver_id(hero_seat)
        if node is None or node.get("p") != hero_id:
            return None

        c1, c2 = map_cards(hero_cards, perm)
        freqs = node["s"].get(c1 + c2) or node["s"].get(c2 + c1)
        if freqs is None:
            return None  # hero's hand isn't in the solver's range for this spot

        strategy, sizing = {}, {}
        for action, f in zip(node["a"], freqs):
            label, size = _label(action, hero_id, commits, tree_pot, stack)
            strategy[label] = strategy.get(label, 0.0) + f
            sizing[label] = size
        recommended = max(strategy, key=strategy.get)

        rec_amount = 0
        size = sizing.get(recommended)
        if size:
            kind, x = size
            if kind == "bet":
                rec_amount = int(round(x * pot_now))
            elif kind == "raise":
                rec_amount = int(round(x * current_bet))
            elif kind == "allin":
                rec_amount = hero_stack

        return {
            "strategy": strategy,
            "ev": {},
            "recommended_action": recommended,
            "recommended_amount": rec_amount,
            "hand_name": "".join(hero_cards),
            "hand_strength": "",
            "source": f"TexasSolver · {opener_pos} vs BB SRP flop",
            # label -> ("bet", pot fraction) / ("raise", x current bet) / ("allin", None) / None
            "sizing": sizing,
        }
