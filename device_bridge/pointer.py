"""Pointer control for Device Bridge (operation "pointer").

The agent sends a short script of mouse steps; this module validates it and
replays it with SendInput on Windows. Nothing here runs unless the user turned
on both "Команды агента" and "Управление курсором" and the config is mode=full.

Coordinates are physical pixels of the virtual screen, the same space as
capture_screenshot (primary monitor top-left is 0,0).

Safety:
* the user moving the mouse during a script aborts it (takeover check before
  every step and between interpolation points);
* switching the toggle off or disconnecting cancels a running script;
* held buttons are always released, even on abort or error;
* one script at a time, at most MAX_ACTIONS steps and MAX_TOTAL_MS of time.
"""
from __future__ import annotations

import math
import sys
import threading
import time

MAX_ACTIONS = 50
MAX_MOVE_MS = 3000
MAX_WAIT_MS = 5000
MAX_TOTAL_MS = 30000
MAX_SCROLL = 50          # wheel notches per step
MAX_COORD = 100000
TAKEOVER_PX = 4
TRAIL = 4                # recent interpolation points the OS cursor may lag behind
STEP_MS = 10             # interpolation tick for smooth moves
BUTTONS = ('left', 'right', 'middle')
KEYS = {
    'move': {'x', 'y', 'duration_ms'},
    'click': {'x', 'y', 'button', 'count'},
    'down': {'x', 'y', 'button'},
    'up': {'x', 'y', 'button'},
    'scroll': {'x', 'y', 'dy', 'dx'},
    'wait': {'ms'},
    'position': set(),
}


class PointerError(Exception):
    steps_done = 0


class Takeover(PointerError):
    pass


class Cancelled(PointerError):
    pass


def _int(value, lo, hi, name):
    if type(value) is not int or not lo <= value <= hi:
        raise PointerError(f'{name} must be an integer {lo}..{hi}')
    return value


def validate(actions) -> list[dict]:
    """Strict schema: unknown ops/keys are rejected, never ignored."""
    if not isinstance(actions, list) or not 0 < len(actions) <= MAX_ACTIONS:
        raise PointerError(f'actions must be a list of 1..{MAX_ACTIONS} steps')
    out, total = [], 0
    for i, raw in enumerate(actions):
        if not isinstance(raw, dict) or raw.get('op') not in KEYS:
            raise PointerError(f'step {i}: op must be one of ' + ', '.join(KEYS))
        op = raw['op']
        extra = set(raw) - KEYS[op] - {'op'}
        if extra:
            raise PointerError(f'step {i}: unexpected keys ' + ', '.join(sorted(extra)))
        step = {'op': op}
        if ('x' in raw) != ('y' in raw):
            raise PointerError(f'step {i}: x and y go together')
        if 'x' in raw:
            step['x'] = _int(raw['x'], -MAX_COORD, MAX_COORD, f'step {i}: x')
            step['y'] = _int(raw['y'], -MAX_COORD, MAX_COORD, f'step {i}: y')
        if op == 'move':
            if 'x' not in step:
                raise PointerError(f'step {i}: move needs x and y')
            step['duration_ms'] = _int(raw.get('duration_ms', 0), 0, MAX_MOVE_MS, f'step {i}: duration_ms')
            total += step['duration_ms']
        elif op in ('click', 'down', 'up'):
            button = raw.get('button', 'left')
            if button not in BUTTONS:
                raise PointerError(f'step {i}: button must be left, right or middle')
            step['button'] = button
            if op == 'click':
                step['count'] = _int(raw.get('count', 1), 1, 3, f'step {i}: count')
                total += 60 * step['count']
        elif op == 'scroll':
            step['dy'] = _int(raw.get('dy', 0), -MAX_SCROLL, MAX_SCROLL, f'step {i}: dy')
            step['dx'] = _int(raw.get('dx', 0), -MAX_SCROLL, MAX_SCROLL, f'step {i}: dx')
            if not step['dy'] and not step['dx']:
                raise PointerError(f'step {i}: scroll needs dy or dx')
            total += 30 * (abs(step['dy']) + abs(step['dx']))
        elif op == 'wait':
            step['ms'] = _int(raw.get('ms'), 0, MAX_WAIT_MS, f'step {i}: ms')
            total += step['ms']
        out.append(step)
    if total > MAX_TOTAL_MS:
        raise PointerError(f'script too long: ~{total} ms, limit {MAX_TOTAL_MS}')
    return out


def summary(steps: list[dict]) -> str:
    """Short text for the audit log and UI journal (numbers and enums only)."""
    parts = []
    for s in steps[:8]:
        at = f" {s['x']},{s['y']}" if 'x' in s else ''
        if s['op'] == 'click':
            parts.append(f"click {s['button']}x{s['count']}{at}")
        elif s['op'] in ('down', 'up'):
            parts.append(f"{s['op']} {s['button']}{at}")
        elif s['op'] == 'scroll':
            parts.append(f"scroll {s['dy']},{s['dx']}{at}")
        elif s['op'] == 'wait':
            parts.append(f"wait {s['ms']}")
        else:
            parts.append(f"{s['op']}{at}")
    if len(steps) > 8:
        parts.append(f'+{len(steps) - 8}')
    return '; '.join(parts)


# ── Windows backend ──────────────────────────────────────────────────────
class WinBackend:
    """user32 via ctypes: no extra dependency in the exe."""

    _FLAGS = {'left': (0x0002, 0x0004), 'right': (0x0008, 0x0010), 'middle': (0x0020, 0x0040)}

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self._c = ctypes
        u = ctypes.WinDLL('user32', use_last_error=True)
        ulong_ptr = ctypes.c_size_t

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [('dx', w.LONG), ('dy', w.LONG), ('mouseData', w.DWORD),
                        ('dwFlags', w.DWORD), ('time', w.DWORD), ('dwExtraInfo', ulong_ptr)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [('wVk', w.WORD), ('wScan', w.WORD), ('dwFlags', w.DWORD),
                        ('time', w.DWORD), ('dwExtraInfo', ulong_ptr)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [('uMsg', w.DWORD), ('wParamL', w.WORD), ('wParamH', w.WORD)]

        class _U(ctypes.Union):
            _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT), ('hi', HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [('type', w.DWORD), ('u', _U)]

        self._INPUT, self._MOUSEINPUT, self._POINT = INPUT, MOUSEINPUT, w.POINT
        u.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        u.SendInput.restype = w.UINT
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.GetCursorPos.restype = w.BOOL
        u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        u.SetCursorPos.restype = w.BOOL
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetSystemMetrics.restype = ctypes.c_int
        self._dpi = getattr(u, 'SetThreadDpiAwarenessContext', None)
        if self._dpi is not None:
            self._dpi.argtypes = [ctypes.c_void_p]
            self._dpi.restype = ctypes.c_void_p
        self._u = u

    def prepare(self):
        # Per-monitor v2 for this worker thread only: physical pixels, same as
        # Pillow ImageGrab. The WebView2 window thread is not touched.
        if self._dpi is not None:
            self._dpi(self._c.c_void_p(-4))

    def screen(self):
        g = self._u.GetSystemMetrics
        return g(76), g(77), g(78), g(79)  # SM_X/YVIRTUALSCREEN, SM_CX/CYVIRTUALSCREEN

    def pos(self):
        p = self._POINT()
        if not self._u.GetCursorPos(self._c.byref(p)):
            raise PointerError('Cursor position unavailable (secure desktop or locked screen?)')
        return p.x, p.y

    def set_pos(self, x, y):
        if not self._u.SetCursorPos(int(x), int(y)):
            raise PointerError('Could not move the cursor')

    def _send(self, flags, data=0):
        inp = self._INPUT(type=0)  # INPUT_MOUSE
        inp.u.mi = self._MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
        if self._u.SendInput(1, self._c.byref(inp), self._c.sizeof(self._INPUT)) != 1:
            raise PointerError('Input blocked by Windows (UAC prompt or locked screen?)')

    def button(self, button, down):
        self._send(self._FLAGS[button][0 if down else 1])

    def wheel(self, dy, dx):
        if dy:
            self._send(0x0800, 120 * dy)   # MOUSEEVENTF_WHEEL, positive = away from user
        if dx:
            self._send(0x1000, 120 * dx)   # MOUSEEVENTF_HWHEEL, positive = right


_backend = None
_backend_lock = threading.Lock()


def default_backend():
    global _backend
    with _backend_lock:
        if _backend is None and sys.platform == 'win32':
            try:
                _backend = WinBackend()
            except Exception:
                _backend = False
        return _backend or None


def pointer_available() -> bool:
    return default_backend() is not None


def _near_path(x, y, pts) -> float:
    """Distance from (x, y) to the polyline through pts."""
    if not pts:
        return math.inf
    best = math.hypot(x - pts[0][0], y - pts[0][1])
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        ln = dx * dx + dy * dy
        t = 0.0 if ln == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ln))
        best = min(best, math.hypot(x - (ax + t * dx), y - (ay + t * dy)))
    return best


# ── runner ───────────────────────────────────────────────────────────────
class Pointer:
    def __init__(self, backend=None, sleep=time.sleep):
        self._backend = backend
        self._sleep = sleep
        self._busy = threading.Lock()
        self._cancel = threading.Event()
        self._expected = (0, 0)
        self._trail = []         # recent points of the current move, oldest first

    @property
    def backend(self):
        return self._backend or default_backend()

    def cancel(self):
        self._cancel.set()

    def run(self, actions) -> dict:
        steps = validate(actions)
        b = self.backend
        if b is None:
            raise PointerError('Pointer control is not supported on this system')
        if not self._busy.acquire(blocking=False):
            raise PointerError('Another pointer script is running')
        self._cancel.clear()
        held: list[str] = []
        done = 0
        try:
            b.prepare()
            left, top, width, height = b.screen()
            self._expected = b.pos()
            self._trail = [self._expected]
            for step in steps:
                self._check()
                op = step['op']
                if 'x' in step:
                    x, y = step['x'], step['y']
                    if not (left <= x < left + width and top <= y < top + height):
                        raise PointerError(f'Point {x},{y} is outside the screen '
                                           f'({left},{top} {width}x{height})')
                    self._move(x, y, step.get('duration_ms', 0))
                if op == 'click':
                    for n in range(step['count']):
                        if n:
                            self._sleep(0.04)
                            self._check()
                        held.append(step['button'])
                        b.button(step['button'], True)
                        self._sleep(0.02)
                        b.button(step['button'], False)
                        held.remove(step['button'])
                elif op == 'down':
                    held.append(step['button'])
                    b.button(step['button'], True)
                elif op == 'up':
                    b.button(step['button'], False)
                    if step['button'] in held:
                        held.remove(step['button'])
                elif op == 'scroll':
                    # One notch at a time: apps see a normal wheel, and the
                    # user can still take over between notches.
                    for _ in range(abs(step['dy'])):
                        self._check()
                        b.wheel(1 if step['dy'] > 0 else -1, 0)
                        self._sleep(0.03)
                    for _ in range(abs(step['dx'])):
                        self._check()
                        b.wheel(0, 1 if step['dx'] > 0 else -1)
                        self._sleep(0.03)
                elif op == 'wait':
                    self._wait(step['ms'])
                done += 1
            x, y = b.pos()
            return {'x': x, 'y': y, 'steps': done,
                    'screen': {'left': left, 'top': top, 'width': width, 'height': height}}
        except PointerError as exc:
            exc.steps_done = done
            raise
        finally:
            for button in reversed(held):
                try:
                    b.button(button, False)
                except Exception:
                    pass
            self._busy.release()

    def _check(self):
        if self._cancel.is_set():
            raise Cancelled('Pointer control was switched off on the device')
        x, y = self.backend.pos()
        ex, ey = self._expected
        if math.hypot(x - ex, y - ey) <= TAKEOVER_PX:
            self._trail = [self._expected]
            return
        # GetCursorPos can lag a tick or two behind SetCursorPos during a fast
        # smooth move; a point on the path just travelled is not the user.
        if _near_path(x, y, self._trail) <= TAKEOVER_PX:
            return
        raise Takeover('The user moved the mouse: pointer script stopped')

    def _move(self, x, y, duration_ms):
        b = self.backend
        sx, sy = self._expected
        n = max(1, duration_ms // STEP_MS)
        for i in range(1, n + 1):
            if i > 1:
                self._sleep(STEP_MS / 1000)
                self._check()
            t = i / n
            t = t * t * (3 - 2 * t)  # smoothstep
            nx, ny = round(sx + (x - sx) * t), round(sy + (y - sy) * t)
            b.set_pos(nx, ny)
            # No read-back here: a user move at that instant would be absorbed.
            # Points are inside the virtual screen, so Windows does not clamp;
            # a ClipCursor mismatch only causes a safe false "takeover".
            self._expected = (nx, ny)
            self._trail = (self._trail + [(nx, ny)])[-TRAIL:]

    def _wait(self, ms):
        left = ms
        while left > 0:
            self._check()
            chunk = min(50, left)
            self._sleep(chunk / 1000)
            left -= chunk
        self._check()
