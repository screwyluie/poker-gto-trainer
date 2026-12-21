"""Run the open-source TexasSolver console binary and store compact flop strategies.

TexasSolver (https://github.com/bupticybee/TexasSolver, console branch) reads a
text file of commands (set_pot, set_board, build_tree, ...) and dumps the solved
game tree as JSON. Bet amounts in that JSON are the chips the action adds; raise
amounts include the call.

Chip units match the game engine: 1 big blind = 10 chips, 100bb = 1000 chips.
"""
import gzip
import json
import os
import subprocess
import tempfile

# ---------------------------------------------------------------------------
# Spots
# ---------------------------------------------------------------------------
# Ranges are approximations of commonly published 6-max 100bb charts for a
# 2.5bb open called by the big blind (hands the BB would 3-bet are removed or
# down-weighted). They are a reasonable starting point, not solver-exact.

BTN_OPEN = (
    "22+,A2s+,K2s+,Q4s+,J6s+,T6s+,96s+,85s+,75s+,64s+,54s,43s,"
    "A2o+,K8o+,Q9o+,J9o+,T8o+,98o"
)
BB_CALL_VS_BTN = (
    "JJ-22,QQ:0.5,AQs:0.5,AJs-A2s,KQs:0.75,KJs-K2s,Q2s+,J4s+,T6s+,95s+,85s+,74s+,63s+,52s+,42s+,32s,"
    "AKo:0.25,AQo:0.75,AJo-A2o,KQo:0.75,KJo-K7o,Q8o+,J8o+,T8o+,97o+,87o,76o,65o"
)
CO_OPEN = (
    "22+,A2s+,K5s+,Q8s+,J8s+,T8s+,97s+,86s+,76s,65s,54s,"
    "A8o+,KTo+,QTo+,JTo"
)
BB_CALL_VS_CO = (
    "JJ-22,QQ:0.4,AQs:0.6,AJs-A2s,KQs:0.7,KJs-K5s,Q7s+,J7s+,T7s+,96s+,86s+,75s+,64s+,54s,43s,"
    "AKo:0.2,AQo:0.7,AJo-A9o,KQo:0.8,KJo-K9o,QTo+,JTo,T9o,98o"
)

_RANKS = "23456789TJQKA"


def _hand(r1, r2, kind):
    if r1 == r2:
        return r1 + r2
    hi, lo = (r1, r2) if _RANKS.index(r1) > _RANKS.index(r2) else (r2, r1)
    return hi + lo + kind


def expand_range(text):
    """Expand shorthand ('22+', 'JJ-22', 'A2s+', 'AJs-A2s', 'KQo:0.75') into the
    explicit 'hand:weight' list TexasSolver reads (it has no + or - syntax)."""
    weights = {}
    for token in filter(None, (t.strip() for t in text.split(","))):
        weight = 1.0
        if ":" in token:
            token, w = token.split(":")
            weight = float(w)
        hands = []
        if "-" in token:
            a, b = token.split("-")
            if a[0] == a[1]:  # pairs: JJ-22
                hi, lo = sorted((_RANKS.index(a[0]), _RANKS.index(b[0])), reverse=True)
                hands = [_RANKS[i] * 2 for i in range(lo, hi + 1)]
            else:  # AJs-A2s: fixed top card, kicker range
                kind = a[2] if len(a) > 2 else ""
                hi, lo = sorted((_RANKS.index(a[1]), _RANKS.index(b[1])), reverse=True)
                hands = [_hand(a[0], _RANKS[i], kind) for i in range(lo, hi + 1)]
        elif token.endswith("+"):
            base = token[:-1]
            if base[0] == base[1]:  # 22+
                hands = [r * 2 for r in _RANKS[_RANKS.index(base[0]):]]
            else:  # A2s+ / K8o+: raise the kicker up to one below the top card
                kind = base[2] if len(base) > 2 else ""
                top = _RANKS.index(base[0])
                hands = [_hand(base[0], _RANKS[i], kind)
                         for i in range(_RANKS.index(base[1]), top)]
        else:
            hands = [token]
        for h in hands:
            weights[h] = weight  # later tokens override earlier ones
    return ",".join(h if w == 1.0 else f"{h}:{w:g}" for h, w in weights.items())


# Pot after a 2.5bb open, BB call, SB folded: 25 + 25 + 5 = 55 chips; 97.5bb behind.
SRP_100BB_POT = 55
SRP_100BB_STACK = 975

def _chart_text(chart, part):
    """A bot preflop chart's raise (part 0) or call (part 1) frequencies as range text."""
    return ",".join(f"{h}:{v[part]:g}" for h, v in sorted(chart.items()) if v[part] > 0.001)


def _bot_ranges(opener):
    """Opener's range and the BB's calling range, taken from the bots' own charts,
    so the solved spots match how the bots at the table actually play."""
    from bot.preflop_ranges import OPEN, VS_RAISE, EARLY
    group = "early" if opener in EARLY else "late"
    return _chart_text(OPEN[opener], 0), _chart_text(VS_RAISE[("BB", group)], 1)


UTG_OPEN, BB_CALL_VS_UTG = _bot_ranges("UTG")
MP_OPEN, BB_CALL_VS_MP = _bot_ranges("MP")
SB_OPEN, BB_CALL_VS_SB = _bot_ranges("SB")

# Bots open to 2.5bb from every seat. With the SB folded that leaves 55 chips in the
# pot; when the SB itself opens there's no dead blind: 25 + 25 = 50.
SRP_SB_POT = 50
SRP_SB_STACK = 975

SPOTS = {
    # name: (ip_position, oop_position, range_ip, range_oop)
    "BTN_BB": ("BTN", "BB", BTN_OPEN, BB_CALL_VS_BTN),
    "CO_BB": ("CO", "BB", CO_OPEN, BB_CALL_VS_CO),
    "MP_BB": ("MP", "BB", MP_OPEN, BB_CALL_VS_MP),
    "UTG_BB": ("UTG", "BB", UTG_OPEN, BB_CALL_VS_UTG),
    # Blind vs blind: the opener (SB) acts first after the flop, so the BB is IP
    "SB_BB": ("BB", "SB", BB_CALL_VS_SB, SB_OPEN),
}
SPOT_POT = {"SB_BB": (SRP_SB_POT, SRP_SB_STACK)}   # others: (SRP_100BB_POT, SRP_100BB_STACK)

# Starting stack depths with solved flops (bb). Same spots, ranges and 2.5bb opens
# at each depth; only the stacks behind change. The hint lookup uses the depth
# whose window holds the hand's effective stack (see DEPTH_WINDOWS).
DEPTHS = (100, 40, 20)
DEPTH_WINDOWS = {100: (60, 150), 40: (30, 60), 20: (10, 30)}


def spot_pot_stack(spot, depth=100):
    """(pot, stack behind) in chips at the flop for a spot solved at `depth` bb."""
    pot = SPOT_POT.get(spot, (SRP_100BB_POT, SRP_100BB_STACK))[0]
    return pot, depth * 10 - 25          # 2.5bb (25 chips) already in the pot

# Flop gets two sizes (the decisions we store). At 100bb the stack-to-pot ratio
# is ~18, so every raise size multiplies the tree; later streets therefore get a
# single bet size and only all-in as a raise in the "fast" profile.
PROFILES = {
    "fast": {
        "flop": {"bet": [33, 75], "raise": [60], "allin": True},
        "turn": {"bet": [66], "allin": True},
        "river": {"bet": [66], "allin": True},
    },
    "lean": {
        "flop": {"bet": [33, 75], "allin": True},
        "turn": {"bet": [66], "allin": True},
        "river": {"bet": [66], "allin": True},
    },
    "full": {
        "flop": {"bet": [33, 75], "raise": [60], "allin": True},
        "turn": {"bet": [66], "raise": [60], "allin": True},
        "river": {"bet": [66], "raise": [60], "allin": True},
    },
}
DEFAULT_SIZES = PROFILES["fast"]


def build_input(board, pot, stack, range_ip, range_oop, out_json,
                sizes=None, threads=None, accuracy=1.0, max_iter=150,
                dump_rounds=1):
    """Build the TexasSolver command file text."""
    sizes = sizes or DEFAULT_SIZES
    threads = threads or os.cpu_count() or 4
    lines = [
        f"set_pot {pot}",
        f"set_effective_stack {stack}",
        f"set_board {','.join(board)}",
        f"set_range_ip {range_ip}",
        f"set_range_oop {range_oop}",
    ]
    for player in ("oop", "ip"):
        for street, cfg in sizes.items():
            if cfg.get("bet"):
                lines.append(f"set_bet_sizes {player},{street},bet,{','.join(map(str, cfg['bet']))}")
            if cfg.get("raise"):
                lines.append(f"set_bet_sizes {player},{street},raise,{','.join(map(str, cfg['raise']))}")
            if cfg.get("allin"):
                lines.append(f"set_bet_sizes {player},{street},allin")
    lines += [
        "set_allin_threshold 0.67",
        "build_tree",
        f"set_thread_num {threads}",
        f"set_accuracy {accuracy}",
        f"set_max_iteration {max_iter}",
        "set_print_interval 20",
        "set_use_isomorphism 1",
        "start_solve",
        f"set_dump_rounds {dump_rounds}",
        f"dump_result {out_json}",
    ]
    return "\n".join(lines) + "\n"


def run_solver(solver_dir, input_text, timeout=3600):
    """Run console_solver from its repo dir (it loads ./resources). Returns the raw tree dict."""
    solver_dir = os.path.expanduser(solver_dir)
    exe = os.path.join(solver_dir, "build", "console_solver")
    if not os.path.isfile(exe):
        exe = os.path.join(solver_dir, "console_solver")
    if not os.path.isfile(exe):
        raise FileNotFoundError(f"console_solver not found under {solver_dir}")

    with tempfile.TemporaryDirectory() as tmp:
        out_json = os.path.join(tmp, "result.json")
        input_text = input_text.replace("__OUT__", out_json)
        in_path = os.path.join(tmp, "input.txt")
        with open(in_path, "w") as f:
            f.write(input_text)
        proc = subprocess.run([exe, "-i", in_path], cwd=solver_dir,
                              capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0 or not os.path.exists(out_json):
            raise RuntimeError(f"console_solver failed ({proc.returncode}): {proc.stderr[-2000:]}")
        with open(out_json) as f:
            tree = json.load(f)
    # last reported iteration / exploitability from the solver log
    stats = {}
    for line in proc.stdout.splitlines():
        if line.startswith("Iter:"):
            stats["iterations"] = int(line.split(":")[1])
        elif line.startswith("Total exploitability"):
            stats["exploitability"] = float(line.split()[2])
    return tree, stats


def compact_tree(node, digits=3):
    """Keep only action nodes with their per-combo strategies.

    Output node: {"p": player (0=IP, 1=OOP), "a": [actions],
                  "s": {combo: [freq, ...]}, "c": {action: child}}
    Chance nodes (next street) are dropped; lookups stop at the end of the flop.
    """
    if not isinstance(node, dict) or node.get("node_type") != "action_node":
        return None
    out = {"p": node.get("player"), "a": node.get("actions", [])}
    strat = (node.get("strategy") or {}).get("strategy") or {}
    out["s"] = {combo: [round(x, digits) for x in freqs] for combo, freqs in strat.items()}
    children = {}
    for action, child in (node.get("childrens") or {}).items():
        c = compact_tree(child, digits)
        if c is not None:
            children[action] = c
    if children:
        out["c"] = children
    return out


def solve_flop(solver_dir, board, spot, out_path, pot=None, stack=None, depth=100, **kw):
    """Solve one flop for a spot and save it as gzip JSON. Returns the output path."""
    ip_pos, oop_pos, range_ip, range_oop = SPOTS[spot]
    dpot, dstack = spot_pot_stack(spot, depth)
    pot, stack = pot or dpot, stack or dstack
    profile = kw.pop("profile", "fast")
    text = build_input(board, pot, stack, expand_range(range_ip),
                       expand_range(range_oop), "__OUT__", sizes=PROFILES[profile], **kw)
    tree, stats = run_solver(solver_dir, text)
    data = {
        "meta": {"board": board, "spot": spot, "ip": ip_pos, "oop": oop_pos,
                 "pot": pot, "stack": stack, "depth_bb": depth, "solver": "TexasSolver",
                 "profile": profile, "target_accuracy": kw.get("accuracy", 1.0), **stats},
        "tree": compact_tree(tree),
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp"
    with gzip.open(tmp, "wt") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(tmp, out_path)
    return out_path, stats
