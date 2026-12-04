"""GTO-aligned fallback strategy for bot decisions.

This module provides hand-range-based decisions that follow
standard GTO preflop charts (based on PioSolver/GTO+ outputs).

GTO RANGES SOURCE:
- Opening ranges: Based on PioSolver 100bb 6-max solutions
- vs raise ranges: Based on GTO BB defense and IP calling ranges
- 3bet ranges: Based on GTO 3bet/4bet charts with proper frequencies
- vs all-in: Based on pot odds + GTO solver outputs

References:
- PioSolver commercial solver (https://piosolver.com/)
- GTO+ (https://www.gtoplus.com/)
- Upswing Poker GTO charts
- RunItOnce GTO preflop ranges

These ranges are derived from publicly available GTO solver outputs
and represent industry-standard Game Theory Optimal play for 100bb
stacks in 6-max No Limit Hold'em.

Key principles:
1. Facing a raise: only continue with hands that have +EV calls
2. Facing a 3bet: fold most hands, only continue with strong range
3. Facing a 4bet/all-in: extremely tight, only premiums continue
4. Open raising: follow standard GTO opening ranges by position
5. BB defense: defend wide vs opens, fold vs large bets with weak hands
6. Mixed strategies: Proper GTO frequencies (not just in-range/out-of-range)
"""
import random
from treys import Card
from engine.evaluator import equity_montecarlo


def _hand_key(hand: tuple[int, int]) -> str:
    """Convert a hand to a standard key like 'AKs', 'TT', 'J9o'."""
    c1, c2 = hand
    r1 = Card.int_to_str(c1)
    r2 = Card.int_to_str(c2)

    rank1, suit1 = r1[0], r1[1]
    rank2, suit2 = r2[0], r2[1]

    rank_order = '23456789TJQKA'
    if rank_order.index(rank1) < rank_order.index(rank2):
        rank1, rank2 = rank2, rank1
        suit1, suit2 = suit2, suit1

    if rank1 == rank2:
        return rank1 + rank2

    suited = "s" if suit1 == suit2 else "o"
    return rank1 + rank2 + suited


# --- GTO Opening Ranges by Position (6-max) ---
# Based on PioSolver 100bb 6-max solutions

# UTG: ~20% opening range (tightest position)
_OPEN_UTG = {
    # Pairs: 88+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88",
    # Suited: AKs, AQs, AJs, KQs, KJs, QJs, JTs, T9s, 98s
    "AKs", "AQs", "AJs", "KQs", "KJs", "QJs", "JTs", "T9s", "98s",
    # Offsuit: AKo, AQo, KQo
    "AKo", "AQo", "KQo",
}

# MP (UTG+1/LJ): ~24% opening range
_OPEN_MP = {
    # Pairs: 66+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66",
    # Suited: AKs-A9s, KQs-K9s, QJs-Q9s, JTs-J9s, T9s, 98s, 87s
    "AKs", "AQs", "AJs", "ATs", "A9s",
    "KQs", "KJs", "KTs", "K9s",
    "QJs", "QTs", "Q9s",
    "JTs", "J9s",
    "T9s",
    "98s", "87s",
    # Offsuit: AKo-AJo, KQo-KJo
    "AKo", "AQo", "AJo",
    "KQo", "KJo",
}

# CO: ~33% opening range
_OPEN_CO = {
    # Pairs: 55+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66", "55",
    # Suited: AKs-A2s, KQs-K7s, QJs-Q8s, JTs-J8s, T9s-T8s, 98s-87s, 76s, 65s
    "AKs", "AQs", "AJs", "ATs", "A9s", "A8s", "A7s", "A6s", "A5s", "A4s", "A3s", "A2s",
    "KQs", "KJs", "KTs", "K9s", "K8s", "K7s",
    "QJs", "QTs", "Q9s", "Q8s",
    "JTs", "J9s", "J8s",
    "T9s", "T8s",
    "98s", "97s",
    "87s", "86s",
    "76s", "75s",
    "65s",
    # Offsuit: AKo-A9o, KQo-KTo, QJo
    "AKo", "AQo", "AJo", "ATo", "A9o",
    "KQo", "KJo", "KTo",
    "QJo",
}

# BTN: ~50% opening range (widest position)
_OPEN_BTN = {
    # Pairs: 22+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66", "55", "44", "33", "22",
    # Suited: AKs-A2s, KQs-K2s, QJs-Q7s, JTs-J7s, T9s-T7s, 98s-86s, 87s-76s, 76s-65s, 65s-54s
    "AKs", "AQs", "AJs", "ATs", "A9s", "A8s", "A7s", "A6s", "A5s", "A4s", "A3s", "A2s",
    "KQs", "KJs", "KTs", "K9s", "K8s", "K7s", "K6s", "K5s", "K4s", "K3s", "K2s",
    "QJs", "QTs", "Q9s", "Q8s", "Q7s",
    "JTs", "J9s", "J8s", "J7s",
    "T9s", "T8s", "T7s",
    "98s", "97s", "96s",
    "87s", "86s", "85s",
    "76s", "75s",
    "65s", "64s",
    "54s",
    # Offsuit: AKo-A7o, KQo-K9o, QJo-QTo, JTo
    "AKo", "AQo", "AJo", "ATo", "A9o", "A8o", "A7o",
    "KQo", "KJo", "KTo", "K9o",
    "QJo", "QTo",
    "JTo",
}

# SB: ~40% opening range (slightly tighter than BTN due to OOP postflop)
_OPEN_SB = {
    # Pairs: 22+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66", "55", "44", "33", "22",
    # Suited: AKs-A2s, KQs-K5s, QJs-Q8s, JTs-J8s, T9s-T8s, 98s, 87s, 76s
    "AKs", "AQs", "AJs", "ATs", "A9s", "A8s", "A7s", "A6s", "A5s", "A4s", "A3s", "A2s",
    "KQs", "KJs", "KTs", "K9s", "K8s", "K7s", "K6s", "K5s", "K4s",
    "QJs", "QTs", "Q9s", "Q8s",
    "JTs", "J9s", "J8s",
    "T9s", "T8s",
    "98s", "87s",
    "76s",
    # Offsuit: AKo-A9o, KQo-KJo, QJo
    "AKo", "AQo", "AJo", "ATo", "A9o",
    "KQo", "KJo", "KTo",
    "QJo",
}

# BB does not "open" - BB defends vs opens or checks
_OPEN_BB = set()

_OPEN_RANGES = {
    "UTG": _OPEN_UTG, "UTG+1": _OPEN_MP,
    "LJ": _OPEN_MP, "HJ": _OPEN_CO,
    "MP": _OPEN_MP, "CO": _OPEN_CO,
    "BTN": _OPEN_BTN, "SB": _OPEN_SB, "BB": _OPEN_BB,
}


# --- GTO Calling Ranges vs Raises by Position ---
# Based on GTO BB defense and IP calling ranges

# BB defense: very wide (~38% defense range, 65 hands)
_VS_RAISE_BB = {
    # Pairs: 22+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66", "55", "44", "33", "22",
    # Suited: AKs-A2s, KQs-K2s, QJs-Q8s, JTs-J8s, T9s-T7s, 98s-97s, 87s-86s, 76s-75s, 65s-64s, 54s-53s, 43s
    "AKs", "AQs", "AJs", "ATs", "A9s", "A8s", "A7s", "A6s", "A5s", "A4s", "A3s", "A2s",
    "KQs", "KJs", "KTs", "K9s", "K8s", "K7s", "K6s", "K5s", "K4s", "K3s", "K2s",
    "QJs", "QTs", "Q9s", "Q8s",
    "JTs", "J9s", "J8s",
    "T9s", "T8s", "T7s",
    "98s", "97s",
    "87s", "86s",
    "76s", "75s",
    "65s", "64s",
    "54s", "53s",
    "43s",
    # Offsuit: AKo-A9o, KQo-KJo, QJo
    "AKo", "AQo", "AJo", "ATo", "A9o",
    "KQo", "KJo",
    "QJo",
}

# SB defense: tighter than BB (~21% defense range, 35 hands)
_VS_RAISE_SB = {
    # Pairs: 44+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66", "55", "44",
    # Suited: AKs-A4s, KQs-K9s, QJs-QTs, JTs, T9s, 98s
    "AKs", "AQs", "AJs", "ATs", "A9s", "A8s", "A7s", "A6s", "A5s", "A4s",
    "KQs", "KJs", "KTs", "K9s",
    "QJs", "QTs",
    "JTs",
    "T9s",
    "98s",
    # Offsuit: AKo-ATo, KQo
    "AKo", "AQo", "AJo", "ATo",
    "KQo",
}

# IP (BTN/CO) calling range vs early position open: tight (~10% defense range, 17 hands)
_VS_RAISE_IP = {
    # Pairs: 77+
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77",
    # Suited: AKs-ATs, KQs-KJs, QJs
    "AKs", "AQs", "AJs", "ATs",
    "KQs", "KJs",
    "QJs",
    # Offsuit: AKo-AQo
    "AKo", "AQo",
    # Added: hands CO/BTN routinely continue with vs a single open
    "66", "55", "KTs", "QTs", "JTs", "T9s", "98s", "A5s", "A4s",
    "KQo", "AJo",
}


# --- GTO vs 3bet Continue Ranges by Position ---
# Based on GTO solver outputs for 100bb stacks

# UTG vs 3bet: tightest (value only)
_VS_3BET_UTG = {"AA", "KK", "QQ", "JJ", "AKs", "AKo", "AQs"}

# MP vs 3bet: slightly wider (value only)
_VS_3BET_MP = {"AA", "KK", "QQ", "JJ", "TT", "AKs", "AKo", "AQs", "KQs"}

# CO vs 3bet: IP advantage (value only)
_VS_3BET_CO = {"AA", "KK", "QQ", "JJ", "TT", "99", "AKs", "AKo", "AQs", "AJs", "KQs", "AQo"}

# SB vs 3bet: OOP penalty (value only)
_VS_3BET_SB = {"AA", "KK", "QQ", "JJ", "TT", "AKs", "AKo", "AQs"}

# BTN vs 3bet: IP advantage (value only)
_VS_3BET_BTN = {"AA", "KK", "QQ", "JJ", "TT", "99", "AKs", "AKo", "AQs", "AJs", "KQs", "AQo", "ATs", "KJs"}

# BB vs 3bet: widest (11 hands, pot odds + IP)
# Value hands + bluff hands (A-xs for light 4bets)
_VS_3BET_BB = {
    # Value: AA, KK, QQ, JJ, TT, 99, AKs, AQs
    "AA", "KK", "QQ", "JJ", "TT", "99", "AKs", "AQs",
    # Bluff: A5s-A2s for light 4bets
    "A5s", "A4s", "A3s", "A2s",
}

_VS_3BET_RANGES = {
    "UTG": _VS_3BET_UTG,
    "UTG+1": _VS_3BET_MP,
    "LJ": _VS_3BET_MP,
    "MP": _VS_3BET_MP,
    "HJ": _VS_3BET_CO,
    "CO": _VS_3BET_CO,
    "SB": _VS_3BET_SB,
    "BB": _VS_3BET_BB,
    "BTN": _VS_3BET_BTN,  # BTN has own vs 3bet range
}


# --- GTO 3bet Ranges by Position with Proper Frequencies ---
# Format: {position: {hand_type: (3bet%, call%, fold%)}}
# hand_type: "premium", "strong", "medium", "bluff", "connector", "gapper"

# --- GTO 3bet Ranges with Proper Hand Classification ---
# Hand sets for proper classification

# Premium: Always raise/3bet, can 4bet light
_3BET_PREMIUM = {"AA", "KK", "QQ", "AKs"}

# Strong: Mostly raise/3bet, sometimes call
_3BET_STRONG = {"JJ", "TT", "AKo", "AQs", "AJs", "KQs"}

# Medium: Mixed strategy
_3BET_MEDIUM = {"99", "88", "AQo", "ATs", "A9s", "KJs", "KTs", "QJs"}

# Bluff: Best blockers for 3bet/4bet (A-xs blocks AA/AK, suited connectors)
_3BET_BLUFF = {
    "A5s", "A4s", "A3s", "A2s",  # Best blockers for light 4bets
    "K9s", "Q9s", "J9s", "T8s", "97s", "86s",  # Equity bluffs with playability
}

# Connectors: Suited connectors with good postflop playability
_3BET_CONNECTOR = {
    "KQs", "QJs", "JTs", "T9s", "98s", "87s", "76s", "65s",
    "KJo", "QJo", "JTo", "T9o",
}

# Gappers: One-gap suited hands
_3BET_GAPPER = {"K9s", "Q9s", "J9s", "T8s", "97s", "86s"}

# 3bet frequency by position and hand type
# Based on GTO solver outputs:
# - Value hands (in VS_4BET_CONTINUE): 80% 4bet, 20% call
# - Bluff hands (A5s-A2s, blockers): 40% 4bet, 30% call, 30% fold
# - Continue but not value: 80% call, 20% fold

_3BET_FREQUENCIES = {
    # UTG facing MP/CO 3bet: tightest, only value hands
    "UTG": {
        "premium": (0.80, 0.20, 0.00),      # AA/KK/QQ/AKs: 80% 4bet, 20% call
        "strong": (0.50, 0.40, 0.10),       # JJ/TT: 50% 4bet, 40% call, 10% fold
        "medium": (0.20, 0.70, 0.10),       # AQs: 20% 4bet, 70% call, 10% fold
        "bluff": (0.35, 0.35, 0.30),       # A5s-A2s: 35% 4bet, 35% call, 30% fold
        "connector": (0.00, 0.80, 0.20),      # KQs: 80% call, 20% fold
        "gapper": (0.00, 0.80, 0.20),      # T8s, etc: 80% call, 20% fold
    },
    # MP vs CO 3bet: slightly wider
    "MP": {
        "premium": (0.80, 0.20, 0.00),      # AA/KK/QQ/AKs: 80% 4bet, 20% call
        "strong": (0.60, 0.35, 0.05),       # JJ/TT: 60% 4bet, 35% call, 5% fold
        "medium": (0.30, 0.65, 0.05),       # AQs: 30% 4bet, 65% call, 5% fold
        "bluff": (0.40, 0.30, 0.30),       # A5s-A2s: 40% 4bet, 30% call, 30% fold
        "connector": (0.10, 0.75, 0.15),      # KQs/QJs: 10% 4bet, 75% call, 15% fold
        "gapper": (0.00, 0.80, 0.20),      # T8s, etc: 80% call, 20% fold
    },
    # CO vs BTN 3bet: IP advantage, more aggressive
    "CO": {
        "premium": (0.80, 0.20, 0.00),      # AA/KK/QQ/JJ/TT/AKs: 80% 4bet, 20% call
        "strong": (0.70, 0.25, 0.05),       # TT: 70% 4bet, 25% call, 5% fold
        "medium": (0.40, 0.55, 0.05),       # AQs: 40% 4bet, 55% call, 5% fold
        "bluff": (0.45, 0.30, 0.25),       # A5s-A2s: 45% 4bet, 30% call, 25% fold
        "connector": (0.15, 0.70, 0.15),      # KQs/QJs/JTs: 15% 4bet, 70% call, 15% fold
        "gapper": (0.05, 0.80, 0.15),      # T8s, etc: 5% 4bet, 80% call, 15% fold
    },
    # SB vs MP/CO 3bet: OOP penalty, less 4bet
    "SB": {
        "premium": (0.75, 0.25, 0.00),      # AA/KK/QQ/JJ/AKs: 75% 4bet, 25% call
        "strong": (0.50, 0.40, 0.10),       # TT: 50% 4bet, 40% call, 10% fold
        "medium": (0.25, 0.60, 0.15),       # AQs: 25% 4bet, 60% call, 15% fold
        "bluff": (0.35, 0.30, 0.35),       # A5s-A2s: 35% 4bet, 30% call, 35% fold
        "connector": (0.05, 0.75, 0.20),      # KQs/QJs/JTs: 5% 4bet, 75% call, 20% fold
        "gapper": (0.00, 0.80, 0.20),      # T8s, etc: 80% call, 20% fold
    },
    # BB vs MP/CO 3bet: widest (pot odds + IP)
    "BB": {
        "premium": (0.80, 0.20, 0.00),      # AA/KK/QQ/JJ/TT/99/AKs/AQs: 80% 4bet, 20% call
        "strong": (0.60, 0.35, 0.05),       # TT/AQs: 60% 4bet, 35% call, 5% fold
        "medium": (0.35, 0.55, 0.10),       # 99/AQo: 35% 4bet, 55% call, 10% fold
        "bluff": (0.50, 0.35, 0.15),       # A5s-A2s: 50% 4bet, 35% call, 15% fold (active blocker)
        "connector": (0.20, 0.65, 0.15),      # KQs/QJs/JTs/T9s: 20% 4bet, 65% call, 15% fold
        "gapper": (0.10, 0.75, 0.15),      # 98s/87s: 10% 4bet, 75% call, 15% fold
    },
    # BTN vs 3bet: similar to CO
    "BTN": {
        "premium": (0.80, 0.20, 0.00),
        "strong": (0.70, 0.25, 0.05),
        "medium": (0.40, 0.55, 0.05),
        "bluff": (0.45, 0.30, 0.25),
        "connector": (0.15, 0.70, 0.15),
        "gapper": (0.05, 0.80, 0.15),
    },
}


# --- BB vs Raise Frequencies by Hand Type ---
# BB defends with proper mixed strategy
# Based on GTO solver outputs: BB defends ~38% vs steals, ~45% vs opens

_BB_VS_RAISE_FREQUENCIES = {
    # Premium: 80% 3bet, 15% call, 5% fold (maximize value IP)
    "premium": (0.80, 0.15, 0.05),
    # Strong: 60% 3bet, 35% call, 5% fold
    "strong": (0.60, 0.35, 0.05),
    # Medium: 30% 3bet, 60% call, 10% fold
    "medium": (0.30, 0.60, 0.10),
    # Bluff: 35% 3bet (light), 40% call, 25% fold
    "bluff": (0.35, 0.40, 0.25),
    # Connector: 25% 3bet, 55% call, 20% fold
    "connector": (0.25, 0.55, 0.20),
    # Gapper: 15% 3bet, 35% call, 50% fold
    "gapper": (0.15, 0.35, 0.50),
    # Weak: 5% 3bet, 20% call, 75% fold
    "weak": (0.05, 0.20, 0.75),
}

# SB vs Raise Frequencies (OOP penalty, tighter than BB)
_SB_VS_RAISE_FREQUENCIES = {
    # Premium: 70% 3bet, 25% call, 5% fold (OOP, less 3bet)
    "premium": (0.70, 0.25, 0.05),
    # Strong: 50% 3bet, 40% call, 10% fold
    "strong": (0.50, 0.40, 0.10),
    # Medium: 20% 3bet, 55% call, 25% fold
    "medium": (0.20, 0.55, 0.25),
    # Bluff: 25% 3bet, 35% call, 40% fold
    "bluff": (0.25, 0.35, 0.40),
    # Connector: 15% 3bet, 40% call, 45% fold
    "connector": (0.15, 0.40, 0.45),
    # Gapper: 10% 3bet, 25% call, 65% fold
    "gapper": (0.10, 0.25, 0.65),
    # Weak: 3% 3bet, 15% call, 82% fold
    "weak": (0.03, 0.15, 0.82),
}

# IP vs Raise Frequencies (tighter, no pot odds)
_IP_VS_RAISE_FREQUENCIES = {
    # Premium: 70% 3bet, 20% call, 10% fold
    "premium": (0.70, 0.20, 0.10),
    # Strong: 55% 3bet, 30% call, 15% fold
    "strong": (0.55, 0.30, 0.15),
    # Medium: 35% 3bet, 45% call, 20% fold
    "medium": (0.35, 0.45, 0.20),
    # Bluff: 30% 3bet, 30% call, 40% fold
    "bluff": (0.30, 0.30, 0.40),
    # Connector: 30% 3bet, 40% call, 30% fold
    "connector": (0.30, 0.40, 0.30),
    # Gapper: 20% 3bet, 25% call, 55% fold
    "gapper": (0.20, 0.25, 0.55),
    # Weak: 10% 3bet, 20% call, 70% fold
    "weak": (0.10, 0.20, 0.70),
}


# --- GTO 4bet Ranges ---
# Based on GTO solver outputs for 100bb+ stacks

# vs 4bet continue range
_VS_4BET_CONTINUE = {
    # Only absolute premiums: AA, KK, QQ, AKs, AKo
    "AA", "KK", "QQ", "AKs", "AKo",
}

# vs 100bb all-in continue range
# Based on pot odds: need ~32% equity to call 100bb vs 100bb
# AK has ~40-42% equity vs AA/KK/QQ, so AK is +EV call
_VS_ALLIN_CONTINUE = {
    "AA", "KK", "QQ", "AKs", "AKo",
}


def _is_in_range(hand_name: str, range_set: set[str]) -> bool:
    """Check if a hand is in a given range set."""
    return hand_name in range_set


def position_adjustment(raise_freq: float, position_name: str, facing_raise: bool) -> float:
    """Adjust raise frequency based on position and situation."""
    position_mult = {
        'UTG': 0.7, 'UTG+1': 0.75, 'LJ': 0.8, 'HJ': 0.9,
        'CO': 1.1, 'BTN': 1.2, 'SB': 0.85, 'BB': 0.9,
        'BTN/SB': 1.0,
    }
    mult = position_mult.get(position_name, 1.0)
    if facing_raise:
        mult *= 0.6
    return min(1.0, raise_freq * mult)


def postflop_decision(equity: float, pot_odds: float, is_aggressor: bool,
                      spr: float, board_texture: str = "neutral") -> dict[str, float]:
    """Return action probabilities for postflop play based on equity vs pot odds."""
    if equity > 0.75:
        if spr < 3:
            return {"raise": 0.8, "call": 0.2, "fold": 0.0}
        return {"raise": 0.6, "call": 0.4, "fold": 0.0}

    if equity > 0.6:
        if is_aggressor:
            return {"raise": 0.5, "call": 0.5, "fold": 0.0}
        return {"raise": 0.3, "call": 0.6, "fold": 0.1}

    if equity > pot_odds + 0.1:
        if is_aggressor and equity > 0.45:
            return {"raise": 0.2, "call": 0.7, "fold": 0.1}
        return {"raise": 0.05, "call": 0.75, "fold": 0.2}

    if equity > pot_odds:
        return {"raise": 0.0, "call": 0.6, "fold": 0.4}

    if equity > pot_odds - 0.1:
        if is_aggressor:
            return {"raise": 0.1, "call": 0.3, "fold": 0.6}
        return {"raise": 0.0, "call": 0.2, "fold": 0.8}

    return {"raise": 0.0, "call": 0.05, "fold": 0.95}


# --- Level 3 fallback rules for DecisionEngine ---

_PREMIUM_HANDS = {"AA", "KK", "QQ", "AKs"}
_STRONG_HANDS = {"JJ", "TT", "AQs", "AKo", "AJs", "KQs"}
_MEDIUM_HANDS = {
    "99", "88", "77", "ATs", "A9s", "A8s", "A5s",
    "KTs", "K9s", "QJs", "QTs", "JTs", "J9s", "T9s", "98s",
}
_OVERPAIRS = {"AA", "KK", "QQ"}


def _classify_hand(hand_name: str) -> str:
    """Classify hand for frequency lookup."""
    # Premium hands - always raise/3bet
    if hand_name in _3BET_PREMIUM:
        return "premium"

    # Strong hands - mostly raise/3bet
    if hand_name in _3BET_STRONG:
        return "strong"

    # Medium hands - mixed strategy
    if hand_name in _3BET_MEDIUM:
        return "medium"

    # Bluff hands - best blockers
    if hand_name in _3BET_BLUFF:
        return "bluff"

    # Suited connectors - playability postflop
    if hand_name in {"KQs", "QJs", "JTs", "T9s", "98s", "87s", "76s", "65s"}:
        return "connector"

    # Suited gappers
    if hand_name in _3BET_GAPPER:
        return "gapper"

    # Offsuit connectors
    if hand_name in {"KJo", "QJo", "JTo", "T9o"}:
        return "connector"

    # Suited broadway (not already classified)
    if hand_name.endswith("s") and hand_name[0] in "AKQJT" and len(hand_name) == 3:
        return "medium"

    # Pairs (not premium/strong)
    if hand_name[0] == hand_name[1]:  # pairs like TT, 99
        rank_val = {"A": 14, "K": 13, "Q": 12, "J": 11, "T": 10}
        rank = rank_val.get(hand_name[0], int(hand_name[0]) if hand_name[0].isdigit() else 0)
        if rank >= 7:  # 77+
            return "medium"
        return "weak"

    return "weak"


def _get_vs_raise_frequencies(position: str, hand_type: str) -> tuple[float, float, float]:
    """Get raise, call, fold frequencies for a position and hand type."""
    if position == "BB":
        freqs = _BB_VS_RAISE_FREQUENCIES.get(hand_type, (0.0, 0.0, 1.0))
    elif position == "SB":
        freqs = _SB_VS_RAISE_FREQUENCIES.get(hand_type, (0.0, 0.0, 1.0))
    elif position in ("CO", "HJ", "MP", "UTG+1", "LJ", "BTN"):
        freqs = _IP_VS_RAISE_FREQUENCIES.get(hand_type, (0.0, 0.0, 1.0))
    else:  # UTG
        freqs = _IP_VS_RAISE_FREQUENCIES.get(hand_type, (0.0, 0.0, 1.0))

    return freqs


def _get_vs_3bet_frequencies(position: str, hand_type: str) -> tuple[float, float, float]:
    """Get 3bet, call, fold frequencies for a position and hand type."""
    pos_freqs = _3BET_FREQUENCIES.get(position, _3BET_FREQUENCIES["BB"])
    r_3bet, call, fold = pos_freqs.get(hand_type, (0.0, 1.0))

    return r_3bet, call, fold


def _continue(raise_freq: float, call_freq: float) -> dict[str, float]:
    """Mix between raising and calling only. A hand that is in the continue
    range should not also fold part of the time (that just burns equity)."""
    total = raise_freq + call_freq
    if total <= 0:
        return {"call": 1.0, "raise": 0.0, "fold": 0.0}
    return {"raise": raise_freq / total, "call": call_freq / total, "fold": 0.0}


def basic_preflop_rules(hand_name: str, position: str = "",
                        facing_raise: bool = False,
                        bet_ratio: float = 0.0) -> dict[str, float]:
    """Level 3 preflop fallback: GTO-aligned strategy with proper mixed frequencies.

    Args:
        hand_name: Hand key like 'AKs', 'TT', 'J2o'
        position: Position name
        facing_raise: Whether facing a raise
        bet_ratio: current_bet / bb ratio (0=open, 3-5=std raise, 10+=large/4bet, 50+=allin)

    Returns: action probability dict like {"raise": 0.8, "call": 0.2, "fold": 0.0}.
    """
    # === Facing an all-in (bet_ratio >= 50 = 50bb+ shove) ===
    if bet_ratio >= 50:
        if hand_name in _VS_ALLIN_CONTINUE:
            return {"call": 1.0, "fold": 0.0}
        return {"fold": 1.0}

    # === Facing a 4bet (bet_ratio >= 15) ===
    if bet_ratio >= 15:
        if hand_name in _VS_4BET_CONTINUE:
            return {"call": 0.7, "raise": 0.3, "fold": 0.0}
        return {"fold": 1.0}

    # === Facing a 3bet (bet_ratio >= 8) ===
    if bet_ratio >= 8:
        # Check if hand is in the position's vs-3bet continue range
        vs_3bet_range = _VS_3BET_RANGES.get(position, _VS_3BET_BB)
        if not _is_in_range(hand_name, vs_3bet_range):
            return {"fold": 1.0}

        hand_type = _classify_hand(hand_name)

        # Get position-specific 3bet frequencies
        r_3bet, call, fold = _get_vs_3bet_frequencies(position, hand_type)
        return _continue(r_3bet, call)

    # === Facing a standard raise (bet_ratio 2-8) ===
    if facing_raise or bet_ratio >= 2:
        hand_type = _classify_hand(hand_name)

        # First check if hand is in the position's vs-raise range
        in_range = False
        if position == "BB":
            in_range = _is_in_range(hand_name, _VS_RAISE_BB)
        elif position == "SB":
            in_range = _is_in_range(hand_name, _VS_RAISE_SB)
        else:  # UTG/MP/CO/BTN or unknown position
            in_range = _is_in_range(hand_name, _VS_RAISE_IP)

        if not in_range:
            return {"fold": 1.0}

        # Get position-specific raise frequencies
        r_raise, call, fold = _get_vs_raise_frequencies(position, hand_type)
        return _continue(r_raise, call)

    # === Open raising (no raise in front) ===
    open_range = _OPEN_RANGES.get(position, _OPEN_UTG)
    if _is_in_range(hand_name, open_range):
        # Hands in the opening range are opened (raised) every time. The old
        # rules folded up to 40% and open-limped 10% of in-range hands, which
        # is not how solver strategies play 6-max.
        return {"raise": 1.0, "call": 0.0, "fold": 0.0}

    # Hand not in open range: fold
    # Exception: BB checks when facing no raise
    if position == "BB" and bet_ratio <= 1.0:
        return {"check": 1.0, "fold": 0.0}

    return {"fold": 1.0}


def basic_postflop_rules(hand: tuple[int, int] | None, board: list[int] | None = None,
                         board_texture: str = "", is_ip: bool = True,
                         pot: int = 0, to_call: int = 0,
                         hero_stack: int = 0,
                         use_equity: bool = False) -> dict[str, float]:
    """Level 3 postflop fallback: GTO-aligned strategy with mixed frequencies.

    Args:
        hand: Hero's hole cards (treys ints)
        board: Community cards (treys ints)
        board_texture: For backward compatibility (deprecated)
        is_ip: In position or out of position
        pot: Current pot size
        to_call: Amount to call (0 if not facing bet)
        hero_stack: Hero's remaining stack
        use_equity: If True, use Monte Carlo equity calculation (slower but more accurate)

    Returns:
        Dict mapping action names to probabilities (sum = 1.0)
        Actions: bet_75, bet_50, bet_33, check, call, raise, fold
    """
    # Handle None values
    if hand is None:
        return {"fold": 1.0}

    # Convert hand name strings for backward compatibility
    from engine.deck import card_pretty
    hand_str = " ".join([card_pretty(hand[0]), card_pretty(hand[1])])

    # Import postflop GTO module
    try:
        from bot.postflop_gto import postflop_decision

        # Determine street
        if board is None or len(board) == 0:
            # Shouldn't reach here for postflop
            return {"check": 1.0}
        elif len(board) == 3:
            street = "flop"
        elif len(board) == 4:
            street = "turn"
        elif len(board) == 5:
            street = "river"
        else:
            street = "flop"

        # Use GTO postflop decision
        facing_bet = to_call > 0
        frequencies = postflop_decision(
            hand=hand,
            board=board,
            is_ip=is_ip,
            facing_bet=facing_bet,
            pot=pot,
            to_call=to_call,
            hero_stack=hero_stack,
            use_equity=use_equity,
        )

        return frequencies

    except ImportError:
        # Fallback to simple rule-based strategy if postflop_gto not available
        return _simple_postflop_fallback(hand_str, is_ip)


def _simple_postflop_fallback(hand_name: str, is_ip: bool = True) -> dict[str, float]:
    """Simple rule-based postflop strategy (fallback if postflop_gto unavailable)."""
    if hand_name in _OVERPAIRS:
        return {"bet_75": 0.5, "bet_50": 0.2, "check": 0.3}

    if hand_name in _STRONG_HANDS or hand_name in _PREMIUM_HANDS:
        if is_ip:
            return {"bet_50": 0.4, "bet_75": 0.2, "check": 0.4}
        return {"check": 0.4, "bet_50": 0.3, "call": 0.3}

    if hand_name in _MEDIUM_HANDS:
        if is_ip:
            return {"check": 0.6, "bet_33": 0.3, "bet_50": 0.1}
        return {"check": 0.5, "fold": 0.3, "call": 0.2}

    # Weak
    if is_ip:
        return {"check": 0.8, "bet_33": 0.2}
    return {"check": 0.6, "fold": 0.4}
