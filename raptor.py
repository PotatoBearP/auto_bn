"""Farm the waves of 速龙巢 with the three already deployed red boxers."""
import argparse
import json
import time
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageGrab, ImageStat

import app
import control
import mouse_backend as mouse
from battle_rules import CELLS, position
from paths import COMBAT, TEMPLATES
from unit_ai import get
from raptor_display import Viewport, board_crop, board_point, board_scale, physical_pixels

BOXER = get('elite_boxer')
CROSS = BOXER.skill_models[3]
ANCHORS = ((2, 3), (1, 3))
# Feet on the original 1366 x 768 grid, in rotation order.
UNITS = ((269, 445), (489, 445), (489, 555))
SKILL = BOXER.skill_points[3]


@lru_cache(None)
def reference(name):
    with Image.open(TEMPLATES / (name + '.png')) as image:
        return image.convert('RGB')


def matches(frame, name, x, y, limit=14):
    ref = reference('raptor-' + name)
    # Rounding of text and icon edges varies slightly at each render scale.
    for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1),
                   (-1, -1), (1, 1), (-1, 1), (1, -1)):
        crop = frame.crop((x+dx, y+dy, x+dx+ref.width, y+dy+ref.height))
        if sum(ImageStat.Stat(ImageChops.difference(crop, ref)).mean) < 3*limit:
            return True
    return False


def nest(frame):
    return matches(frame, 'nest', frame.width - 128, 14, 18)


def deployment(frame):
    return nest(frame) and matches(frame, 'start', frame.width - 123, frame.height - 287, 24)


def start_point(frame):
    return frame.width-84, frame.height-271


def our_turn(frame):
    # The cursor can obscure the label after a pass. Its black border
    # disappears when the game disables the button during animations.
    if not nest(frame) or not matches(frame, 'pass', 14, 179, 35):
        return False
    return (np.asarray(frame.crop((14, 179, 125, 227))).max(axis=2) < 48).sum() > 500


def channels(im):
    return np.asarray(im, dtype=np.int16).transpose(2, 0, 1)


def body(frame, unit):
    r, g, b = channels(board_crop(frame, unit, (-50, -110, 59, -36)))
    red = (r > 70) & (r < 175) & (g < 76) & (b < 85) & (r > 1.6*g) & (r > 1.5*b)
    # Use the top edge only. The next boxer's feet can overlap this tile.
    blue = (r < 70) & (g > 85) & (b > 180) & (b > 1.25*g)
    return red.sum() > 1650, blue[10:40, 15:90].sum() > 85


def skill_state(frame, unit):
    if not our_turn(frame) or body(frame, unit) != (True, True):
        return None
    if not matches(frame, 'name', 28, frame.height - 82, 23):
        return None
    aligned = frame.crop((0, frame.height-768, 550, frame.height))
    if BOXER.cooldown(aligned, 3)['blocked']:
        return 'cooldown'
    if matches(frame, 'skill', 488, frame.height - 69, 55):
        return 'ready'
    return None


def boss_pixels(crop):
    # Burgundy body of 速龙霸主. Ordinary orange raptors have blue below green.
    r, g, b = channels(crop)
    return ((r > 64) & (r > g*1.45) & (r > b*1.08) & (b > g*1.18) & (b > 39)).sum()


def raptors(frame):
    # Sample torsos, avoiding the tails which extend onto adjacent tiles.
    found = set()
    for cell in CELLS:
        r, g, b = channels(board_crop(frame, position(cell), (-50, -65, 22, -5)))
        red = (r > 85) & (r < 185) & (g < 85) & (r > 1.7*g) & (r > 2*b)
        blue = (r < 82) & (b > 58) & (b < 166) & (b > 1.45*r) & (b > 1.1*g)
        baby = (g > 60) & (g < 156) & (g > 1.4*r) & (g > 1.02*b) & (b > 1.2*r)
        if (red.sum() > 620 or blue.sum() > 520 or baby.sum() > 230 or
                boss_pixels(board_crop(frame, position(cell), (-55, -80, 36, -5))) > 240):
            found.add(cell)
    return found


def choose_anchor(enemies, previous):
    preferred = ANCHORS[1] if previous == ANCHORS[0] else ANCHORS[0]
    other = ANCHORS[1] if preferred == ANCHORS[0] else ANCHORS[0]
    if not (CROSS.coverage(preferred)[0] & enemies) and CROSS.coverage(other)[0] & enemies:
        return other
    return preferred


def ring_mask(image):
    r, g, b = channels(image)
    return (r < 110) & (g > 55) & (g < 195) & (b > 160) & (b > g*1.3) & (b > r*1.7)


@lru_cache(None)
def ring_offsets():
    y, x = np.where(ring_mask(reference('reticle-reference'))[::3, ::3])
    return y*3 - 28, x*3 - 55


def ring(frame):
    # The ring snaps to the board. Only evaluate the calibrated cells.
    dy, dx = ring_offsets()
    offsets = np.arange(-6, 7, 2)[:, None]
    iy = dy + np.repeat(offsets, len(offsets), axis=0)
    ix = dx + np.tile(offsets, (len(offsets), 1))
    for cell in CELLS:
        mask = ring_mask(board_crop(frame, position(cell), (-64, -36, 64, 36)))
        if mask[iy+36, ix+64].mean(axis=1).max() >= .53:
            return cell
    return None


def third_selected(frame):
    r, g, b = channels(frame.crop((488, frame.height-74, 526, frame.height-72)))
    return ((r > 180) & (g > 85) & (r > g*1.16)).sum() > 25


class Game:
    def __init__(self):
        control.check()
        self.hwnd = app.find_game()
        if app.user32.IsIconic(self.hwnd):
            app.user32.ShowWindow(self.hwnd, 9)
        app.focus_game(self.hwnd)
        self.box = app.bounds(self.hwnd)
        self.viewport = Viewport(self.box)

    def check(self):
        control.check()
        if app.user32.GetForegroundWindow() != self.hwnd or app.bounds(self.hwnd) != self.box:
            raise RuntimeError('窗口或焦点改变，已停止刷速龙。')

    def capture(self):
        self.check()
        frame = ImageGrab.grab(bbox=self.box, all_screens=True)
        self.check()
        return self.viewport.normalize(frame)

    def absolute(self, point):
        return self.viewport.absolute(point)

    def verify_cursor(self, dest):
        self.check()
        if max(abs(a-b) for a, b in zip(app.cursor_position(), dest)) > 2:
            raise RuntimeError('鼠标偏离目标，请检查游戏窗口是否完整可见。')

    def click(self, point):
        self.check()
        dest = self.absolute(point)
        mouse.move(*dest)
        time.sleep(.075)
        self.verify_cursor(dest)
        mouse.down()
        try:
            time.sleep(.09)
        finally:
            mouse.up()
        time.sleep(.09)

    def wait(self, predicate, error, timeout=3):
        deadline = time.monotonic() + timeout
        while True:
            frame = self.capture()
            if predicate(frame):
                return frame
            if time.monotonic() >= deadline:
                raise RuntimeError(error)
            time.sleep(.07)

    def select(self, unit):
        frame = self.capture()
        if not our_turn(frame) or not body(frame, unit)[0]:
            raise RuntimeError('未确认我方回合或红色拳击手位置。')
        if not skill_state(frame, unit):
            x, y = board_point(frame, unit)
            self.click((x, y-round(27*board_scale(frame))))
        return self.wait(lambda im: skill_state(im, unit), '未确认选中红色拳击手或第三格技能。')

    def aim(self, unit, target):
        def active(im):
            return skill_state(im, unit) == 'ready' and third_selected(im)
        frame = self.capture()
        if skill_state(frame, unit) != 'ready':
            raise RuntimeError('三技能状态已改变。')
        if not active(frame):
            self.click((SKILL[0], frame.height-47))
        frame = self.wait(lambda im: active(im) and ring(im), '未找到第三技能的瞄准圈。')
        origin = ring(frame)
        point = board_point(frame, position(target))
        if origin != target:
            source = board_point(frame, position(origin))
            dest = self.absolute(point)
            mouse.drag(self.absolute(source), dest, self.check)
            self.verify_cursor(dest)
            time.sleep(.18)
        self.wait(lambda im: active(im) and ring(im) == target, '三技能未到达指定交叉格。')
        self.click(point)

    def play(self, first, previous):
        for offset in range(len(UNITS)):
            idx = (first + offset) % len(UNITS)
            unit = UNITS[idx]
            frame = self.select(unit)
            state = skill_state(frame, unit)
            if state is None:
                raise RuntimeError('未确认三技能冷却，取消放弃。')
            if state == 'ready':
                anchor = choose_anchor(raptors(frame), previous)
                self.aim(unit, anchor)
                return {'unit': idx+1, 'skill': 3, 'anchor': anchor}
        # All three individually selected and positively identified as cooling.
        if skill_state(self.capture(), unit) != 'cooldown':
            raise RuntimeError('放弃前技能状态改变。')
        self.click((70, 203))
        return {'pass': True}

    def start(self, point):
        frame = self.capture()
        if not deployment(frame) or not all(body(frame, unit)[0] for unit in UNITS):
            raise RuntimeError('请核对速龙巢原阵容中的三只红色拳击手。')
        self.click(point)
        self.wait(lambda im: not deployment(im), '开战按钮未消失。')

    def phase(self, after_move=False):
        if after_move:
            self.wait(lambda im: not our_turn(im), '出手后未确认回合切换，停止重复点击。')
        deadline = time.monotonic() + 32
        last = None
        while time.monotonic() < deadline:
            frame = self.capture()
            if deployment(frame):
                current = 'start', start_point(frame)
            elif our_turn(frame):
                current = 'turn', None
            else:
                current = dialog(frame)
            if current[0] and current == last:
                return current
            last = current
            time.sleep(.17)
        raise RuntimeError('未确认速龙巢开战、我方回合或结算界面。')


def panel_scale(frame):
    return min(1., frame.height / 754)


def panel_point(frame, point):
    scale = panel_scale(frame)
    return (round(frame.width/2 + (point[0]-670.5)*scale),
            round(frame.height/2 + (point[1]-385)*scale))


def panel_image(frame):
    scale = panel_scale(frame)
    x, y = frame.width/2, frame.height/2
    crop = frame.crop((round(x-670.5*scale), round(y-385*scale),
                       round(x+670.5*scale), round(y+385*scale)))
    return crop if crop.size == (1341, 770) else crop.resize((1341, 770))


def panel_stage(frame):
    if not matches(frame, 'dim', frame.width-128, 14, 17):
        return None, None
    im = panel_image(frame)
    if matches(im, 'xp-title', 615, 116, 17) and matches(im, 'xp-ok', 715, 596, 21):
        return 'xp', panel_point(frame, (822, 617))
    # The win/defeat headings differ by only one glyph, so compare both
    # against the same unscaled sample before accepting the confirm button.
    for shift in (0, -40, -80):
        title = im.crop((613, 215+shift, 703, 252+shift))
        crops = np.lib.stride_tricks.sliding_window_view(
            np.asarray(title, dtype=np.int16), (27, 84), axis=(0,1)).transpose(0,1,3,4,2)
        def distance(kind):
            ref = np.asarray(reference('raptor-'+kind+'-title'))
            return np.abs(crops-ref).mean(axis=(2,3,4)).min()
        win, loss = distance('loot'), distance('loss')
        if min(win, loss) > 16 or abs(win-loss) < 1.2:
            continue
        stage = 'loot' if win < loss else 'loss'
        top = (498 if stage == 'loot' else 496) - shift
        if any(matches(im, 'loot-ok', 797, top+dy, 19) for dy in (0, -2, 2, -4, 4)):
            return stage, panel_point(frame, (862, top+19))
    return None, None


def dialog(frame):
    stage, point = panel_stage(frame)
    return (None, None) if stage == 'loss' else (stage, point)


def repeat_point(frame, point):
    return point[0]-round(106*panel_scale(frame)), point[1]


def repeat_on(frame, point):
    x, y = repeat_point(frame, point)
    w, h = round(18*panel_scale(frame)), round(10*panel_scale(frame))
    r, g, b = channels(frame.crop((x-w, y-h, x+w, y+h)))
    return ((g > 85) & (g > r*1.5) & (g > b*1.5)).mean() > .5


@physical_pixels()
def run_loop(progress=print, max_battles=None, boss_only=False):
    if max_battles is not None and max_battles < 1:
        raise ValueError('场数必须为正整数。')
    game = Game()
    report = {'completed': 0, 'actions': [], 'status': 'running'}

    output = COMBAT / ('raptor-boss-result.json' if boss_only else 'raptor-result.json')
    if boss_only:
        from raptor_boss import find_boss
        report['rerolls'] = 0

    def save():
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        initial = game.capture()
        if boss_only and not deployment(initial):
            raise RuntimeError('只刷霸主需要从速龙巢布阵页启动，才能预览末波。')
        if not (deployment(initial) or our_turn(initial) or dialog(initial)[0]):
            raise RuntimeError('请在速龙巢布阵页或我方回合启动。')
        first, previous = 0, None
        stage, point = game.phase()
        while True:
            if stage == 'start':
                if boss_only:
                    find_boss(game, progress, report, save)
                else:
                    progress('速龙巢沿用原阵容，开战。')
                    game.start(point)
                stage, point = game.phase()
                if stage != 'turn':
                    raise RuntimeError('开战后未确认我方回合。')
                first, previous = 0, None
            elif stage == 'turn':
                if len(report['actions']) >= 100:
                    raise RuntimeError('本场超过 100 次操作，已停止。')
                action = game.play(first, previous)
                if 'unit' in action:
                    first = action['unit'] % len(UNITS)
                    previous = action['anchor']
                    desc = f"{action['unit']} 号三技能，{'中排' if previous == ANCHORS[0] else '前排'}中央"
                else:
                    desc = '三只三技能均冷却，放弃本回合'
                progress(f"第 {report['completed']+1} 场，第 {len(report['actions'])+1} 手，{desc}")
                report['actions'].append(action)
                save()
                stage, point = game.phase(after_move=True)
            elif stage in ('loot', 'xp'):
                frame = game.capture()
                if dialog(frame) != (stage, point):
                    raise RuntimeError('结算弹窗发生变化。')
                if stage == 'loot' and not repeat_on(frame, point):
                    game.click(repeat_point(frame, point))
                    game.wait(lambda im: dialog(im) == ('loot', point) and repeat_on(im, point),
                              '未确认绿色续战开关。')
                progress('确认战利品。' if stage == 'loot' else '确认技能点数。')
                game.click(point)
                old_stage = stage
                game.wait(lambda im: dialog(im)[0] != old_stage, '结算未切换。')
                stage, point = game.phase()
                if old_stage == 'loot' and stage == 'xp':
                    continue
                if boss_only and stage != 'start':
                    raise RuntimeError('未返回布阵页，无法检查下一场霸主。')
                if stage not in ('start', 'turn'):
                    raise RuntimeError('未确认下一场速龙巢。')
                report['completed'] += 1
                report['last_battle'] = report['actions']
                report['actions'] = []
                first, previous = 0, None
                progress(f"已完成 {report['completed']} 场，下一场速龙巢已就绪。")
                if max_battles and report['completed'] >= max_battles:
                    report['status'] = 'complete'
                    save()
                    return report
                save()
    except Exception as exc:
        report.update(status='stopped', error=str(exc))
        save()
        try:
            game.capture().save(COMBAT/'raptor-stop.png')
        except RuntimeError:
            pass
        raise


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--battles', type=int)
    parser.add_argument('--boss-only', action='store_true')
    args = parser.parse_args()
    control.reset()
    run_loop(lambda message: print(message, flush=True), args.battles, args.boss_only)
