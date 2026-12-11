"""Action formatter: convert strategy action names to engine Action objects."""
from models.action import Action, ActionType, fold, check, call, bet, raise_to, all_in


def format_action(
    action_name: str,
    pot: int,
    current_bet: int,
    min_raise: int,
    player_stack: int,
    player_current_bet: int,
    bb_amount: int,
    available: list[Action],
) -> Action:
    """Convert a strategy action name to an engine Action.

    Args:
        action_name: Strategy name like "bet_75", "call", "fold", "raise_50".
        pot: Current pot size in chips.
        current_bet: Highest bet in current round.
        min_raise: Minimum raise increment.
        player_stack: Player's remaining chips.
        player_current_bet: Player's current bet in this round.
        bb_amount: Big blind amount.
        available: List of legal actions from the engine.

    Returns:
        An Action that is legal (or closest legal match).
    """
    target = _compute_target_action(action_name, pot, current_bet, min_raise,
                                    player_stack, player_current_bet, bb_amount)

    # If stack can't cover the target, try all-in
    to_invest = _action_cost(target, player_current_bet)
    if to_invest > player_stack and target.type not in (ActionType.FOLD, ActionType.CHECK):
        target = all_in(player_stack + player_current_bet)

    # Standard sizes for plain "bet"/"raise" are used as-is when legal (the
    # engine only lists a min-raise and a pot-size raise to snap to)
    if action_name in ("bet", "raise", "threebet_oop") and target.type in (ActionType.BET, ActionType.RAISE):
        same = [a for a in available if a.type == target.type]
        if same and min(a.amount for a in same) <= target.amount < player_stack + player_current_bet:
            return target

    # Find the best match from available actions
    return _find_best_match(target, available, player_current_bet)


def _compute_target_action(
    action_name: str, pot: int, current_bet: int, min_raise: int,
    player_stack: int, player_current_bet: int, bb_amount: int,
) -> Action:
    """Compute the ideal Action from a strategy name."""
    if action_name == "fold":
        return fold()

    if action_name == "check":
        return check()

    if action_name == "call":
        to_call = current_bet - player_current_bet
        if to_call <= 0:
            return check()  # nothing to call (this used to become an all-in)
        return call(to_call)

    # bet_N: bet N% of pot (first bet in a round, current_bet == player_current_bet)
    if action_name.startswith("bet_"):
        pct = int(action_name[4:])
        amount = max(bb_amount, int(pot * pct / 100))
        return bet(amount)

    # raise_N: raise to current_bet + N% of pot
    if action_name.startswith("raise_"):
        pct = int(action_name[6:])
        raise_amount = max(min_raise, int(pot * pct / 100))
        total = current_bet + raise_amount
        return raise_to(total)

    # Plain "bet" / "raise" (what the preflop and postflop rules return):
    # use standard sizes. These used to fall through to check/fold below, so
    # bots silently folded every time their strategy said raise.
    if action_name == "threebet_oop":
        # Out-of-position 3-bet: ~4x the open (in position it's ~3x)
        return raise_to(max(int(current_bet * 4), current_bet + min_raise))

    if action_name in ("bet", "raise"):
        if current_bet == 0:
            return bet(max(bb_amount, int(pot * 0.66)))
        if current_bet <= bb_amount:
            # Unopened preflop pot: open to 2.5bb, plus 1bb per limper
            limpers_extra = max(0, pot - int(1.5 * bb_amount))
            total = int(2.5 * bb_amount) + limpers_extra
        else:
            mult = 3.0 if current_bet < 8 * bb_amount else 2.5
            total = int(current_bet * mult)
        total = max(total, current_bet + min_raise)
        return raise_to(total)

    # Unknown action: default to check/fold
    if current_bet > player_current_bet:
        return fold()
    return check()


def _action_cost(action: Action, player_current_bet: int) -> int:
    """How many chips a player must invest for this action."""
    if action.type == ActionType.FOLD:
        return 0
    if action.type == ActionType.CHECK:
        return 0
    if action.type == ActionType.CALL:
        return action.amount
    if action.type in (ActionType.BET, ActionType.RAISE, ActionType.ALL_IN):
        return max(0, action.amount - player_current_bet)
    return 0


def _find_best_match(target: Action, available: list[Action],
                     player_current_bet: int) -> Action:
    """Find the best matching legal action from the available list."""
    if not available:
        return target

    # Exact type+amount match
    for a in available:
        if a.type == target.type and a.amount == target.amount:
            return a

    # Same type, closest amount
    same_type = [a for a in available if a.type == target.type]
    if same_type:
        same_type.sort(key=lambda a: abs(a.amount - target.amount))
        return same_type[0]

    # Fallback mapping
    if target.type == ActionType.FOLD:
        folds = [a for a in available if a.type == ActionType.FOLD]
        if folds:
            return folds[0]
        checks = [a for a in available if a.type == ActionType.CHECK]
        if checks:
            return checks[0]

    if target.type == ActionType.CHECK:
        checks = [a for a in available if a.type == ActionType.CHECK]
        if checks:
            return checks[0]
        folds = [a for a in available if a.type == ActionType.FOLD]
        if folds:
            return folds[0]

    if target.type in (ActionType.BET, ActionType.RAISE):
        # Try any bet/raise, then all-in, then call
        bets_raises = [a for a in available if a.type in (ActionType.BET, ActionType.RAISE)]
        if bets_raises:
            bets_raises.sort(key=lambda a: abs(a.amount - target.amount))
            return bets_raises[0]
        all_ins = [a for a in available if a.type == ActionType.ALL_IN]
        if all_ins:
            return all_ins[0]
        calls = [a for a in available if a.type == ActionType.CALL]
        if calls:
            return calls[0]

    if target.type == ActionType.CALL:
        calls = [a for a in available if a.type == ActionType.CALL]
        if calls:
            return calls[0]
        all_ins = [a for a in available if a.type == ActionType.ALL_IN]
        if all_ins:
            return all_ins[0]

    if target.type == ActionType.ALL_IN:
        all_ins = [a for a in available if a.type == ActionType.ALL_IN]
        if all_ins:
            return all_ins[0]

    # Last resort: return first available
    return available[0]
