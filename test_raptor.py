import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from PIL import Image

import raptor as r


def screen(**templates):
    frame = Image.new('RGB', (1341, 770), '#d0ae70')
    for key, pos in templates.items():
        frame.paste(r.reference('raptor-' + key.replace('_', '-')), pos)
    return frame


class RaptorTests(unittest.TestCase):
    def test_crosses_partition_the_board(self):
        a, b = (r.CROSS.coverage(cell)[0] for cell in r.ANCHORS)
        self.assertEqual(a | b, set(r.CELLS))
        self.assertFalse(a & b)
        self.assertEqual(r.choose_anchor(a | b, None), (2, 3))
        self.assertEqual(r.choose_anchor(a | b, (2, 3)), (1, 3))
        self.assertEqual(r.choose_anchor(a, (2, 3)), (2, 3))
        self.assertEqual(r.choose_anchor(b, (1, 3)), (1, 3))

    def test_only_nest_and_enabled_button(self):
        frame = screen(start=(1218, 483))
        self.assertFalse(r.deployment(frame))
        frame.paste(r.reference('raptor-nest'), (1213, 14))
        self.assertTrue(r.deployment(frame))
        self.assertFalse(r.our_turn(frame))
        frame = screen(nest=(1213, 14), **{'pass': (14, 179)})
        self.assertTrue(r.our_turn(frame))
        frame.paste((0, 0, 0), (1213, 14, 1265, 36))
        self.assertFalse(r.our_turn(frame))

    def test_confirm_requires_title_button_and_nest(self):
        frame = screen(dim=(1213, 14), loot_ok=(797, 498))
        self.assertEqual(r.dialog(frame), (None, None))
        frame.paste(r.reference('raptor-loot-title'), (616, 218))
        self.assertEqual(r.dialog(frame), ('loot', (862, 517)))
        self.assertFalse(r.repeat_on(frame, (862, 517)))
        frame.paste((10, 150, 10), (737, 503, 783, 529))
        self.assertTrue(r.repeat_on(frame, (862, 517)))
        xp = screen(dim=(1213, 14), xp_title=(615, 116), xp_ok=(715, 596))
        self.assertEqual(r.dialog(xp), ('xp', (822, 617)))
        xp.paste((0, 0, 0), (1213, 14, 1265, 36))
        self.assertEqual(r.dialog(xp), (None, None))

    def test_ring_in_both_positions(self):
        for cell in r.ANCHORS:
            frame = screen()
            x, y = r.board_point(frame, r.position(cell))
            frame.paste(r.reference('reticle-reference'), (x-55, y-28))
            self.assertEqual(r.ring(frame), cell)

    def test_pass_requires_three_cooldowns(self):
        game = Mock()
        with patch.object(r, 'skill_state', return_value='cooldown'):
            self.assertEqual(r.Game.play(game, 2, None), {'pass': True})
        self.assertEqual(game.select.call_args_list, [call(r.UNITS[i]) for i in (2, 0, 1)])
        game.click.assert_called_once_with((70, 203))
        game.aim.assert_not_called()

    def test_unknown_is_not_cooldown(self):
        game = Mock()
        with patch.object(r, 'skill_state', side_effect=['cooldown', None, 'cooldown', 'cooldown']):
            with self.assertRaises(RuntimeError):
                r.Game.play(game, 0, None)
        game.click.assert_not_called()

    def test_skip_cooling_unit_only_fire_third(self):
        game = Mock()
        with patch.object(r, 'skill_state', side_effect=['cooldown', 'ready']), \
             patch.object(r, 'raptors', return_value=set(r.CELLS)):
            action = r.Game.play(game, 0, (2, 3))
        self.assertEqual(action, {'unit': 2, 'skill': 3, 'anchor': (1, 3)})
        game.aim.assert_called_once_with(r.UNITS[1], (1, 3))
        game.click.assert_not_called()

    def test_two_wins_restart_once_then_stop_in_formation(self):
        game = Mock()
        game.start.side_effect = game.click
        start = 'start', (1257, 499)
        loot = 'loot', (862, 517)
        xp = 'xp', (822, 617)
        game.phase.side_effect = [start] + [('turn', None), loot, xp, start] * 2
        game.play.return_value = {'unit': 1, 'skill': 3, 'anchor': (2, 3)}
        with tempfile.TemporaryDirectory() as directory, patch.object(r, 'COMBAT', Path(directory)), \
             patch.object(r, 'Game', return_value=game), patch.object(r, 'deployment', return_value=True), \
             patch.object(r, 'body', return_value=(True, False)), patch.object(r, 'repeat_on', return_value=True), \
             patch.object(r, 'dialog', side_effect=[loot, xp]*2):
            result = r.run_loop(Mock(), 2)
        self.assertEqual(result['completed'], 2)
        self.assertEqual(game.click.call_args_list, [call(start[1]), call(loot[1]), call(xp[1])]*2)
        self.assertEqual(game.play.call_args_list, [call(0, None)]*2)


if __name__ == '__main__':
    unittest.main()
