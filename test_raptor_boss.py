import unittest
from unittest.mock import Mock, call, patch

import raptor as r
import raptor_boss as boss
from test_raptor import screen


def lineup(index, total, color=(158, 69, 36)):
    frame = screen(nest=(1213, 14), start=(1218, 483))
    for x, value in ((678, index), (710, total)):
        frame.paste(r.reference(f'raptor-wave-{value}'), (x, 26))
    if index > 1:
        frame.paste((228, 100, 5), (535, 14, 555, 46))
    if index < total:
        frame.paste((228, 100, 5), (784, 14, 804, 46))
    frame.paste(color, (934, 356, 990, 404))
    return frame


class BossTests(unittest.TestCase):
    def test_all_wave_numbers_and_inconsistent_arrows(self):
        for total in (2, 3):
            for index in range(1, total+1):
                frame = lineup(index, total)
                self.assertEqual(boss.wave(frame), (index, total))
        frame.paste((228, 100, 5), (784, 14, 804, 46))
        self.assertIsNone(boss.wave(frame))

    def test_orange_not_boss_and_burgundy_is_targetable(self):
        ordinary = lineup(2, 2)
        special = lineup(2, 2, (138, 58, 83))
        self.assertLess(max(boss.candidate_scores(ordinary).values()), 180)
        self.assertGreater(boss.candidate_scores(special)[1, 5], 180)
        self.assertIn((1, 5), r.raptors(special))
        self.assertFalse(boss.boss_name(special))

    @patch.object(boss.mouse, 'move')
    @patch.object(boss.time, 'sleep')
    def test_preview_through_three_waves(self, *_):
        game = Mock()
        game.absolute.side_effect = lambda pt: pt
        frames = iter(lineup(i, 3) for i in (1, 2, 3))
        def wait(predicate, message):
            image = next(frames)
            self.assertTrue(predicate(image))
            return image
        game.wait.side_effect = wait
        game.capture.return_value = lineup(3, 3)
        self.assertEqual(boss.preview(game, Mock()), (3, False))
        self.assertEqual(game.click.call_args_list, [call((794, 30))]*2)
        self.assertEqual(game.capture.call_count, 3)

    @patch.object(boss.mouse, 'move')
    @patch.object(boss.time, 'sleep')
    def test_candidate_must_show_name(self, *_):
        game = Mock()
        game.absolute.side_effect = lambda pt: pt
        frame = lineup(2, 2, (138, 58, 83))
        game.wait.return_value = frame
        game.capture.return_value = frame
        with self.assertRaises(RuntimeError):
            boss.preview(game, Mock())
        game.start.assert_not_called()
        named = frame.copy()
        named.paste(r.reference('raptor-boss-name'), (1133, 570))
        game.capture.side_effect = [frame]*4+[named]
        self.assertEqual(boss.preview(game, Mock()), (2, True))

    def test_surrender_after_start_then_keep_next_boss(self):
        game = Mock()
        named = lineup(2, 2, (138, 58, 83))
        named.paste(r.reference('raptor-boss-name'), (1133, 570))
        game.capture.side_effect = [lineup(3, 3), named]
        report = {'rerolls': 0}
        with patch.object(boss, 'preview', side_effect=[(3, False), (2, True)]), \
             patch.object(boss, 'surrender', side_effect=lambda g: g.retreat()):
            boss.find_boss(game, Mock(), report, Mock())
        self.assertEqual(report['rerolls'], 1)
        self.assertEqual(game.method_calls, [call.capture(), call.start((1257, 499)), call.retreat(),
                                             call.capture(), call.start((1257, 499))])

    def test_loss_requires_nest_defeat_and_button(self):
        frame = screen(dim=(1213, 14), loss_title=(616, 220), loot_ok=(797, 496))
        self.assertTrue(boss.loss_dialog(frame))
        self.assertFalse(boss.loss_dialog(screen(dim=(1213, 14), loot_title=(616, 218), loot_ok=(797, 498))))
        self.assertFalse(boss.loss_dialog(screen(loss_title=(616, 220), loot_ok=(797, 496))))

    def test_no_flag_no_click(self):
        game = Mock()
        game.wait.side_effect = RuntimeError('no flag')
        with self.assertRaises(RuntimeError):
            boss.surrender(game)
        game.click.assert_not_called()


if __name__ == '__main__':
    unittest.main()
