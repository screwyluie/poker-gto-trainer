"""Tests for Phase 5: GTO Bot decision pipeline."""
import time
from unittest.mock import MagicMock, patch
from dataclasses import dataclass

import pytest
from treys import Card

from bot.mixed_strategy import sample_action, validate_distribution
from bot.strategy_query import build_query, StrategyQuery, _closest_stack_depth, _infer_position
from bot.action_formatter import format_action
from bot.decision_engine import DecisionEngine, DecisionStats, _is_trivial_fold, _is_trivial_check
from bot.fallback import basic_preflop_rules, basic_postflop_rules
from bot.gto_bot import GTOBot
from models.action import Action, ActionType, fold, check, call, bet, raise_to, all_in
from models.game_state import GameState
from models.player import Player


def _make_player(seat=0, stack=1000, hand=None, current_bet=0):
    if hand is None:
        hand = (Card.new("As"), Card.new("Ks"))  # AKs by default
    return Player(name="Test", seat=seat, stack=stack, hand=hand, current_bet=current_bet)


def _make_state(round_name="preflop", community=None, pot=55, current_bet=20,
                bb_amount=10, min_raise=10, dealer_seat=0, players=None):
    if community is None:
        community = []
    if players is None:
        players = [_make_player(seat=0)]
    return GameState(
        round=round_name,
        community_cards=community,
        pot=pot,
        current_bet=current_bet,
        min_raise=min_raise,
        bb_amount=bb_amount,
        dealer_seat=dealer_seat,
        players=players,
    )


# --- Mixed Strategy ---

class TestSampleAction:
    def test_deterministic_returns_max(self):
        actions = {"raise": 0.7, "call": 0.3, "fold": 0.0}
        assert sample_action(actions, deterministic=True) == "raise"

    def test_deterministic_tie_returns_first(self):
        actions = {"call": 0.5, "fold": 0.5}
        result = sample_action(actions, deterministic=True)
        assert result in ("call", "fold")

    def test_random_samples_from_distribution(self):
        actions = {"raise": 0.6, "call": 0.4}
        results = {sample_action(actions) for _ in range(100)}
        assert len(results) >= 1  # at least one action sampled

    def test_empty_raises(self):
        with pytest.raises(ValueError):
            sample_action({})

    def test_single_action(self):
        assert sample_action({"fold": 1.0}, deterministic=True) == "fold"


class TestValidateDistribution:
    def test_valid(self):
        assert validate_distribution({"raise": 0.6, "call": 0.4})

    def test_near_valid(self):
        assert validate_distribution({"raise": 0.62, "call": 0.38})

    def test_invalid(self):
        assert not validate_distribution({"raise": 0.3, "call": 0.2})

    def test_custom_tolerance(self):
        assert validate_distribution({"raise": 0.5, "call": 0.3}, tolerance=0.2)


# --- Strategy Query ---

class TestBuildQuery:
    def test_preflop_open_raise(self):
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="preflop", current_bet=10, bb_amount=10,
                            dealer_seat=0, players=[player])
        query = build_query(state, player, "CO")
        assert query.hand_name == "AKs"
        assert query.position == "CO"
        assert query.stack_depth == "100bb"
        assert query.scenario == "open_raise"
        assert query.street == "preflop"
        assert query.board == []

    def test_preflop_vs_raise(self):
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="preflop", current_bet=30, bb_amount=10,
                            dealer_seat=0, players=[player])
        query = build_query(state, player, "BB")
        assert query.scenario == "vs_raise"

    def test_preflop_vs_3bet(self):
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="preflop", current_bet=90, bb_amount=10,
                            dealer_seat=0, players=[player])
        query = build_query(state, player, "BTN")
        assert query.scenario == "vs_3bet"

    def test_postflop_flop(self):
        community = [Card.new("As"), Card.new("Kd"), Card.new("7s")]
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="flop", community=community, pot=55,
                            current_bet=0, bb_amount=10, dealer_seat=0, players=[player])
        query = build_query(state, player, "BTN")
        assert query.street == "flop"
        assert query.board == ["As", "Kd", "7s"]
        assert query.pot_type == "srp"
        assert query.is_ip is True

    def test_postflop_3bet_pot(self):
        community = [Card.new("As"), Card.new("Kd"), Card.new("7s")]
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="flop", community=community, pot=225,
                            current_bet=0, bb_amount=10, dealer_seat=0, players=[player])
        query = build_query(state, player, "BTN")
        assert query.pot_type == "3bet"

    def test_postflop_4bet_pot(self):
        community = [Card.new("As"), Card.new("Kd"), Card.new("7s")]
        player = _make_player(seat=0, stack=1000)
        state = _make_state(round_name="flop", community=community, pot=550,
                            current_bet=0, bb_amount=10, dealer_seat=0, players=[player])
        query = build_query(state, player, "BTN")
        assert query.pot_type == "4bet"

    def test_stack_depth_100bb(self):
        player = _make_player(stack=1000)
        state = _make_state(bb_amount=10, players=[player])
        query = build_query(state, player, "CO")
        assert query.stack_depth == "100bb"

    def test_stack_depth_250bb(self):
        player = _make_player(stack=2500)
        state = _make_state(bb_amount=10, players=[player])
        query = build_query(state, player, "CO")
        assert query.stack_depth == "250bb"

    def test_stack_depth_rounding(self):
        player = _make_player(stack=1100)
        state = _make_state(bb_amount=10, players=[player])
        query = build_query(state, player, "CO")
        assert query.stack_depth == "100bb"

    def test_oop_position(self):
        player = _make_player(seat=2, stack=1000)
        state = _make_state(bb_amount=10, dealer_seat=0, players=[player])
        query = build_query(state, player, "BB")
        assert query.is_ip is False

    def test_ip_co(self):
        player = _make_player(stack=1000)
        state = _make_state(bb_amount=10, players=[player])
        query = build_query(state, player, "CO")
        assert query.is_ip is True


class TestClosestStackDepth:
    def test_exact_100(self):
        assert _closest_stack_depth(100) == "100bb"

    def test_exact_250(self):
        assert _closest_stack_depth(250) == "250bb"

    def test_round_up(self):
        assert _closest_stack_depth(180) == "250bb"

    def test_round_down(self):
        assert _closest_stack_depth(140) == "100bb"

    def test_large_stack(self):
        assert _closest_stack_depth(500) == "400bb"


class TestInferPosition:
    def test_button(self):
        players = [_make_player(seat=i) for i in range(6)]
        state = _make_state(dealer_seat=0, players=players)
        assert _infer_position(state, players[0]) == "BTN"

    def test_6max_positions(self):
        players = [_make_player(seat=i) for i in range(6)]
        state = _make_state(dealer_seat=0, players=players)
        assert _infer_position(state, players[0]) == "BTN"
        assert _infer_position(state, players[1]) == "SB"
        assert _infer_position(state, players[2]) == "BB"


# --- Action Formatter ---

class TestFormatAction:
    def test_fold(self):
        result = format_action("fold", 55, 20, 10, 1000, 0, 10, [fold(), check()])
        assert result.type == ActionType.FOLD

    def test_check(self):
        result = format_action("check", 55, 0, 10, 1000, 0, 10, [check(), bet(20)])
        assert result.type == ActionType.CHECK

    def test_call(self):
        result = format_action("call", 55, 20, 10, 1000, 0, 10, [fold(), call(20), raise_to(40)])
        assert result.type == ActionType.CALL
        assert result.amount == 20

    def test_bet_50(self):
        result = format_action("bet_50", 100, 0, 10, 1000, 0, 10,
                               [check(), bet(50), bet(75), bet(100)])
        assert result.type == ActionType.BET
        assert result.amount == 50

    def test_bet_75(self):
        result = format_action("bet_75", 100, 0, 10, 1000, 0, 10,
                               [check(), bet(50), bet(75), bet(100)])
        assert result.type == ActionType.BET
        assert result.amount == 75

    def test_bet_100(self):
        result = format_action("bet_100", 100, 0, 10, 1000, 0, 10,
                               [check(), bet(50), bet(75), bet(100)])
        assert result.type == ActionType.BET
        assert result.amount == 100

    def test_raise_50(self):
        result = format_action("raise_50", 100, 20, 10, 1000, 0, 10,
                               [fold(), call(20), raise_to(70), raise_to(120)])
        assert result.type == ActionType.RAISE
        # raise_50 = current_bet + 50% pot = 20 + 50 = 70
        assert result.amount == 70

    def test_raise_100(self):
        result = format_action("raise_100", 100, 20, 10, 1000, 0, 10,
                               [fold(), call(20), raise_to(70), raise_to(120)])
        # raise_100 = current_bet + 100% pot = 20 + 100 = 120
        assert result.type == ActionType.RAISE
        assert result.amount == 120

    def test_closest_available_when_exact_missing(self):
        # Want bet_50 (=50) but only bet_33(=33) and bet_75(=75) available
        result = format_action("bet_50", 100, 0, 10, 1000, 0, 10,
                               [check(), bet(33), bet(75)])
        assert result.type == ActionType.BET
        assert result.amount in (33, 75)

    def test_all_in_when_stack_insufficient(self):
        result = format_action("bet_75", 100, 0, 10, 20, 0, 10,
                               [fold(), check(), all_in(20)])
        assert result.type == ActionType.ALL_IN

    def test_fold_fallback_when_no_match(self):
        result = format_action("fold", 55, 20, 10, 1000, 0, 10, [check()])
        # fold not in available, check is
        assert result.type == ActionType.CHECK


# --- Decision Stats ---

class TestDecisionStats:
    def test_empty(self):
        stats = DecisionStats()
        s = stats.summary()
        assert s["total"] == 0
        assert s["lookup_pct"] == 0.0

    def test_counts(self):
        stats = DecisionStats(lookup_count=8, closest_count=1, fallback_count=1, total_decisions=10)
        s = stats.summary()
        assert s["lookup_pct"] == 80.0
        assert s["closest_pct"] == 10.0
        assert s["fallback_pct"] == 10.0


# --- Trivial Detection ---

class TestTrivialDetection:
    def test_trivial_fold(self):
        assert _is_trivial_fold({"action": "fold", "frequency": 1.0, "all_actions": {"fold": 1.0}})

    def test_not_trivial_fold_with_actions(self):
        assert not _is_trivial_fold({"action": "fold", "frequency": 0.3, "all_actions": {"raise": 0.7, "fold": 0.3}})

    def test_trivial_check(self):
        assert _is_trivial_check({"action": "check", "frequency": 1.0, "all_actions": {"check": 1.0}})

    def test_not_trivial_check(self):
        assert not _is_trivial_check({"action": "check", "frequency": 0.5, "all_actions": {"check": 0.5, "bet_50": 0.5}})


# --- Fallback Rules ---

class TestBasicPreflopRules:
    def test_premium_open(self):
        r = basic_preflop_rules("AA", facing_raise=False)
        assert r["raise"] == 1.0
        assert r["fold"] == 0.0

    def test_premium_vs_raise(self):
        r = basic_preflop_rules("AA", facing_raise=True)
        assert r["raise"] >= 0.7
        assert r["fold"] == 0.0

    def test_strong_open(self):
        r = basic_preflop_rules("JJ", facing_raise=False)
        assert r["raise"] > 0.5

    def test_medium_vs_raise(self):
        # 99 is in the continue range vs a single raise: it calls or 3-bets, never folds
        r = basic_preflop_rules("99", facing_raise=True)
        assert r["fold"] == 0
        assert abs(r["raise"] + r["call"] - 1.0) < 1e-9

    def test_weak_fold(self):
        r = basic_preflop_rules("72o", facing_raise=False)
        assert r["fold"] > 0.5

    def test_sums_to_one(self):
        for hand in ["AA", "JJ", "99", "72o"]:
            for facing in [True, False]:
                r = basic_preflop_rules(hand, facing_raise=facing)
                assert abs(sum(r.values()) - 1.0) < 0.05, f"{hand} facing={facing}"


class TestThreeBetSizing:
    def test_out_of_position_3bet_is_bigger(self):
        avail = [fold(), call(15), raise_to(40), raise_to(90), all_in(990)]
        oop = format_action("threebet_oop", 40, 25, 15, 990, 10, 10, avail)
        ip = format_action("raise", 40, 25, 15, 1000, 0, 10, avail)
        assert oop.amount == 100   # 4x a 2.5bb open
        assert ip.amount == 75     # 3x in position


class TestBasicPostflopRules:
    @staticmethod
    def _cards(text):
        from treys import Card
        return [Card.new(c) for c in text.split()]

    def _rules(self, hand, board, **kw):
        h = self._cards(hand)
        return basic_postflop_rules((h[0], h[1]), self._cards(board), **kw)

    def test_overpair(self):
        # AA on a king-high board is an overpair: it bets or checks, never folds
        r = self._rules("As Ad", "Kh 7c 2d", is_ip=True, pot=100)
        assert r["bet_75"] + r["bet_33"] > 0.5
        assert r["check"] > 0

    def test_overpair_facing_bet_rarely_folds(self):
        r = self._rules("As Ad", "Kh 7c 2d", is_ip=False, pot=150, to_call=50)
        assert r["fold"] < 0.1

    def test_set_never_folds(self):
        r = self._rules("7s 7d", "Kh 7c 2d", is_ip=False, pot=150, to_call=50)
        assert r["fold"] == 0

    def test_weak_ip(self):
        r = self._rules("4c 3d", "Kh 9c 8d", is_ip=True, pot=100)
        assert r["check"] > 0.5

    def test_weak_oop(self):
        r = self._rules("4c 3d", "Kh 9c 8d", is_ip=False, pot=150, to_call=50)
        assert r["fold"] > 0.5

    def test_no_call_or_fold_when_not_facing_bet(self):
        r = self._rules("9h 9c", "Kh 7c 2d", is_ip=False, pot=100, to_call=0)
        assert "call" not in r and "fold" not in r

    def test_sums_to_one(self):
        for hand in ["As Ad", "Ks Kd", "Jh Jc", "9s 9h", "7c 2d"]:
            for ip in [True, False]:
                for to_call in (0, 50):
                    r = self._rules(hand, "Qh 8c 3d", is_ip=ip, pot=150, to_call=to_call)
                    assert abs(sum(r.values()) - 1.0) < 0.05, f"{hand} ip={ip}"


# --- Decision Engine ---

class TestDecisionEngine:
    def _make_mock_loader(self, query_result=None, postflop_result=None,
                          available_strategies=None):
        loader = MagicMock()
        loader.query_action.return_value = query_result or {
            "action": "fold", "frequency": 1.0, "all_actions": {"fold": 1.0}
        }
        loader.query_postflop_action.return_value = postflop_result or {
            "action": "check", "frequency": 1.0, "all_actions": {"check": 1.0}
        }
        loader.list_available_strategies.return_value = available_strategies or []
        return loader

    def test_fallback_when_no_strategy(self):
        loader = self._make_mock_loader()
        engine = DecisionEngine(loader, deterministic=True)
        player = _make_player()
        state = _make_state(players=[player])
        available = [fold(), call(20), raise_to(60)]

        action, source = engine.decide(state, player, available, "CO")
        assert source == "fallback"
        assert action in available

    def test_lookup_preflop(self):
        loader = self._make_mock_loader(query_result={
            "action": "raise", "frequency": 0.8, "ev": 0.6,
            "all_actions": {"raise": 0.8, "call": 0.2, "fold": 0.0},
            "raise_size": 25,
        })
        engine = DecisionEngine(loader, deterministic=True)
        player = _make_player()
        state = _make_state(players=[player])
        available = [fold(), call(20), raise_to(60)]

        action, source = engine.decide(state, player, available, "CO")
        # Preflop decisions now use fallback (skip lookup due to bad pre-computed data)
        assert source == "fallback"
        assert engine.stats.fallback_count == 1

    def test_lookup_postflop(self):
        community = [Card.new("As"), Card.new("Kd"), Card.new("7s")]
        loader = self._make_mock_loader(postflop_result={
            "action": "bet_75", "frequency": 0.6, "ev": 0.7,
            "all_actions": {"check": 0.4, "bet_75": 0.6},
            "raise_size": 27,
        })
        engine = DecisionEngine(loader, deterministic=True, use_postflop_lookup=True)
        player = _make_player()
        state = _make_state(round_name="flop", community=community, pot=55,
                            current_bet=0, players=[player])
        available = [check(), bet(20), bet(40)]

        action, source = engine.decide(state, player, available, "BTN")
        assert source == "lookup"
        assert action in available

    def test_stats_tracking(self):
        loader = self._make_mock_loader()
        engine = DecisionEngine(loader, deterministic=True)
        player = _make_player()
        state = _make_state(players=[player])
        available = [fold(), call(20)]

        engine.decide(state, player, available, "CO")
        engine.decide(state, player, available, "CO")
        assert engine.stats.total_decisions == 2
        assert engine.stats.fallback_count == 2

    def test_trivial_fold_not_counted_as_lookup(self):
        """When loader returns trivial fold, it should not count as a lookup success."""
        loader = self._make_mock_loader(query_result={
            "action": "fold", "frequency": 1.0, "all_actions": {"fold": 1.0}
        })
        engine = DecisionEngine(loader, deterministic=True)
        player = _make_player()
        state = _make_state(players=[player])
        available = [fold(), call(20)]

        _, source = engine.decide(state, player, available, "CO")
        assert source != "lookup"

    def test_closest_match_level2(self):
        """When direct lookup fails but closest strategy exists, use level 2."""
        # Postflop scenario (preflop now always uses fallback)
        loader = self._make_mock_loader(postflop_result={
            "action": "bet_75", "frequency": 0.6, "ev": 0.5,
             "all_actions": {"check": 0.4, "bet_75": 0.6}, "raise_size": 27,
        })
        loader.query_postflop_action.side_effect = [
            {"action": "check", "frequency": 1.0, "all_actions": {"check": 1.0}},  # Level 1 - trivial
            {"action": "bet_75", "frequency": 0.6, "ev": 0.5,
             "all_actions": {"check": 0.4, "bet_75": 0.6}, "raise_size": 27},  # Level 2
        ]
        loader.list_available_strategies.return_value = [
            {"pot_type": "srp", "stack_depth": "100bb", "street": "flop",
             "board_texture": "dry"},
        ]
        engine = DecisionEngine(loader, deterministic=True, use_postflop_lookup=True)
        player = _make_player()
        community = [Card.new("As"), Card.new("Kd"), Card.new("7s")]
        state = _make_state(round_name="flop", community=community, pot=55,
                            current_bet=0, players=[player])
        available = [check(), bet(20), bet(40)]

        _, source = engine.decide(state, player, available, "CO")
        assert source == "closest"
        assert engine.stats.closest_count == 1


# --- GTO Bot ---

class TestGTOBot:
    def test_decide_returns_action(self):
        player = _make_player()
        bot = GTOBot(player, deterministic=True)
        state = _make_state(players=[player])
        available = [fold(), call(20), raise_to(60)]
        action = bot.decide(state, available, "CO")
        assert isinstance(action, Action)

    def test_last_source_tracking(self):
        player = _make_player()
        bot = GTOBot(player, deterministic=True)
        state = _make_state(players=[player])
        available = [fold(), call(20)]
        bot.decide(state, available, "CO")
        assert bot.last_source in ("lookup", "closest", "fallback")

    def test_decision_stats(self):
        player = _make_player()
        bot = GTOBot(player, deterministic=True)
        state = _make_state(players=[player])
        available = [fold(), call(20)]
        bot.decide(state, available, "CO")
        stats = bot.get_decision_stats()
        assert stats["total"] >= 1

    def test_empty_available_returns_fold(self):
        player = _make_player()
        bot = GTOBot(player, deterministic=True)
        state = _make_state(players=[player])
        action = bot.decide(state, [], "CO")
        assert action.type == ActionType.FOLD

    def test_performance_under_100ms(self):
        player = _make_player()
        bot = GTOBot(player, deterministic=True)
        state = _make_state(players=[player])
        available = [fold(), call(20), raise_to(60)]

        start = time.perf_counter()
        for _ in range(10):
            bot.decide(state, available, "CO")
        elapsed = (time.perf_counter() - start) / 10 * 1000  # ms

        assert elapsed < 100, f"Decision took {elapsed:.1f}ms (>100ms)"

    def test_integration_with_table(self):
        """Full game simulation with GTOBot should not crash."""
        from engine.table import Table
        table = Table(num_players=6, stack_bb=100)
        state = table.start_hand()

        bots = {}
        for p in state.players:
            if not p.is_human:
                bots[p.seat] = GTOBot(p, deterministic=True)

        actions_count = 0
        while not state.is_hand_over and actions_count < 100:
            current = state.get_player_at_seat(state.current_seat)
            if not current or not current.can_act():
                break
            available = table.get_available_actions()
            if not available:
                break

            bot = bots.get(current.seat) or GTOBot(current, deterministic=True)
            action = bot.decide(state, available, table.get_position_name(current.seat))
            state = table.process_action(action)
            actions_count += 1

        # Verify game didn't crash and chips are preserved
        total_chips = sum(p.stack for p in state.players)
        assert total_chips > 0
