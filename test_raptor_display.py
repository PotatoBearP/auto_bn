"""Offline regression tests. No calls to real mouse input or the game's window."""
import ctypes
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from PIL import Image

import app
import raptor as r
import raptor_boss as boss
from raptor_display import Viewport, physical_pixels
from test_raptor import screen
from test_raptor_boss import lineup


class DisplayTests(unittest.TestCase):
    def test_mixed_monitor_input_round_trips_to_the_same_pixel(self):
        for left, top, width, height in ((-1920, 0, 4480, 1440), (0, -2160, 3840, 3600),
                                         (-2560, -720, 6400, 2880)):
            metrics = dict(enumerate((left, top, width, height), 76))
            with patch.object(app.user32, 'GetSystemMetrics', side_effect=metrics.__getitem__), \
                 patch.object(app.user32, 'SendInput', return_value=1) as send:
                for x, y in ((left, top), (0, 0), (left+width-1, top+height-1), (left+400, top+360)):
                    app.move_cursor_input(x, y)
                    mi = ctypes.cast(send.call_args.args[1], ctypes.POINTER(app.Input)).contents.payload.mi
                    self.assertEqual(mi.dwFlags & 0xc001, 0xc001)
                    self.assertEqual((left+mi.dx*width//65536, top+mi.dy*height//65536), (x, y))

    def test_dpi_context_is_restored_even_on_error(self):
        with patch.object(app.user32, 'SetThreadDpiAwarenessContext', return_value=123) as ctx:
            with self.assertRaises(ValueError):
                with physical_pixels():
                    raise ValueError
            self.assertEqual([c.args for c in ctx.call_args_list], [(-4,), (123,)])

    def test_capture_and_click_on_left_display(self):
        game = r.Game.__new__(r.Game)
        game.box = (-1850, 43, -570, 763)
        game.viewport = Viewport(game.box)
        game.check = Mock()
        with patch.object(r.ImageGrab, 'grab', return_value=Image.new('RGB', (1280, 720))) as grab:
            im = game.capture()
        grab.assert_called_once_with(bbox=game.box, all_screens=True)
        self.assertEqual(im.size, (1341, 754))
        with patch.object(r.mouse, 'move') as move, patch.object(r.mouse, 'down'), \
             patch.object(r.mouse, 'up'), patch.object(app, 'cursor_position', return_value=(-650, 505)), \
             patch.object(r.time, 'sleep'):
            game.click(r.start_point(im))
            move.assert_called_once_with(-650, 504)
        with self.assertRaises(RuntimeError):
            game.absolute((-1, 200))
        with self.assertRaises(RuntimeError):
            game.viewport.normalize(Image.new('RGB', (960, 540)))

    def test_moving_the_window_cancels_pending_input(self):
        game = r.Game.__new__(r.Game)
        game.hwnd = 111
        game.box = (20, 50, 1386, 818)
        with patch.object(r.control, 'check'), patch.object(app.user32, 'GetForegroundWindow', return_value=111), \
             patch.object(app, 'bounds', return_value=(-1400, 50, -34, 818)), patch.object(r.mouse, 'move') as move:
            with self.assertRaises(RuntimeError):
                game.click((70, 203))
            move.assert_not_called()

    def test_resolutions_and_aspect_ratios(self):
        for w, h in ((1024, 768), (1093, 614), (1280, 720), (1366, 768), (1920, 1080),
                     (1920, 1200), (2560, 1351), (2560, 1440), (3440, 1440), (3840, 2160)):
            with self.subTest(size=(w, h)):
                view = Viewport((-w, -h, 0, 0))
                # Make a scene using independent top- and bottom-anchored HUD layers.
                height = round(h*1341/w)
                scene = Image.new('RGB', (1341, height), '#d0ae70')
                board = lineup(3, 3)
                scene.paste(board.crop((0, 0, 1341, 105)))
                scene.paste(r.reference('raptor-start'), (1218, height-287))
                scene.paste(r.reference('raptor-boss-name'), (1133, height-200))
                frame = view.normalize(scene.resize((w, h)))
                self.assertEqual(boss.wave(frame), (3, 3))
                self.assertTrue(boss.boss_name(frame))
                x, y = view.absolute(r.start_point(frame))
                self.assertLessEqual(abs(x + w*84/1341), 3)
                self.assertLessEqual(abs(y + w*271/1341), 3)

                battle = screen(nest=(1213, 14), **{'pass': (14, 179)})
                scene.paste(battle.crop((0, 0, 1341, 229)))
                self.assertTrue(r.our_turn(view.normalize(scene.resize((w, h)))))

    def test_scale_can_change_between_waves_without_window_resize(self):
        for scale in (708/768, 1341/1366):
            frame = Image.new('RGB', (1341, 708), '#e1c780')
            for x, y in (r.UNITS[0], r.UNITS[2]):
                cx, cy = 670.5+(x-683)*scale, 354+(y-384)*scale
                frame.paste((130, 45, 39), (round(cx-64*scale), round(cy-85*scale),
                                            round(cx+44*scale), round(cy)))
            self.assertAlmostEqual(r.board_scale(frame), scale)
            x, y = r.board_point(frame, r.position((2, 3)))
            self.assertLess(abs(x-(670.5+191*scale)), 1)
            self.assertLess(abs(y-(354-133*scale)), 1)
            width, height = round(110*scale/.982), round(56*scale/.982)
            ring = r.reference('reticle-reference').resize((width, height))
            frame.paste(ring, (x-width//2, y-height//2))
            self.assertEqual(r.ring(frame), (2, 3))

    def test_legacy_is_hidden_and_both_farming_modes_are_accessible(self):
        root = app.tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        with patch.object(app.tk, 'Tk', return_value=root):
            gui = app.App()
        self.assertFalse(gui.legacy.winfo_manager())
        for widget in (gui.pvp_button, gui.attrition_button, gui.sweep_button, gui.deploy_button,
                       gui.model_button, gui.scope_box, gui.auto_button):
            self.assertTrue(str(widget).startswith(str(gui.legacy)+'.'))
        gui.legacy_button.invoke()
        self.assertFalse(gui.main.winfo_manager())
        self.assertEqual(gui.legacy.winfo_manager(), 'pack')
        gui.legacy_button.invoke()
        self.assertEqual(gui.main.winfo_manager(), 'pack')
        self.assertFalse(gui.legacy.winfo_manager())
        with patch.object(r, 'run_loop', return_value={'completed': 1}) as run, \
             patch.object(app.threading, 'Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)), \
             patch.object(root, 'iconify'), patch.object(root, 'deiconify'):
            for button, mode in ((gui.raptor_button, False), (gui.boss_button, True)):
                button.invoke()
                self.assertEqual(run.call_args.kwargs['boss_only'], mode)
                self.assertIn('disabled', gui.legacy_button.state())
                gui.poll()
                self.assertNotIn('disabled', gui.legacy_button.state())

    def test_centered_settlement_on_wide_screen(self):
        view = Viewport((0, 0, 2560, 1351))
        for kind, title, ok in [('loot', (616, 218), (797, 498)), ('loss', (616, 220), (797, 496)),
                                ('xp', (615, 116), (715, 596))]:
            panel = screen()
            panel.paste(r.reference('raptor-'+kind+'-title'), title)
            panel.paste(r.reference('raptor-'+('xp' if kind == 'xp' else 'loot')+'-ok'), ok)
            frame = Image.new('RGB', view.hud_size)
            frame.paste(panel.resize((1259, 722)), (41, -7))
            frame.paste(r.reference('raptor-dim'), (1213, 14))
            stage, point = r.panel_stage(view.normalize(frame.resize(view.size)))
            self.assertEqual(stage, kind)
            x, y = view.absolute(point)
            self.assertLess(abs(x-(1280+((822 if kind == 'xp' else 862)-670.5)*1351/754)), 3)
            self.assertGreater(y, 850)


if __name__ == '__main__':
    unittest.main()
