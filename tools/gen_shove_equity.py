"""Build bot/data/shove_equity.json: each starting hand's all-in equity against
the top X% of hands (preflop, heads-up, all five board cards to come).

    python tools/gen_shove_equity.py [samples]

Hands are ranked by equity against a random hand; "top X%" is measured in combos.
"""
import itertools
import json
import os
import random
import sys
from multiprocessing import Pool

from treys import Card, Evaluator

RANKS = "AKQJT98765432"
SUITS = "shdc"
WIDTHS = [3, 5, 8, 12, 16, 20, 25, 30, 40, 50, 65, 80, 100]
EV = Evaluator()


def hand_classes():
    out = []
    for i, a in enumerate(RANKS):
        for j, b in enumerate(RANKS):
            if i == j:
                out.append(a + b)
            elif i < j:
                out.append(a + b + "s")
                out.append(a + b + "o")
    return out


def combos(h):
    a, b = h[0], h[1]
    if len(h) == 2:
        return [(Card.new(a + s1), Card.new(b + s2)) for s1, s2 in itertools.combinations(SUITS, 2)]
    if h[2] == "s":
        return [(Card.new(a + s), Card.new(b + s)) for s in SUITS]
    return [(Card.new(a + s1), Card.new(b + s2)) for s1 in SUITS for s2 in SUITS if s1 != s2]


DECK = [Card.new(r + s) for r in RANKS for s in SUITS]


def eq_vs(hero_class, villain_combos, n, seed):
    rng = random.Random(seed)
    hc = combos(hero_class)
    win = 0.0
    done = 0
    while done < n:
        h = rng.choice(hc)
        v = rng.choice(villain_combos)
        if v[0] in h or v[1] in h:
            continue
        dead = set(h) | set(v)
        board = rng.sample([c for c in DECK if c not in dead], 5)
        a, b = EV.evaluate(list(h), board), EV.evaluate(list(v), board)
        win += 1.0 if a < b else 0.5 if a == b else 0.0
        done += 1
    return win / n


def job(args):
    key, villains, n, seed = args
    hero = key[1] if isinstance(key, tuple) else key
    return key, eq_vs(hero, villains, n, seed)


def top_range(order, w):
    """Combos of the first `w`% of hands in `order`."""
    target = 1326 * w / 100
    out, count = [], 0
    for h in order:
        if count >= target:
            break
        out += combos(h)
        count += len(combos(h))
    return out


# Hands are ranked by equity against a typical calling range (the top 20%), not
# against a random hand: a shove only gets called by good hands, so small pairs
# and suited cards rank above weak offsuit high cards like Q5o or K2o.
RANK_VS = 20


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
    classes = hand_classes()
    all_combos = [c for h in classes for c in combos(h)]
    with Pool(max(1, os.cpu_count() or 1)) as pool:
        vs_random = dict(pool.map(job, [(h, all_combos, n * 2, i) for i, h in enumerate(classes)]))
        first = sorted(classes, key=lambda h: -vs_random[h])
        callers = top_range(first, RANK_VS)
        vs_callers = dict(pool.map(job, [(h, callers, n * 2, 7000 + i) for i, h in enumerate(classes)]))
        order = sorted(classes, key=lambda h: -vs_callers[h])
        table = {"widths": WIDTHS, "order": order, "ranked_vs_top": RANK_VS, "equity": {}}
        jobs = []
        for w in WIDTHS:
            rng_combos = top_range(order, w)
            for i, h in enumerate(classes):
                jobs.append(((w, h), rng_combos, i * 100 + w))
        res = pool.map(job, [(key, vc, n, s) for key, vc, s in jobs])
    for (w, h), e in res:
        table["equity"].setdefault(h, [None] * len(WIDTHS))[WIDTHS.index(w)] = round(e, 3)
    out = os.path.join(os.path.dirname(__file__), "..", "bot", "data", "shove_equity.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(table, f, separators=(",", ":"))
    print("wrote", out)


if __name__ == "__main__":
    main()
