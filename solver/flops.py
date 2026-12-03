"""Flop suit-isomorphism helpers.

Two flops are strategically identical when one can be turned into the other by
relabelling suits (K♠7♥2♦ plays exactly like K♥7♣2♠). There are 22,100 flops
but only 1,755 distinct ones. We solve one representative ("canonical") flop
per class and map real boards and hole cards onto it at lookup time.
"""
from itertools import combinations, permutations

RANKS = "23456789TJQKA"
SUITS = "cdhs"
DECK = [r + s for r in RANKS for s in SUITS]
_PERMS = [dict(zip(SUITS, p)) for p in permutations(SUITS)]


def _sort_cards(cards):
    """Sort cards high rank first, then by suit, for a stable representation."""
    return sorted(cards, key=lambda c: (-RANKS.index(c[0]), SUITS.index(c[1])))


def _apply(perm, cards):
    return [c[0] + perm[c[1]] for c in cards]


def canonicalize(flop):
    """Return (canonical_flop, perm) where perm maps the real suits to canonical suits.

    ``flop`` is a list of three card strings like ["Kh", "7c", "2s"].
    """
    best = None
    best_perm = None
    for perm in _PERMS:
        mapped = tuple(_sort_cards(_apply(perm, flop)))
        if best is None or mapped < best:
            best, best_perm = mapped, perm
    return list(best), best_perm


def map_cards(cards, perm):
    """Map hole cards (or any cards) with the suit permutation from canonicalize()."""
    return _apply(perm, cards)


def flop_key(flop):
    """File-name friendly key for a canonical flop, e.g. 'Kc7d2h'."""
    return "".join(flop)


def all_canonical_flops():
    """All 1,755 canonical flops with how many real flops each one stands for.

    Returns a list of (canonical_flop, weight) sorted by weight descending, so a
    batch run covers the most common real flops first.
    """
    counts = {}
    for combo in combinations(DECK, 3):
        canon, _ = canonicalize(list(combo))
        key = tuple(canon)
        counts[key] = counts.get(key, 0) + 1
    out = [(list(k), w) for k, w in counts.items()]
    out.sort(key=lambda x: (-x[1], x[0]))
    return out
