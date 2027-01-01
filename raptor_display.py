"""Physical desktop pixels, width-scaled HUD and the centered BN board."""
import ctypes
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

import app

HUD_WIDTH = 1341
BOARD_WIDTH, BOARD_HEIGHT = 1366, 768


@contextmanager
def physical_pixels():
    # Only change the worker thread. Tk and the legacy modes keep their DPI
    # context. A system-aware process virtualizes the *other* monitor.
    set_context = getattr(app.user32, 'SetThreadDpiAwarenessContext', None)
    if set_context is None:
        raise RuntimeError('跨屏识别需要支持逐显示器 DPI 的 Windows 10 或更新系统。')
    set_context.argtypes = [ctypes.c_void_p]
    set_context.restype = ctypes.c_void_p
    old = set_context(-4) or set_context(-3)
    if not old:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        set_context(old)


@dataclass(frozen=True)
class Viewport:
    box: tuple

    def __post_init__(self):
        if min(self.size) <= 0:
            raise RuntimeError('游戏客户区不可见。')

    @property
    def size(self):
        x, y, right, bottom = self.box
        return right-x, bottom-y

    @property
    def hud_size(self):
        width, height = self.size
        return HUD_WIDTH, round(height*HUD_WIDTH/width)

    def normalize(self, frame):
        if frame.size != self.size:
            raise RuntimeError('截图尺寸与游戏窗口不符，已停止。')
        if frame.size == self.hud_size:
            return frame
        return frame.resize(self.hud_size)

    def absolute(self, point):
        x, y = point
        w, h = self.hud_size
        if not (0 <= x < w and 0 <= y < h):
            raise RuntimeError('点击点超出游戏窗口，已停止。')
        width, height = self.size
        return (self.box[0] + int((x+.5)*width/w),
                self.box[1] + int((y+.5)*height/h))


def _edge_score(frame, scale):
    # A resize can letterbox the old wave. When the next wave loads the
    # game may fill the client again. Locate the left edge of two red
    # boxers rather than retaining the scale from the previous wave.
    score = 0
    for x, y in ((269, 445), (489, 555)):
        left = round(frame.width/2 + (x-683-83)*scale)
        top = round(frame.height/2 + (y-384-68)*scale)
        sample = frame.crop((left, top, left+round(44*scale), top+round(46*scale)))
        r, g, b = np.asarray(sample.resize((44, 46)), dtype=np.int16).transpose(2, 0, 1)
        coat = (r > 65) & (g < 86) & (b < 95) & (r > g*1.5) & (r > b*1.3)
        score += int(coat[:, 20:].sum()) - int(coat[:, :15].sum())
    return score


def board_scale(frame):
    if not hasattr(frame, '_bn_scale'):
        width, height = frame.width/BOARD_WIDTH, frame.height/BOARD_HEIGHT
        scale = width
        if height < width*.99 and _edge_score(frame, height) > _edge_score(frame, width):
            scale = height
        frame._bn_scale = scale
    return frame._bn_scale


def board_point(frame, point):
    scale = board_scale(frame)
    x, y = point
    return (round(frame.width/2 + (x-BOARD_WIDTH/2)*scale),
            round(frame.height/2 + (y-BOARD_HEIGHT/2)*scale))


def board_crop(frame, point, offsets):
    """Return a sprite patch at the resolution the color masks were trained on."""
    x, y = board_point(frame, point)
    l, t, r, b = offsets
    scale = board_scale(frame) * BOARD_WIDTH / HUD_WIDTH
    rect = (x+round(l*scale), y+round(t*scale), x+round(r*scale), y+round(b*scale))
    patch = frame.crop(rect)
    size = (r-l, b-t)
    return patch if patch.size == size else patch.resize(size)
