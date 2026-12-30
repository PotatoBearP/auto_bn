"""Preview the last wave before committing a 速龙巢 fight."""
import time
from collections import Counter
from functools import lru_cache

import numpy as np

import mouse_backend as mouse
from battle_rules import CELLS, position
from raptor import (board_point, channels, deployment, matches, our_turn,
                    raptors, reference, boss_pixels)


@lru_cache(None)
def digit_mask(digit):
    return np.asarray(reference(f'raptor-wave-{digit}')).min(axis=2) > 190


def digit(frame, x, choices):
    mask = np.asarray(frame.crop((x-3, 25, x+15, 42))).min(axis=2) > 190
    windows = np.lib.stride_tricks.sliding_window_view(mask, (15, 12))
    scores = sorted((int(np.count_nonzero(windows != digit_mask(n), axis=(-2, -1)).min()), n)
                    for n in choices)
    return scores[0][1] if scores[0][0] <= 26 and scores[1][0]-scores[0][0] >= 8 else None


def arrow(frame, x):
    r, g, b = channels(frame.crop((x-20, 8, x+20, 52)))
    return ((r > 180) & (g > 50) & (g < 160) & (b < 50)).sum() > 300


def wave(frame):
    if not deployment(frame):
        return None
    center = frame.width//2
    index = digit(frame, center+8, (1, 2, 3))
    total = digit(frame, center+40, (2, 3))
    if not index or not total or index > total:
        return None
    if arrow(frame, center-125) != (index > 1) or arrow(frame, center+124) != (index < total):
        return None
    return index, total


def boss_name(frame):
    return matches(frame, 'boss-name', frame.width-208, frame.height-200, 15)


def candidate_scores(frame):
    scores = {}
    for cell in CELLS:
        x, y = board_point(frame, position(cell))
        scores[cell] = int(boss_pixels(frame.crop((x-55, y-80, x+36, y-5))))
    return scores


def preview(game, progress):
    # The game cursor glows and can hide the arrow, a digit or the boss.
    def park():
        game.check()
        mouse.move(*game.absolute((1145, 115)))
        time.sleep(.13)

    park()
    frame = game.wait(wave, '无法核实攻击波数字和箭头，未开战。')
    index, total = wave(frame)
    while index < total:
        progress(f'预览速龙巢 {index}/{total}，前往下一波。')
        game.click((frame.width//2+124, 30))
        park()
        index += 1
        frame = game.wait(lambda im: wave(im) == (index, total), '攻击波未切换，未开战。')
    time.sleep(.3)
    votes = Counter()
    for _ in range(3):
        frame = game.capture()
        if wave(frame) != (total, total):
            raise RuntimeError('末波预览已改变，未开战。')
        if boss_name(frame):
            return total, True
        scores = candidate_scores(frame)
        if not raptors(frame) and max(scores.values()) < 180:
            raise RuntimeError('末波阵容未显示完整，未投降。')
        votes.update(cell for cell, score in scores.items() if score >= 180)
        time.sleep(.13)
    if not votes:
        return total, False

    # Verify the in-game name. Never surrender an ambiguous candidate.
    for cell, count in votes.most_common():
        if count < 2:
            continue
        frame = game.capture()
        if wave(frame) != (total, total):
            raise RuntimeError('点击候选前末波发生变化。')
        x, y = board_point(frame, position(cell))
        game.click((x, y-28))
        time.sleep(.22)
        frame = game.capture()
        if wave(frame) == (total, total) and boss_name(frame):
            return total, True
    raise RuntimeError('发现暗红色候选，但未核对到速龙霸主名称，未投降。')


def loss_dialog(frame):
    dx, dy = (frame.width-1341)//2, (frame.height-770)//2
    return (matches(frame, 'dim', frame.width-128, 14, 12)
            and matches(frame, 'loss-title', 616+dx, 220+dy, 12)
            and matches(frame, 'loot-ok', 797+dx, 496+dy, 17))


def surrender(game):
    from raptor import repeat_on
    # On this map selecting 撤退 immediately opens the defeat dialog.
    # The orange pass button must never be used to change lineups.
    game.wait(lambda im: our_turn(im) and matches(im, 'flag', 18, 114, 22),
              '未确认进入速龙巢战斗或未找到白旗。')
    game.click((40, 135))
    game.wait(lambda im: our_turn(im) and matches(im, 'menu', 62, 123, 20),
              '白旗菜单未展开，未点击撤退。')
    game.click((100, 138))
    frame = game.wait(loss_dialog, '未确认撤退后的战败结算，未重复点击。', timeout=12)
    ok = frame.width//2 + 192, frame.height//2 + 130
    if not repeat_on(frame, ok):
        game.click((ok[0]-110, ok[1]))
        game.wait(lambda im: loss_dialog(im) and repeat_on(im, ok), '未确认绿色续战开关。')
    game.click(ok)
    game.wait(deployment, '撤退后没有回到速龙巢布阵页。', timeout=25)


def find_boss(game, progress, report, save):
    while True:
        total, found = preview(game, progress)
        report['last_preview'] = {'waves': total, 'boss': found}
        save()
        if found:
            progress(f'末波 {total}/{total} 已核对速龙霸主，开始战斗。')
        else:
            progress(f'末波 {total}/{total} 未发现霸主，开战后白旗撤退。')
        frame = game.capture()
        if wave(frame) != (total, total) or boss_name(frame) != found:
            raise RuntimeError('末波信息发生变化，已停止。')
        if not found and max(candidate_scores(frame).values()) >= 180:
            raise RuntimeError('开战前重新发现疑似霸主，未投降。')
        game.start((frame.width-84, 499))
        if found:
            return
        surrender(game)
        report['rerolls'] += 1
        progress(f"已重开 {report['rerolls']} 次，继续检查新阵容。")
        save()
