"""Look up pre-solved TexasSolver flop strategies for the hero's current decision.

Supported spots: single-raised pots (solved at 100bb, 40bb and 20bb, see
DEPTH_WINDOWS) where one player opened, everyone else
folded, and the big blind called (BTN, CO, MP, UTG or SB opener; 9-max middle
seats use the MP solves, like the bots' own charts). A spot is used once its
flops have been solved. Anything else returns None (panel shows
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

# data/solver_postflop/<depth>bb/srp/<spot>/<flop>.json.gz
DEFAULT_ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "solver_postflop")


def depth_for(eff_stack_bb):
    """Solved starting depth (bb) whose window holds this effective stack, else None."""
    from solver.texas_solver import DEPTH_WINDOWS
    for depth, (lo, hi) in DEPTH_WINDOWS.items():
        if lo <= eff_stack_bb <= hi:
            return depth
    return None
# Opener position -> solved spot. Positions the bots open with the MP chart
# (UTG+1, LJ, HJ at 9-max) use the MP solves too.
SPOT_FOR_OPENER = {"BTN": "BTN_BB", "CO": "CO_BB", "SB": "SB_BB", "UTG": "UTG_BB",
                   "MP": "MP_BB", "UTG+1": "MP_BB", "LJ": "MP_BB", "HJ": "MP_BB"}
OPENERS = tuple(SPOT_FOR_OPENER)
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
    """Return (opener_seat, opener_pos, bb_seat) for a single open + BB call, else None."""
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


class SizeMismatch:
    """_walk result when a bet doesn't match any size in the tree."""

    def __init__(self, entry, pct):
        self.entry, self.pct = entry, pct


def _walk(node, street_log, game_pot, tree_pot, solver_id):
    """Follow one street's logged actions through a compact tree.

    Returns (node, path, commits), None when the line leaves the tree, or a
    SizeMismatch when the street's first bet is a size the tree doesn't have
    (a live street can then be re-solved with that size added).
    """
    commits = {0: 0.0, 1: 0.0}
    path = []
    for entry in street_log:
        if node is None or node.get("p") != solver_id(entry["seat"]):
            return None
        action = _choose(node, entry, commits, tree_pot, game_pot)
        if action is None:
            if entry["type"] == "bet" and not any(commits.values()):
                return SizeMismatch(entry, round(100 * entry["commit_after"] / max(game_pot, 1)))
            return None
        p = node["p"]
        path.append((node, action))
        if _kind(action) == "CALL":
            commits[p] = commits[1 - p]
        else:
            commits[p] += _amount(action)
        node = node.get("c", {}).get(action)
    return node, path, commits


class PostflopLibrary:
    def __init__(self, root=DEFAULT_ROOT, live=None):
        self.root = root
        self.live = live  # optional solver.live_solver.LiveSolver for turn/river

    def lookup(self, log, hero_seat, hero_cards, board, pot_now, current_bet,
               hero_stack, eff_stack_bb, hand_id=None, street_pot=None, eff_stack=None,
               resolve=False):
        """Return a GTOPanel advice dict, or None when there is no solved data.

        log: action log entries (dicts) for this hand, see GameClient._log_action.
        hero_cards / board: card strings like "Ah".
        pot_now: pot including bets already made this street.
        current_bet: the bet the hero is facing this street (0 if none).
        hand_id / street_pot / eff_stack: needed for live turn/river solves
        (hand number, pot at the start of this street, effective stack left).
        While a live solve runs, returns {"pending": True, ...}.
        """
        if len(board) not in (3, 4, 5):
            return None
        spot_info = _detect_spot(log)
        if not spot_info:
            return None
        opener_seat, opener_pos, bb_seat = spot_info
        if hero_seat not in (opener_seat, bb_seat):
            return None
        depth = depth_for(eff_stack_bb)
        if depth is None:
            return None

        canon, perm = canonicalize(board[:3])
        spot = SPOT_FOR_OPENER[opener_pos]
        path = os.path.join(self.root, f"{depth}bb", "srp", spot, flop_key(canon) + ".json.gz")
        if not os.path.exists(path):
            return None             # not solved (yet) at this depth
        data = _load(path)

        from solver.texas_solver import SPOTS
        opener_is_ip = SPOTS[spot][0] != "BB"    # SB opens out of position

        def solver_id(seat):  # 0 = in position, 1 = out of position
            return 0 if (seat == opener_seat) == opener_is_ip else 1

        streets = ["flop", "turn", "river"][:len(board) - 2]
        tree, meta = data["tree"], data["meta"]
        tree_pot, stack = float(meta["pot"]), float(meta["stack"])
        weights = None
        source = f"TexasSolver · {spot.replace('_', ' vs ')} SRP flop ({depth}bb)"

        for i, street in enumerate(streets):
            street_log = [e for e in log if e["street"] == street]
            game_pot = street_log[0]["pot_before"] if street_log else (street_pot or pot_now)
            if i < len(streets) - 1:
                # Earlier street: walk the whole street to narrow ranges for the next one
                walked = _walk(tree, street_log, game_pot, tree_pot, solver_id)
                if walked is None or isinstance(walked, SizeMismatch) or self.live is None or hand_id is None:
                    return None
                _, spath, _ = walked
                if weights is None:
                    from solver.live_solver import spot_weights
                    weights = spot_weights(spot)
                from solver.live_solver import narrow
                weights = narrow(weights, spath)
                # Solve the next street
                nxt = streets[i + 1]
                live_board = canon + map_cards(board[3:i + 4], perm)
                key = (hand_id, nxt)
                if nxt == streets[-1]:
                    if not street_pot:
                        return None  # can't size this street's solve
                    status, res = self.live.request(key, live_board, street_pot,
                                                    eff_stack or hero_stack, weights, nxt)
                else:
                    status, res = self.live.get(key)  # solved earlier in the hand
                if status == "pending":
                    return {"pending": True, "strategy": {}, "street": nxt,
                            "hand_name": "".join(hero_cards),
                            "source": f"TexasSolver · solving {nxt}..."}
                if status != "ready":
                    return None
                tree, meta = res["tree"], res["meta"]
                tree_pot, stack = float(meta["pot"]), float(meta["stack"])
                source = f"TexasSolver · live {nxt} solve ({meta.get('seconds', '?')}s)"
                live_req = (live_board, meta["pot"], meta["stack"], weights, nxt)
                continue
            walked = _walk(tree, street_log, game_pot, tree_pot, solver_id)
            if isinstance(walked, SizeMismatch) and resolve and i > 0 and 5 <= walked.pct <= 300:
                # A live street where the opponent bet a size the tree doesn't
                # have (say 10% of the pot): solve it again with that size added.
                board_l, pot_l, stack_l, weights_l, street_l = live_req
                key = (hand_id, street_l, f"bet{walked.pct}")
                status, res = self.live.request(key, board_l, pot_l, stack_l, weights_l, street_l,
                                                extra_bet=walked.pct)
                if status == "pending":
                    return {"pending": True, "strategy": {}, "street": street_l,
                            "hand_name": "".join(hero_cards),
                            "source": f"TexasSolver · re-solving {street_l} for a {walked.pct}% bet..."}
                if status != "ready":
                    return None
                tree, meta = res["tree"], res["meta"]
                tree_pot, stack = float(meta["pot"]), float(meta["stack"])
                source = (f"TexasSolver · live {street_l} solve with a {walked.pct}% bet "
                          f"({meta.get('seconds', '?')}s)")
                walked = _walk(tree, street_log, game_pot, tree_pot, solver_id)
            if walked is None or isinstance(walked, SizeMismatch):
                return None
            node, _, commits = walked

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
            "source": source,
            # label -> ("bet", pot fraction) / ("raise", x current bet) / ("allin", None) / None
            "sizing": sizing,
        }
