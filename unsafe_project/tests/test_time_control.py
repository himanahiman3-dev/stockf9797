import os
import sys
import unittest

import chess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from time_control import (BLITZ, BULLET, CLASSICAL, PRESETS, RAPID, ClockModel,  # noqa: E402
                          TimeControl, format_clock, parse_clock, parse_time_control,
                          think_budget_ms)


def middlegame(fullmove_hint=20):
    board = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P1B2/2PBPN2/PP1N1PPP/R2QK2R w KQ - 0 9")
    board.fullmove_number = fullmove_hint
    return board


class ParsingTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_time_control("5+3"), TimeControl(300, 3))
        self.assertEqual(parse_time_control(" 10 "), TimeControl(600, 0))
        self.assertEqual(parse_time_control("Блиц 3+2"), TimeControl(180, 2))
        self.assertEqual(parse_time_control("0,5+0"), TimeControl(30, 0))
        self.assertEqual(parse_time_control("90+30"), TimeControl(5400, 30))

    def test_none_variants(self):
        for text in ("none", "", None, "Без часов (бот / анализ)", "нет"):
            self.assertIsNone(parse_time_control(text), text)

    def test_invalid(self):
        for text in ("abc", "0+0", "5+999", "1000+0"):
            with self.assertRaises(ValueError, msg=text):
                parse_time_control(text)

    def test_all_presets_parse(self):
        for label, spec in PRESETS:
            self.assertEqual(parse_time_control(spec), parse_time_control(label))

    def test_categories(self):
        self.assertEqual(parse_time_control("1+0").category, BULLET)
        self.assertEqual(parse_time_control("2+1").category, BULLET)
        self.assertEqual(parse_time_control("3+0").category, BLITZ)
        self.assertEqual(parse_time_control("5+3").category, BLITZ)
        self.assertEqual(parse_time_control("10+0").category, RAPID)
        self.assertEqual(parse_time_control("15+10").category, RAPID)
        self.assertEqual(parse_time_control("30+0").category, RAPID)
        self.assertEqual(parse_time_control("60+0").category, CLASSICAL)
        self.assertEqual(parse_time_control("90+30").category, CLASSICAL)

    def test_clock_text(self):
        self.assertEqual(parse_clock("2:30"), 150)
        self.assertEqual(parse_clock("90"), 90)
        self.assertEqual(parse_clock("1:02:03"), 3723)
        self.assertEqual(format_clock(277), "04:37")
        self.assertEqual(format_clock(3723), "1:02:03")
        for bad in ("", "a:b", "1::2", "-5"):
            with self.assertRaises(ValueError, msg=bad):
                parse_clock(bad)


class ClockModelTest(unittest.TestCase):
    def setUp(self):
        self.t = [1000.0]
        self.clock = ClockModel(TimeControl(300, 3), now=lambda: self.t[0])

    def move(self, think_s):
        self.clock.turn_begin()
        self.t[0] += think_s
        self.clock.turn_end()

    def test_first_move_is_free(self):
        self.move(20)
        self.assertEqual(self.clock.remaining_s, 300)

    def test_time_is_deducted_and_increment_added(self):
        self.move(5)          # бесплатный
        self.move(10)
        self.assertAlmostEqual(self.clock.remaining_s, 300 - 10 + 3)

    def test_running_turn_is_included(self):
        self.move(1)
        self.clock.turn_begin()
        self.t[0] += 7
        self.assertAlmostEqual(self.clock.current_remaining(), 293)

    def test_manual_set_and_new_game(self):
        self.clock.set_remaining(95)
        self.move(5)
        self.assertAlmostEqual(self.clock.remaining_s, 95 - 5 + 3)
        self.clock.new_game()
        self.assertEqual(self.clock.remaining_s, 300)

    def test_never_negative(self):
        self.clock.set_remaining(2)
        self.move(50)
        self.assertGreaterEqual(self.clock.remaining_s, 0)


class BudgetTest(unittest.TestCase):
    def budget(self, spec, remaining_s, board=None, **kw):
        tc = parse_time_control(spec)
        return think_budget_ms(tc, remaining_s, board or middlegame(), **kw)

    def test_game_type_changes_thinking_time(self):
        bullet = self.budget("1+0", 60)
        blitz = self.budget("5+3", 300)
        rapid = self.budget("10+5", 600)
        classical = self.budget("90+30", 5400)
        self.assertLess(bullet, blitz)
        self.assertLess(blitz, rapid)
        self.assertLess(rapid, classical)
        self.assertLessEqual(bullet, 1500)
        self.assertGreaterEqual(classical, 10_000)

    def test_low_clock_means_faster_moves(self):
        self.assertGreater(self.budget("5+0", 300), self.budget("5+0", 20))
        self.assertLessEqual(self.budget("5+0", 6), 6000 * 0.4)

    def test_never_spends_more_than_clock_share(self):
        for remaining in (3, 10, 30, 120):
            ms = self.budget("3+0", remaining)
            self.assertLessEqual(ms, max(50, remaining * 400 - 700) + 1)

    def test_increment_buys_time(self):
        self.assertGreater(self.budget("3+5", 60), self.budget("3+0", 60))

    def test_single_legal_move_is_instant(self):
        board = chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 1")
        self.assertEqual(board.legal_moves.count(), 1)
        self.assertLessEqual(self.budget("90+30", 5400, board), 120)

    def test_opening_is_faster_than_middlegame(self):
        opening = chess.Board()
        self.assertLess(self.budget("10+0", 600, opening), self.budget("10+0", 600))

    def test_untimed_uses_config_range(self):
        self.assertEqual(think_budget_ms(None, 0, middlegame(), untimed_range=(1000, 4000)), 4000)
        self.assertEqual(think_budget_ms(None, 0, chess.Board(), untimed_range=(1000, 4000)), 1000)

    def test_cap_wins_over_floor(self):
        self.assertLessEqual(self.budget("90+30", 5400, caps={CLASSICAL: 600}), 600)

    def test_category_cap_can_be_overridden(self):
        self.assertLessEqual(self.budget("90+30", 5400, caps={CLASSICAL: 20_000}), 20_000)


if __name__ == "__main__":
    unittest.main()
