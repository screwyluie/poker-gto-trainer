"""GTO hints for a person's decision: preflop charts, then TexasSolver postflop.

Same logic the desktop app used, without Qt.
"""
from __future__ import annotations

import logging

from engine.deck import card_str

log = logging.getLogger(__name__)

_LABELS = {"open_raise": "open", "vs_raise": "vs raise", "vs_3bet": "vs 3-bet",
           "4bet": "vs 4-bet", "allin": "vs all-in"}


def gto_hint(engine, player, available, postflop_hint, model=None) -> dict | None:
    if not available:
        return None
    try:
        from bot.preflop_ranges import preflop_strategy, raiser_position
        from bot.strategy_query import build_query
        state = engine.state
        query = build_query(state, player, engine.get_position_name(player.seat))
        if query.street != "preflop":
            return postflop_hint(player)
        from bot.decision_engine import facing_shove_advice, short_stack_advice
        short = short_stack_advice(state, player, query.hand_name,
                                   engine.get_position_name(player.seat), detail=True)
        if short and not facing_shove_advice(state, player, query.hand_name, model):
            advice, info = short
            names = {"all_in": "all-in", "raise": "raise to 2bb"}
            strategy = {names.get(a, a): f for a, f in advice.items() if f > 0}
            depth = (f"{info['eff_bb']:.0f}bb effective ({info['short_name']} can only put in "
                     f"{info['eff_bb']:.1f}bb, so that's all that's at stake)" if info.get("you_cover")
                     else f"Short stack ({info['eff_bb']:.0f}bb)")
            if info["kind"] == "open":
                why = (f"{depth}: play the top ~{info['width']:.0f}% from here, "
                       + ("all-in or fold" if info["eff_bb"] <= 8 else
                          "raise small; all-in only with the strongest" if info["eff_bb"] <= 12 else "raise small"))
            else:
                why = (f"{info['eff_bb']:.0f}bb vs {info['opener']}'s open (~{info['opener_width']:.0f}% range): "
                       "call, re-shove or fold, whichever wins the most chips")
            return {"strategy": strategy, "recommended_action": max(strategy, key=strategy.get),
                    "hand_name": query.hand_name, "source": why}
        shove = facing_shove_advice(state, player, query.hand_name, model, detail=True)
        if shove:
            advice, info = shove
            strategy = {a: f for a, f in advice.items() if f > 0}
            return {
                "strategy": strategy,
                "recommended_action": max(strategy, key=strategy.get),
                "hand_name": query.hand_name,
                "source": (f"Push/fold: {info['equity'] * 100:.0f}% equity vs {info['shover']}'s "
                           f"~{info['width']:.0f}% shoving range; need {info['need'] * 100:.0f}%"
                           + (f" (+ margin for {info['behind']} still to act)" if info["behind"] else "")),
            }
        raiser = raiser_position(state) if query.scenario != "open_raise" else ""
        strategy = preflop_strategy(query.hand_name, query.position, query.scenario, raiser)
        strategy = {a: f for a, f in strategy.items() if f > 0}
        if not strategy:
            return None
        src = f"Preflop chart: {query.position} {_LABELS.get(query.scenario, query.scenario)}"
        if raiser:
            src += f" from {raiser}"
        return {
            "strategy": strategy,
            "recommended_action": max(strategy, key=strategy.get),
            "hand_name": query.hand_name,
            "source": src,
        }
    except Exception:
        log.exception("preflop hint failed")
        return None


def make_library(live_solver):
    from strategy.postflop_library import PostflopLibrary
    return PostflopLibrary(live=live_solver)


def postflop_hint(library, engine, player, action_log, resolve=False) -> dict | None:
    """resolve: allow re-solving a live street for an off-tree bet size (for
    people, who wait for the result; bots decide right away and don't)."""
    """Solver hint from the pre-solved flops plus live turn/river solves."""
    try:
        state = engine.state
        active = [p for p in state.players if p.is_active]
        eff = min(p.stack + p.current_bet for p in active) / state.bb_amount
        in_log = {e["seat"] for e in action_log}
        two = [p for p in active if p.seat in in_log]
        eff_chips = min(p.stack + p.current_bet for p in (two or active))
        hint = library.lookup(
            action_log, player.seat, [card_str(c) for c in player.hand],
            [card_str(c) for c in state.community_cards],
            pot_now=state.pot, current_bet=state.current_bet,
            hero_stack=player.stack, eff_stack_bb=eff,
            hand_id=state.hand_number,
            street_pot=state.pot - sum(p.current_bet for p in state.players),
            eff_stack=eff_chips,
            resolve=resolve,
        )
        if hint and hint.get("ev") is not None:
            hint = {k: v for k, v in hint.items() if k != "ev"}
        return hint
    except Exception:
        log.exception("postflop hint failed")
        return None
