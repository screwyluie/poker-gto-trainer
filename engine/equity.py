"""Win/tie odds for each player, like the percentages on televised poker.

Hands can be known (a 2-card tuple of treys ints) or hidden (None). Hidden
hands are dealt at random from the cards nobody can see, so the result is
exactly what someone holding only the known cards could work out.
"""
import itertools
import random

from treys import Deck, Evaluator

_EVAL = Evaluator()
_FULL_DECK = Deck.GetFullDeck()
EXACT_LIMIT = 1100      # enumerate every board when there are at most this many
EVAL_BUDGET = 36000     # hand evaluations for a sampled estimate (~0.5s)


def equity(hands: dict, board: list, samples: int | None = None) -> dict:
    """{seat: (win, tie)} as fractions 0..1 for every seat in `hands`.

    win: chance of winning the whole pot; tie: chance of splitting it.
    Sampled estimates use a fixed number of samples and a seed taken from the
    cards, so the same situation always gives the same numbers.
    """
    seed = hash((tuple(sorted((s, h) for s, h in hands.items() if h)),
                 tuple(s for s in sorted(hands) if not hands[s]), tuple(board)))
    rng = random.Random(seed)
    seats = list(hands)
    if len(seats) < 2:
        return {s: (1.0, 0.0) for s in seats}
    known = {s: tuple(h) for s, h in hands.items() if h}
    hidden = [s for s in seats if not hands[s]]
    dead = set(board) | {c for h in known.values() for c in h}
    deck = [c for c in _FULL_DECK if c not in dead]
    missing = 5 - len(board)
    wins = dict.fromkeys(seats, 0.0)
    ties = dict.fromkeys(seats, 0.0)

    def score(full_board, hole):
        best, winners = None, []
        for s in seats:
            v = _EVAL.evaluate(list(hole[s]), full_board)
            if best is None or v < best:
                best, winners = v, [s]
            elif v == best:
                winners.append(s)
        if len(winners) == 1:
            wins[winners[0]] += 1
        else:
            for s in winners:
                ties[s] += 1

    if not hidden and _comb(len(deck), missing) <= EXACT_LIMIT:
        n = 0
        for extra in itertools.combinations(deck, missing):
            score(list(board) + list(extra), known)
            n += 1
    else:
        n = 0
        need = missing + 2 * len(hidden)
        total = samples or max(4000, min(24000, EVAL_BUDGET // len(seats)))
        while n < total:
            draw = rng.sample(deck, need)
            hole = dict(known)
            for i, s in enumerate(hidden):
                hole[s] = (draw[missing + 2 * i], draw[missing + 2 * i + 1])
            score(list(board) + draw[:missing], hole)
            n += 1
    return {s: (wins[s] / n, ties[s] / n) for s in seats}


def _comb(n: int, k: int) -> int:
    if k < 0 or k > n:
        return 0
    from math import comb
    return comb(n, k)
