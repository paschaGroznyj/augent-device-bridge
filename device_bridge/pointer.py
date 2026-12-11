"""Pointer control for Device Bridge (operation "pointer").

The agent sends a short script of mouse steps; this module validates it and
replays it with SendInput on Windows. Nothing here runs unless the user turned
on both "Команды агента" and "Мышь и клавиатура" and the config is mode=full.

Coordinates are physical pixels of the virtual screen, the same space as
capture_screenshot (primary monitor top-left is 0,0).

All cursor motion is injected with SendInput (MOUSEEVENTF_MOVE | ABSOLUTE),
not SetCursorPos: apps that read pointer input (Paint, XAML/WinUI, games)
ignore SetCursorPos, so a held button drew nothing and clicks landed at the
last *injected* position.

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
MAX_POINTS = 200         # per drag
MAX_TOTAL_POINTS = 1000  # per script
MAX_DRAG_MS = 10000
SAMPLE_PX = 4            # drag sampling step, physical pixels
TRAIL_DRAG = 24          # drag samples are dense: allow a longer cursor lag
SETTLE_S = 0.03          # pause between arriving at a point and pressing a button
MAX_TITLE = 128
BUTTONS = ('left', 'right', 'middle')
KEYS = {
    'move': {'x', 'y', 'duration_ms'},
    'click': {'x', 'y', 'button', 'count', 'mods'},
    'down': {'x', 'y', 'button'},
    'up': {'x', 'y', 'button'},
    'scroll': {'x', 'y', 'dy', 'dx', 'mods'},
    'wait': {'ms'},
    'position': set(),
    'drag': {'points', 'button', 'duration_ms', 'smooth', 'mods'},
    'focus': {'title'},
    'key': {'keys', 'count'},
    'type': {'text'},
}
MAX_KEY_COUNT = 20
MAX_TYPE_CHARS = 500
TYPE_CHAR_S = 0.008      # pause between typed characters: slow apps drop bursts
KEY_GAP_S = 0.03         # pause between repeats of one shortcut

# Modifier names -> virtual-key codes (left-hand keys).
MODIFIERS = {'ctrl': 0x11, 'control': 0x11, 'shift': 0x10, 'alt': 0x12, 'win': 0x5B}
# Named keys -> (virtual-key code, extended flag). Letters/digits/F-keys below.
NAMED_KEYS = {
    'enter': (0x0D, False), 'return': (0x0D, False), 'esc': (0x1B, False), 'escape': (0x1B, False),
    'tab': (0x09, False), 'space': (0x20, False), 'backspace': (0x08, False),
    'delete': (0x2E, True), 'del': (0x2E, True), 'insert': (0x2D, True), 'ins': (0x2D, True),
    'home': (0x24, True), 'end': (0x23, True), 'pageup': (0x21, True), 'pagedown': (0x22, True),
    'left': (0x25, True), 'up': (0x26, True), 'right': (0x27, True), 'down': (0x28, True),
    'apps': (0x5D, True), 'menu': (0x5D, True), 'printscreen': (0x2C, True),
    'plus': (0xBB, False), 'minus': (0xBD, False), 'comma': (0xBC, False), 'period': (0xBE, False),
}
# X11 / xdotool names (what computer-use models are trained on) -> ours.
ALIASES = {
    'page_up': 'pageup', 'prior': 'pageup', 'pgup': 'pageup',
    'page_down': 'pagedown', 'next': 'pagedown', 'pgdn': 'pagedown',
    'kp_enter': 'enter', 'print': 'printscreen', 'equal': 'plus', 'cmd': 'win',
    'super': 'win', 'super_l': 'win', 'super_r': 'win', 'meta': 'win',
    'control_l': 'ctrl', 'control_r': 'ctrl', 'ctrl_l': 'ctrl', 'ctrl_r': 'ctrl',
    'shift_l': 'shift', 'shift_r': 'shift', 'alt_l': 'alt', 'alt_r': 'alt',
}
for _c in 'abcdefghijklmnopqrstuvwxyz0123456789':
    NAMED_KEYS[_c] = (ord(_c.upper()), False)
for _n in range(1, 25):
    NAMED_KEYS[f'f{_n}'] = (0x6F + _n, False)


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
    out, total, npts = [], 0, 0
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
        elif op == 'drag':
            pts = raw.get('points')
            if not isinstance(pts, list) or not 2 <= len(pts) <= MAX_POINTS:
                raise PointerError(f'step {i}: points must be a list of 2..{MAX_POINTS} [x, y] pairs')
            clean = []
            for j, pt in enumerate(pts):
                if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                    raise PointerError(f'step {i}: point {j} must be [x, y]')
                clean.append((_int(pt[0], -MAX_COORD, MAX_COORD, f'step {i}: point {j} x'),
                              _int(pt[1], -MAX_COORD, MAX_COORD, f'step {i}: point {j} y')))
            npts += len(clean)
            if npts > MAX_TOTAL_POINTS:
                raise PointerError(f'script has more than {MAX_TOTAL_POINTS} drag points')
            step['points'] = clean
            button = raw.get('button', 'left')
            if button not in BUTTONS:
                raise PointerError(f'step {i}: button must be left, right or middle')
            step['button'] = button
            smooth = raw.get('smooth', False)
            if type(smooth) is not bool:
                raise PointerError(f'step {i}: smooth must be true or false')
            step['smooth'] = smooth
            ms = _int(raw.get('duration_ms', 0), 0, MAX_DRAG_MS, f'step {i}: duration_ms')
            step['duration_ms'] = ms or _auto_drag_ms(clean)
            total += step['duration_ms'] + 100
        elif op == 'key':
            step['keys'] = parse_keys(raw.get('keys'), i)
            step['count'] = _int(raw.get('count', 1), 1, MAX_KEY_COUNT, f'step {i}: count')
            total += 40 * step['count']
        elif op == 'type':
            text = raw.get('text')
            if not isinstance(text, str) or not 0 < len(text) <= MAX_TYPE_CHARS:
                raise PointerError(f'step {i}: text must be 1..{MAX_TYPE_CHARS} characters')
            text = text.replace('\r\n', '\n')
            if any(ord(c) < 32 and c not in '\n\t' for c in text):
                raise PointerError(f'step {i}: text may contain only printable characters, newline and tab')
            step['text'] = text
            total += 12 * len(text)
        elif op == 'focus':
            title = raw.get('title')
            if not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE \
                    or any(ord(c) < 32 for c in title):
                raise PointerError(f'step {i}: title must be 1..{MAX_TITLE} printable characters')
            step['title'] = title.strip()
            total += 300
        if 'mods' in raw:
            step['mods'] = parse_mods(raw['mods'], i)
            total += 2 * int(SETTLE_S * 1000)
        out.append(step)
    if total > MAX_TOTAL_MS:
        raise PointerError(f'script too long: ~{total} ms, limit {MAX_TOTAL_MS}')
    return out


def parse_keys(value, i=0) -> dict:
    """'ctrl+shift+z' -> {'mods': [vk...], 'vk': int, 'ext': bool, 'name': 'ctrl+shift+z'}.

    Exactly one main key, modifiers do not repeat. A bare modifier ('win')
    is allowed and becomes the main key."""
    if not isinstance(value, str) or not 0 < len(value) <= 40:
        raise PointerError(f'step {i}: keys must be a shortcut like "ctrl+z"')
    parts = [p.strip().casefold() for p in value.split('+')]
    parts = [ALIASES.get(p, p) for p in parts]
    if any(not p for p in parts):
        raise PointerError(f'step {i}: keys must be a shortcut like "ctrl+z" (use "plus" for +)')
    *mods, main = parts
    vks = []
    for m in mods:
        if m not in MODIFIERS:
            raise PointerError(f'step {i}: unknown modifier "{m}" (ctrl, shift, alt, win)')
        if MODIFIERS[m] in vks:
            raise PointerError(f'step {i}: modifier "{m}" repeats')
        vks.append(MODIFIERS[m])
    if main in MODIFIERS:
        vk, ext = MODIFIERS[main], main == 'win'
        if vk in vks:
            raise PointerError(f'step {i}: modifier "{main}" repeats')
    elif main in NAMED_KEYS:
        vk, ext = NAMED_KEYS[main]
    else:
        raise PointerError(f'step {i}: unknown key "{main}"')
    names = {0x11: 'ctrl', 0x10: 'shift', 0x12: 'alt', 0x5B: 'win'}
    name = '+'.join([names[v] for v in vks] + [names[vk] if main in MODIFIERS else main])
    return {'mods': vks, 'vk': vk, 'ext': ext, 'name': name}


def parse_mods(value, i=0) -> dict:
    """'ctrl+shift' -> {'vks': [0x11, 0x10], 'name': 'ctrl+shift'}: modifiers
    held for the duration of a click/drag/scroll (Shift+click, Ctrl+drag)."""
    if not isinstance(value, str) or not 0 < len(value) <= 40:
        raise PointerError(f'step {i}: mods must be like "shift" or "ctrl+shift"')
    parts = [ALIASES.get(p.strip().casefold(), p.strip().casefold()) for p in value.split('+')]
    vks = []
    for m in parts:
        if m not in MODIFIERS:
            raise PointerError(f'step {i}: mods may contain only ctrl, shift, alt, win (got "{m}")')
        if MODIFIERS[m] in vks:
            raise PointerError(f'step {i}: modifier "{m}" repeats')
        vks.append(MODIFIERS[m])
    names = {0x11: 'ctrl', 0x10: 'shift', 0x12: 'alt', 0x5B: 'win'}
    return {'vks': vks, 'name': '+'.join(names[v] for v in vks)}


def _length(pts) -> float:
    return sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:]))


def _auto_drag_ms(pts) -> int:
    """Hand-like speed when the agent gives no duration: ~1.25 px per ms."""
    return int(min(4000, max(200, _length(pts) * 0.8)))


def sample_path(pts, smooth=False, step=SAMPLE_PX) -> list[tuple[int, int]]:
    """Dense points along the polyline (or a Catmull-Rom spline through pts).

    Consecutive samples are at most ~`step` px apart, so the app sees an
    ordinary continuous drag instead of jumps."""
    pts = [tuple(p) for p in pts]
    out = [pts[0]]
    for k in range(len(pts) - 1):
        p1, p2 = pts[k], pts[k + 1]
        n = max(1, math.ceil(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / step))
        if smooth:
            p0 = pts[k - 1] if k else p1
            p3 = pts[k + 2] if k + 2 < len(pts) else p2
            # the curve is longer than the chord; sample a bit denser
            n = max(1, math.ceil(n * 1.3))
        for i in range(1, n + 1):
            t = i / n
            if smooth:
                t2, t3 = t * t, t * t * t
                x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                           + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                           + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            else:
                x, y = p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t
            q = (round(x), round(y))
            if q != out[-1]:
                out.append(q)
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def summary(steps: list[dict]) -> str:
    """Short text for the audit log and UI journal (numbers and enums only)."""
    parts = []
    for s in steps[:8]:
        at = f" {s['x']},{s['y']}" if 'x' in s else ''
        if 'mods' in s:
            at = f" {s['mods']['name']}" + at
        if s['op'] == 'click':
            parts.append(f"click {s['button']}x{s['count']}{at}")
        elif s['op'] in ('down', 'up'):
            parts.append(f"{s['op']} {s['button']}{at}")
        elif s['op'] == 'scroll':
            parts.append(f"scroll {s['dy']},{s['dx']}{at}")
        elif s['op'] == 'wait':
            parts.append(f"wait {s['ms']}")
        elif s['op'] == 'drag':
            (x0, y0), (x1, y1) = s['points'][0], s['points'][-1]
            parts.append(f"drag {s['button']} {len(s['points'])}pt{' smooth' if s['smooth'] else ''}"
                         f" {x0},{y0}->{x1},{y1}")
        elif s['op'] == 'focus':
            parts.append(f"focus {len(s['title'])}ch")
        elif s['op'] == 'key':
            parts.append(f"key {s['keys']['name']}x{s['count']}")
        elif s['op'] == 'type':
            parts.append(f"type {len(s['text'])}ch")   # never the text itself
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

        self._INPUT, self._MOUSEINPUT, self._KEYBDINPUT, self._POINT = INPUT, MOUSEINPUT, KEYBDINPUT, w.POINT
        self._w = w
        self._EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows.argtypes = [self._EnumProc, w.LPARAM]
        u.GetWindowTextLengthW.argtypes = [w.HWND]
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.IsWindowVisible.argtypes = [w.HWND]
        u.IsIconic.argtypes = [w.HWND]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [w.HWND]
        u.BringWindowToTop.argtypes = [w.HWND]
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetWindowThreadProcessId.restype = w.DWORD
        u.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
        u.GetWindow.argtypes = [w.HWND, ctypes.c_uint]
        u.GetWindow.restype = w.HWND
        self._k32 = ctypes.WinDLL('kernel32')
        try:
            dwm = ctypes.WinDLL('dwmapi')
            dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
            self._dwm = dwm
        except OSError:
            self._dwm = None
        u.MapVirtualKeyW.argtypes = [w.UINT, w.UINT]
        u.MapVirtualKeyW.restype = w.UINT
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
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
        # A real input event (MOVE | ABSOLUTE | VIRTUALDESK), normalised to
        # 0..65535 over the virtual screen. Exact for every pixel: Windows maps
        # back with x = nx * (w - 1) / 65535 rounded.
        left, top, width, height = self.screen()
        nx = ((int(x) - left) * 65535 + (width - 1) // 2) // max(1, width - 1)
        ny = ((int(y) - top) * 65535 + (height - 1) // 2) // max(1, height - 1)
        self._send(0x0001 | 0x8000 | 0x4000, dx=nx, dy=ny)

    def _send(self, flags, data=0, dx=0, dy=0):
        inp = self._INPUT(type=0)  # INPUT_MOUSE
        inp.u.mi = self._MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        if self._u.SendInput(1, self._c.byref(inp), self._c.sizeof(self._INPUT)) != 1:
            raise PointerError('Input blocked by Windows (UAC prompt or locked screen?)')

    def button(self, button, down):
        self._send(self._FLAGS[button][0 if down else 1])

    def wheel(self, dy, dx):
        if dy:
            self._send(0x0800, 120 * dy)   # MOUSEEVENTF_WHEEL, positive = away from user
        if dx:
            self._send(0x1000, 120 * dx)   # MOUSEEVENTF_HWHEEL, positive = right

    # ── windows ──
    def _title(self, h) -> str:
        n = self._u.GetWindowTextLengthW(h)
        if n <= 0:
            return ''
        buf = self._c.create_unicode_buffer(n + 1)
        self._u.GetWindowTextW(h, buf, n + 1)
        return buf.value

    def _cloaked(self, h) -> bool:
        if self._dwm is None:
            return False
        v = self._w.DWORD()
        return self._dwm.DwmGetWindowAttribute(h, 14, self._c.byref(v), 4) == 0 and v.value != 0

    def _windows(self):
        found = []

        def cb(h, _):
            if self._u.IsWindowVisible(h) and not self._u.GetWindow(h, 4) and not self._cloaked(h):
                t = self._title(h)
                if t:
                    found.append((h, t))
            return True
        self._u.EnumWindows(self._EnumProc(cb), 0)
        return found

    def foreground(self) -> str:
        h = self._u.GetForegroundWindow()
        return self._title(h)[:120] if h else ''

    def scale(self) -> float:
        f = getattr(self._u, 'GetDpiForSystem', None)
        return round(f() / 96, 2) if f else 1.0

    def _key(self, vk, up):
        inp = self._INPUT(type=1)  # INPUT_KEYBOARD
        inp.u.ki = self._KEYBDINPUT(vk, 0, 2 if up else 0, 0, 0)
        self._u.SendInput(1, self._c.byref(inp), self._c.sizeof(self._INPUT))

    def _send_keys(self, events):
        """events: [(vk, scan, flags)], sent in ONE SendInput call so the
        user's own typing cannot interleave with a shortcut."""
        n = len(events)
        arr = (self._INPUT * n)()
        for k, (vk, scan, flags) in enumerate(events):
            arr[k].type = 1  # INPUT_KEYBOARD
            arr[k].u.ki = self._KEYBDINPUT(vk, scan, flags, 0, 0)
        if self._u.SendInput(n, arr, self._c.sizeof(self._INPUT)) != n:
            raise PointerError('Input blocked by Windows (UAC prompt or locked screen?)')

    def hotkey(self, mods, vk, ext):
        """Modifiers down, key down/up, modifiers up in reverse order.
        Virtual-key codes plus scan codes: shortcuts work in any layout."""
        def sc(v):
            return self._u.MapVirtualKeyW(v, 0) & 0xFF   # MAPVK_VK_TO_VSC
        E, UP = 0x0001, 0x0002                           # EXTENDEDKEY, KEYUP
        ev = [(m, sc(m), E if m == 0x5B else 0) for m in mods]
        f = E if ext else 0
        ev += [(vk, sc(vk), f), (vk, sc(vk), f | UP)]
        ev += [(m, sc(m), (E if m == 0x5B else 0) | UP) for m in reversed(mods)]
        self._send_keys(ev)

    def modifier(self, vk, down):
        """Press or release one modifier (Ctrl/Shift/Alt/Win) on its own."""
        flags = (0x0001 if vk == 0x5B else 0) | (0 if down else 0x0002)
        self._send_keys([(vk, self._u.MapVirtualKeyW(vk, 0) & 0xFF, flags)])

    def type_char(self, ch):
        """One character as KEYEVENTF_UNICODE: independent of the keyboard
        layout (Cyrillic, emoji). Newline and tab go as real Enter/Tab."""
        if ch == '\n':
            return self.hotkey([], 0x0D, False)
        if ch == '\t':
            return self.hotkey([], 0x09, False)
        data = ch.encode('utf-16-le')
        units = [int.from_bytes(data[k:k + 2], 'little') for k in range(0, len(data), 2)]
        U, UP = 0x0004, 0x0002                           # UNICODE, KEYUP
        self._send_keys([(0, c, U) for c in units] + [(0, c, U | UP) for c in units])

    def modifiers_down(self) -> list[int]:
        """Modifier keys the user is physically holding right now."""
        g = self._u.GetAsyncKeyState
        return [vk for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C) if g(vk) & 0x8000]

    def focus(self, title) -> str:
        """Bring the first top-level window whose title matches to the front.

        Windows refuses SetForegroundWindow to background processes; joining
        the foreground thread's input queue (AttachThreadInput) lifts that,
        and a bare ALT tap is the documented-by-behaviour fallback."""
        want = title.casefold()
        wins = self._windows()
        hits = [w for w in wins if w[1].casefold() == want] or \
               [w for w in wins if w[1].casefold().endswith(want)] or \
               [w for w in wins if want in w[1].casefold()]
        if not hits:
            raise PointerError('No visible window with this title')
        h, text = hits[0]
        u = self._u
        if u.IsIconic(h):
            u.ShowWindow(h, 9)  # SW_RESTORE only if minimised: keeps maximised windows maximised
        if u.GetForegroundWindow() != h:
            fg = u.GetForegroundWindow()
            me = self._k32.GetCurrentThreadId()
            other = u.GetWindowThreadProcessId(fg, None) if fg else 0
            attached = bool(other and other != me and u.AttachThreadInput(me, other, True))
            try:
                u.BringWindowToTop(h)
                u.SetForegroundWindow(h)
            finally:
                if attached:
                    u.AttachThreadInput(me, other, False)
        if u.GetForegroundWindow() != h:
            self._key(0x12, False)
            self._key(0x12, True)
            u.SetForegroundWindow(h)
        if u.GetForegroundWindow() != h:
            raise PointerError('Windows did not bring the window to the front')
        return text[:120]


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
        self._trail_len = TRAIL
        self._moved = False      # cursor moved since the last button event
        self._held_mods = []     # modifiers we pressed for a click/drag/scroll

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
        self._held_mods = []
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
                    if op != 'move' or (x, y) != self._expected:
                        self._move(x, y, step.get('duration_ms', 0))
                if op in ('click', 'down') and self._moved:
                    # Let the app process the move before the press: otherwise
                    # some apps hit-test the press at the previous position.
                    self._sleep(SETTLE_S)
                    self._moved = False
                if op in ('click', 'scroll') and 'mods' in step:
                    self._mods_down(step['mods'])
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
                elif op == 'drag':
                    self._drag(step, held, (left, top, width, height))
                elif op == 'focus':
                    self._focus(step['title'])
                elif op == 'key':
                    self._keys(step)
                elif op == 'type':
                    self._type(step['text'])
                self._mods_up()
                done += 1
            x, y = b.pos()
            out = {'x': x, 'y': y, 'steps': done,
                   'screen': {'left': left, 'top': top, 'width': width, 'height': height}}
            for key in ('scale', 'foreground'):
                fn = getattr(b, key, None)
                if fn is not None:
                    try:
                        out[key] = fn()
                    except Exception:
                        pass
            return out
        except PointerError as exc:
            exc.steps_done = done
            raise
        finally:
            for button in reversed(held):
                try:
                    b.button(button, False)
                except Exception:
                    pass
            # after the buttons: a Shift+drag must end as Shift+release
            try:
                self._mods_up()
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
            self._trail = (self._trail + [(nx, ny)])[-self._trail_len:]
            self._moved = True

    def _drag(self, step, held, scr):
        left, top, width, height = scr
        pts = sample_path(step['points'], step['smooth'])
        for x, y in (step['points'][0], step['points'][-1], *pts):
            if not (left <= x < left + width and top <= y < top + height):
                raise PointerError(f'Drag point {x},{y} is outside the screen '
                                   f'({left},{top} {width}x{height})')
        b = self.backend
        self._move(*pts[0], 0)
        self._sleep(SETTLE_S)
        self._check()
        if 'mods' in step:
            self._mods_down(step['mods'])
        held.append(step['button'])
        b.button(step['button'], True)
        self._sleep(SETTLE_S)
        per = step['duration_ms'] / max(1, len(pts) - 1)   # ms per sample
        acc = 0.0
        self._trail_len = TRAIL_DRAG
        try:
            for nx, ny in pts[1:]:
                acc += per
                if acc >= 2:            # sleep in >=2 ms chunks, timers are coarse
                    self._sleep(acc / 1000)
                    acc = 0.0
                self._check()
                b.set_pos(nx, ny)
                self._expected = (nx, ny)
                self._trail = (self._trail + [(nx, ny)])[-self._trail_len:]
            self._sleep(SETTLE_S)
            self._check()
        finally:
            self._trail_len = TRAIL
        b.button(step['button'], False)
        held.remove(step['button'])
        self._moved = False

    def _focus(self, title):
        fn = getattr(self.backend, 'focus', None)
        if fn is None:
            raise PointerError('Window focus is not supported on this system')
        fn(title)
        self._sleep(0.15)   # let the window repaint/activate before the next step
        self._expected = self.backend.pos()
        self._trail = [self._expected]

    def _keyboard(self, name):
        fn = getattr(self.backend, name, None)
        if fn is None:
            raise PointerError('Keyboard input is not supported on this system')
        held = getattr(self.backend, 'modifiers_down', None)
        if held is not None and held():
            # The user holds Ctrl/Alt/Shift/Win: our keys would combine with it.
            raise Takeover('The user is holding a modifier key: keyboard step stopped')
        return fn

    def _mods_down(self, mods):
        fn = self._keyboard('modifier')   # refuses if the user holds a modifier
        for vk in mods['vks']:
            self._held_mods.append(vk)
            fn(vk, True)
        self._sleep(SETTLE_S)             # let the app see the modifier first

    def _mods_up(self):
        mods, self._held_mods = self._held_mods, []
        for vk in reversed(mods):
            self.backend.modifier(vk, False)

    def _keys(self, step):
        fn = self._keyboard('hotkey')
        k = step['keys']
        for n in range(step['count']):
            if n:
                self._sleep(KEY_GAP_S)
            self._check()
            fn(k['mods'], k['vk'], k['ext'])
        self._sleep(KEY_GAP_S)

    def _type(self, text):
        fn = self._keyboard('type_char')
        for n, ch in enumerate(text):
            if n % 20 == 0:
                self._check()
            fn(ch)
            self._sleep(TYPE_CHAR_S)

    def _wait(self, ms):
        left = ms
        while left > 0:
            self._check()
            chunk = min(50, left)
            self._sleep(chunk / 1000)
            left -= chunk
        self._check()
