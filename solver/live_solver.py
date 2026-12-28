"""Live (in-game) TexasSolver solves for the turn and river.

The flop is pre-solved (see scripts/presolve_flops.py). When the hand reaches
the turn in a covered spot, the turn is solved in the background, starting from
the ranges the flop action leaves each player (their preflop range weighted by
how often the flop solution takes the line that actually happened). The river
is solved the same way from the turn solution.

All cards here use the canonical suits of the pre-solved flop (see
solver/flops.py), so the flop solution's per-combo strategies line up.
"""
import json
import os
import subprocess
import tempfile
import threading
import time

from solver.flops import RANKS, SUITS
from solver.texas_solver import SPOTS, build_input, compact_tree, expand_range

LIVE_SIZES = {
    "turn": {"bet": [33, 75], "allin": True},
    "river": {"bet": [33, 75], "allin": True},
}


def _index(card):
    return RANKS.index(card[0]) * 4 + SUITS.index(card[1])


def combo_key(c1, c2):
    """Canonical combo string: higher card first (TexasSolver's own order)."""
    return c1 + c2 if _index(c1) > _index(c2) else c2 + c1


def class_combos(hand):
    """'AKs' -> ['AsKs', ...], 'AKo' -> 12 combos, 'TT' -> 6 combos."""
    r1, r2 = hand[0], hand[1]
    out = []
    for i, s1 in enumerate(SUITS):
        for j, s2 in enumerate(SUITS):
            if r1 == r2:
                if j <= i:
                    continue
            elif len(hand) == 3 and hand[2] == "s" and s1 != s2:
                continue
            elif len(hand) == 3 and hand[2] == "o" and s1 == s2:
                continue
            out.append(combo_key(r1 + s1, r2 + s2))
    return out


def preflop_weights(range_text):
    """Range shorthand -> {combo: weight}."""
    weights = {}
    for token in expand_range(range_text).split(","):
        hand, _, w = token.partition(":")
        w = float(w) if w else 1.0
        for combo in class_combos(hand):
            weights[combo] = w
    return weights


def spot_weights(spot):
    """{0: IP weights, 1: OOP weights} for a pre-solved spot."""
    _, _, range_ip, range_oop = SPOTS[spot]
    return {0: preflop_weights(range_ip), 1: preflop_weights(range_oop)}


OFF_TREE_MIN_COMBOS = 3.0   # narrowed range smaller than this = action is off-tree
OFF_TREE_FRACTION = 0.01
OFF_TREE_FLOOR = 0.1


def narrow(weights, path):
    """Weight each player's combos by how often they take the actions on `path`.

    path: list of (node, action) from a compact solver tree. Returns new dicts.
    """
    out = {p: dict(w) for p, w in weights.items()}
    for node, action in path:
        p = node["p"]
        idx = node["a"].index(action)
        strat = node["s"]
        before = out[p]
        after = {}
        for combo, w in before.items():
            freqs = strat.get(combo) or strat.get(combo[2:] + combo[:2])
            after[combo] = w * (freqs[idx] if freqs else 0.0)
        if sum(after.values()) < max(OFF_TREE_MIN_COMBOS, OFF_TREE_FRACTION * sum(before.values())):
            # The solver (almost) never takes this action - e.g. BTN checking back a
            # flop it range-bets. A real player just did, so keep a plausible range:
            # hands the solver likes for this action count more, but none drop out.
            after = {}
            for combo, w in before.items():
                freqs = strat.get(combo) or strat.get(combo[2:] + combo[:2])
                f = freqs[idx] if freqs else 0.0
                after[combo] = w * (OFF_TREE_FLOOR + f) / (OFF_TREE_FLOOR + 1.0)
        out[p] = after
    return out


def range_string(weights, board):
    dead = set(board)
    parts = [f"{c}:{w:.3f}" for c, w in weights.items()
             if w > 0.005 and c[:2] not in dead and c[2:] not in dead]
    return ",".join(parts)


# Server-wide limits (the web server shares one machine between several tables):
#   LIVE_SOLVES     how many live solves may run at once (the rest wait their turn)
#   SOLVER_THREADS  threads per solve (default: every core but one)
SOLVE_SLOTS = threading.BoundedSemaphore(max(1, int(os.environ.get("LIVE_SOLVES", "1"))))
SOLVER_THREADS = int(os.environ.get("SOLVER_THREADS", "0")) or None


def live_sizes(street, extra_bet=None):
    """Bet-size tree for a live solve starting on `street`.

    extra_bet: a bet size (% of pot) to add on the first street, used to re-solve
    when an opponent bet a size the normal tree doesn't have (e.g. 10% of the pot).
    """
    streets = ("turn", "river") if street == "turn" else ("river",)
    sizes = {s: {k: (list(v) if isinstance(v, list) else v) for k, v in LIVE_SIZES[s].items()} for s in streets}
    if extra_bet and extra_bet not in sizes[street]["bet"]:
        sizes[street]["bet"] = sorted(sizes[street]["bet"] + [int(extra_bet)])
    return sizes


def solve(solver_dir, board, pot, stack, weights, street, threads=None,
          accuracy=1.0, max_iter=100, timeout=300, proc_holder=None, extra_bet=None):
    """Run one blocking solve. Returns {"meta": ..., "tree": compact tree} or None."""
    solver_dir = os.path.expanduser(solver_dir)
    exe = os.path.join(solver_dir, "build", "console_solver")
    if not os.path.isfile(exe):
        return None
    r_ip, r_oop = range_string(weights[0], board), range_string(weights[1], board)
    if not r_ip or not r_oop:
        return None
    threads = threads or SOLVER_THREADS or max(1, (os.cpu_count() or 2) - 1)  # leave a core for the game
    with tempfile.TemporaryDirectory() as tmp:
        out_json = os.path.join(tmp, "result.json")
        text = build_input(board, int(pot), int(stack), r_ip, r_oop, out_json,
                           sizes=live_sizes(street, extra_bet),
                           threads=threads,
                           accuracy=accuracy, max_iter=max_iter, dump_rounds=1)
        in_path = os.path.join(tmp, "input.txt")
        with open(in_path, "w") as f:
            f.write(text)
        t0 = time.time()
        proc = subprocess.Popen([exe, "-i", in_path], cwd=solver_dir,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if proc_holder is not None:
            proc_holder.append(proc)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            return None
        if proc.returncode != 0 or not os.path.exists(out_json):
            return None
        with open(out_json) as f:
            tree = json.load(f)
    return {"meta": {"board": board, "pot": pot, "stack": stack, "street": street,
                     "seconds": round(time.time() - t0, 1)},
            "tree": compact_tree(tree)}


_CANCELLED = object()   # marks a queued solve that was cancelled before it started


class LiveSolver:
    """Runs one background solve per (hand, street) and keeps the results."""

    def __init__(self, solver_dir, on_ready=None):
        self.solver_dir = solver_dir
        self.on_ready = on_ready
        self._results = {}   # key -> result dict, or None if it failed
        self._running = {}   # key -> list holding the Popen
        self._lock = threading.Lock()

    def available(self):
        return os.path.isfile(os.path.join(os.path.expanduser(self.solver_dir), "build", "console_solver"))

    def get(self, key):
        """('ready', result) / ('pending', None) / ('failed', None) / ('none', None)."""
        with self._lock:
            if key in self._results:
                res = self._results[key]
                return ("ready", res) if res else ("failed", None)
            if key in self._running:
                return "pending", None
        return "none", None

    def request(self, key, board, pot, stack, weights, street, extra_bet=None):
        """Start a solve for `key` unless one exists. Returns get(key)."""
        with self._lock:
            if key in self._results or key in self._running:
                pass
            else:
                holder = []
                self._running[key] = holder
                threading.Thread(target=self._run, daemon=True,
                                 args=(key, board, pot, stack, weights, street, holder, extra_bet)).start()
        return self.get(key)

    def cancel_except(self, hand_id):
        """Stop solves for other hands (called when a new hand starts)."""
        with self._lock:
            for key, holder in list(self._running.items()):
                if key[0] != hand_id:
                    if not holder:
                        holder.append(_CANCELLED)   # still waiting for a slot: skip it
                    for proc in holder:
                        try:
                            proc.kill()
                        except Exception:
                            pass
            for key in [k for k in self._results if k[0] != hand_id]:
                del self._results[key]

    def _run(self, key, board, pot, stack, weights, street, holder, extra_bet=None):
        res = None
        with SOLVE_SLOTS:                       # wait for a free solve slot
            if not holder or holder[0] is not _CANCELLED:
                try:
                    res = solve(self.solver_dir, board, pot, stack, weights, street, proc_holder=holder,
                                extra_bet=extra_bet)
                except Exception:
                    res = None
        with self._lock:
            self._running.pop(key, None)
            self._results[key] = res
        if res and self.on_ready:
            try:
                self.on_ready(key)
            except Exception:
                pass
