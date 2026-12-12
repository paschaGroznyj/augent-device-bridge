import json
import threading
import time

import pytest

from device_bridge import pointer as P
from device_bridge.core import BridgeClient
from device_bridge.executor import ExecConfig, Executor


class FakeBackend:
    """Records SendInput-level events; `nudge` simulates the user grabbing the mouse."""

    def __init__(self, screen=(0, 0, 1920, 1080), start=(100, 100)):
        self._screen, self.xy, self.events = screen, start, []
        self.nudge_after = None  # number of pos() calls before the user moves the mouse
        self.calls = 0

    def prepare(self):
        self.events.append(('prepare',))

    def screen(self):
        return self._screen

    def pos(self):
        self.calls += 1
        if self.nudge_after is not None and self.calls > self.nudge_after:
            self.xy = (self.xy[0] + 50, self.xy[1])
            self.nudge_after = None
        return self.xy

    def set_pos(self, x, y):
        self.xy = (x, y)
        self.events.append(('move', x, y))

    def button(self, b, down):
        self.events.append(('down' if down else 'up', b))

    def wheel(self, dy, dx):
        self.events.append(('wheel', dy, dx))


def run(actions, backend=None):
    b = backend or FakeBackend()
    return P.Pointer(backend=b, sleep=lambda s: None).run(actions), b


def test_click_double_scroll_and_result():
    out, b = run([{'op': 'click', 'x': 500, 'y': 300},
                  {'op': 'click', 'button': 'right', 'count': 2},
                  {'op': 'scroll', 'dy': -2}])
    assert out == {'x': 500, 'y': 300, 'steps': 3,
                   'screen': {'left': 0, 'top': 0, 'width': 1920, 'height': 1080}}
    assert [e for e in b.events if e[0] != 'prepare'] == [
        ('move', 500, 300), ('down', 'left'), ('up', 'left'),
        ('down', 'right'), ('up', 'right'), ('down', 'right'), ('up', 'right'),
        ('wheel', -1, 0), ('wheel', -1, 0)]


def test_smooth_move_interpolates_and_ends_on_target():
    out, b = run([{'op': 'move', 'x': 1100, 'y': 600, 'duration_ms': 200}])
    moves = [e for e in b.events if e[0] == 'move']
    assert len(moves) == 20 and moves[-1] == ('move', 1100, 600)
    assert out['x'] == 1100


def test_drag_releases_button_when_user_takes_over():
    b = FakeBackend()
    b.nudge_after = 4
    with pytest.raises(P.Takeover) as e:
        run([{'op': 'down', 'x': 200, 'y': 200},
             {'op': 'move', 'x': 900, 'y': 500, 'duration_ms': 500}], b)
    assert e.value.steps_done == 1
    assert b.events[-1] == ('up', 'left')  # кнопка не осталась зажатой


def test_cancel_stops_wait():
    b = FakeBackend()
    ptr = P.Pointer(backend=b, sleep=lambda s: time.sleep(0.001))
    threading.Timer(0.02, ptr.cancel).start()
    with pytest.raises(P.Cancelled):
        ptr.run([{'op': 'wait', 'ms': 5000}])


def test_outside_screen_rejected_before_any_input():
    b = FakeBackend(screen=(-1920, 0, 3840, 1080))
    run([{'op': 'move', 'x': -1900, 'y': 10}], b)  # второй монитор слева — ок
    b2 = FakeBackend()
    with pytest.raises(P.PointerError, match='outside'):
        run([{'op': 'click', 'x': 1920, 'y': 10}], b2)
    assert not [e for e in b2.events if e[0] != 'prepare']


@pytest.mark.parametrize('bad', [
    [], 'click', [{'op': 'hotkey', 'keys': 'x'}], [{'op': 'click', 'x': 1}],
    [{'op': 'click', 'button': 'x1'}], [{'op': 'move', 'x': 1.5, 'y': 2}],
    [{'op': 'move', 'x': True, 'y': 2}], [{'op': 'scroll'}], [{'op': 'click', 'cmd': 'rm'}],
    [{'op': 'wait', 'ms': 5000}] * 7, [{'op': 'position'}] * 51,
])
def test_validation_rejects(bad):
    with pytest.raises(P.PointerError):
        P.validate(bad)


def test_one_script_at_a_time():
    b = FakeBackend()
    gate = threading.Event()
    ptr = P.Pointer(backend=b, sleep=lambda s: gate.wait(1))
    t = threading.Thread(target=lambda: pytest.raises(P.Cancelled, ptr.run, [{'op': 'wait', 'ms': 100}]))
    t.start()
    time.sleep(0.05)
    with pytest.raises(P.PointerError, match='Another'):
        ptr.run([{'op': 'position'}])
    ptr.cancel(); gate.set(); t.join(2)


# ── core: capability и двойная проверка перед запуском ──────────────────
class WS:
    def __init__(self):
        self.sent = []

    def send(self, data):
        self.sent.append(json.loads(data))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(P, 'pointer_available', lambda: True)
    cfg = ExecConfig(tmp_path / 'config.json')
    c = BridgeClient('https://example.org', 'x' * 32, executor=Executor(cfg))
    c._pointer = P.Pointer(backend=FakeBackend(), sleep=lambda s: None)
    return c, cfg


def test_capability_needs_exec_and_pointer(client):
    c, cfg = client
    assert 'pointer' not in c.capabilities()
    cfg.set_pointer_enabled(True)
    assert 'pointer' not in c.capabilities()  # общий доступ выключен
    cfg.set_exec_enabled(True)
    assert 'pointer' in c.capabilities()
    cfg.set_exec_enabled(False)
    assert 'pointer' not in c.capabilities()


def _job(c, ws, actions):
    events = []
    c._callback = lambda k, m: events.append((k, m))
    c._start_pointer(ws, 'sess', 'job', {'actions': actions})
    for _ in range(200):
        if ws.sent:
            break
        time.sleep(0.01)
    return ws.sent[0], events


def test_job_refused_when_off_even_if_server_sends_it(client):
    c, cfg = client
    res, _ = _job(c, WS(), [{'op': 'click', 'x': 1, 'y': 1}])
    assert res['status'] == 'error' and 'off' in res['output']
    assert not [e for e in c._pointer.backend.events if e[0] != 'prepare']


def test_job_runs_and_is_audited(client):
    c, cfg = client
    cfg.data['mode'] = 'full'; cfg.set_exec_enabled(True); cfg.set_pointer_enabled(True)
    res, events = _job(c, WS(), [{'op': 'click', 'x': 10, 'y': 20}])
    assert res['status'] == 'ok' and json.loads(res['output'])['x'] == 10
    assert ('pointer', True) in events and events.count(('pointer', False)) == 1
    audit = (cfg.path.parent / 'exec-audit.log').read_text(encoding='utf-8')
    assert 'pointer: click leftx1 10,20' in audit


def test_switch_off_cancels_running_script(client):
    c, cfg = client
    cfg.data['mode'] = 'full'; cfg.set_exec_enabled(True); cfg.set_pointer_enabled(True)
    c._pointer = P.Pointer(backend=FakeBackend(), sleep=lambda s: time.sleep(0.002))
    ws = WS()
    c._start_pointer(ws, 'sess', 'job', {'actions': [{'op': 'wait', 'ms': 5000}]})
    time.sleep(0.05)
    c.set_pointer_enabled(False)
    for _ in range(200):
        if ws.sent:
            break
        time.sleep(0.01)
    assert ws.sent[0]['status'] == 'error' and 'switched off' in ws.sent[0]['output']


class LaggyBackend(FakeBackend):
    """GetCursorPos отстаёт от SetCursorPos на `lag` тиков, как на реальном Windows."""

    def __init__(self, lag=1, **kw):
        super().__init__(**kw)
        self.lag, self.hist = lag, [self.xy]

    def pos(self):
        self.calls += 1
        if self.nudge_after is not None and self.calls > self.nudge_after:
            self.hist.append((self.hist[-1][0] + 50, self.hist[-1][1] - 40))
            self.nudge_after = None
        return self.hist[max(0, len(self.hist) - 1 - self.lag)]

    def set_pos(self, x, y):
        self.hist.append((x, y))
        self.events.append(('move', x, y))


@pytest.mark.parametrize('lag', [1, 2])
def test_fast_smooth_move_with_lagging_cursor_is_not_takeover(lag):
    b = LaggyBackend(lag=lag, start=(1925, 1177), screen=(0, 0, 2880, 1800))
    out, _ = run([{'op': 'move', 'x': 1440, 'y': 900, 'duration_ms': 600},
                  {'op': 'wait', 'ms': 100}], b)
    assert out['steps'] == 2


def test_user_move_off_path_still_aborts_with_lag():
    b = LaggyBackend(lag=1)
    b.nudge_after = 10
    with pytest.raises(P.Takeover):
        run([{'op': 'move', 'x': 900, 'y': 500, 'duration_ms': 500}], b)


# ── drag / focus ────────────────────────────────────────────────────────
def _segments(events):
    """Moves grouped by button state: [(held, [(x, y), ...]), ...]."""
    out, held, cur = [], False, []
    for e in events:
        if e[0] == 'move':
            cur.append(e[1:])
        elif e[0] in ('down', 'up'):
            out.append((held, cur)); cur = []; held = e[0] == 'down'
    out.append((held, cur))
    return out


def test_drag_is_one_press_with_dense_moves():
    out, b = run([{'op': 'drag', 'points': [[100, 100], [400, 100], [400, 400], [100, 400]]}])
    segs = _segments([e for e in b.events if e[0] != 'prepare'])
    pressed = [pts for held, pts in segs if held]
    assert len(pressed) == 1 and b.events.count(('down', 'left')) == 1
    pts = [(100, 100)] + pressed[0]
    assert pts[-1] == (100, 400)
    gaps = [max(abs(x2 - x1), abs(y2 - y1)) for (x1, y1), (x2, y2) in zip(pts, pts[1:])]
    assert max(gaps) <= P.SAMPLE_PX and (400, 100) in pts and (400, 400) in pts
    assert out['x'] == 100 and out['y'] == 400


def test_smooth_drag_passes_through_points_and_is_curved():
    pts = [(100, 300), (300, 100), (500, 300)]
    path = P.sample_path(pts, smooth=True)
    assert path[0] == pts[0] and path[-1] == pts[-1] and (300, 100) in path
    # a polyline would hit (200, 200); the spline bulges above it
    near = min(path, key=lambda p: abs(p[0] - 200))
    assert near[1] < 200
    gaps = [max(abs(x2 - x1), abs(y2 - y1)) for (x1, y1), (x2, y2) in zip(path, path[1:])]
    assert max(gaps) <= P.SAMPLE_PX


def test_drag_released_on_takeover():
    b = FakeBackend()
    b.nudge_after = 30
    with pytest.raises(P.Takeover):
        run([{'op': 'drag', 'points': [[100, 100], [900, 100]], 'duration_ms': 800}], b)
    assert b.events[-1] == ('up', 'left')


@pytest.mark.parametrize('lag', [1, 3, 8])
def test_fast_drag_with_lagging_cursor_is_not_takeover(lag):
    b = LaggyBackend(lag=lag, screen=(0, 0, 2880, 1800))
    out, _ = run([{'op': 'drag', 'points': [[200, 200], [1800, 1200]], 'smooth': True}], b)
    assert out['steps'] == 1


def test_press_waits_after_move():
    slept = []
    b = FakeBackend()
    P.Pointer(backend=b, sleep=slept.append).run([{'op': 'click', 'x': 500, 'y': 300}])
    assert P.SETTLE_S in slept


class FocusBackend(FakeBackend):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.focused = None

    def focus(self, title):
        if title != 'Paint':
            raise P.PointerError('No visible window with this title')
        self.focused = title
        return 'Без имени - Paint'

    def foreground(self):
        return self.focused or 'Chrome'

    def scale(self):
        return 2.0


def test_focus_and_result_reports_foreground_and_scale():
    b = FocusBackend()
    out, _ = run([{'op': 'focus', 'title': 'Paint'}, {'op': 'click', 'x': 10, 'y': 10}], b)
    assert out['foreground'] == 'Paint' and out['scale'] == 2.0
    with pytest.raises(P.PointerError, match='No visible window'):
        run([{'op': 'focus', 'title': 'Word'}], FocusBackend())


@pytest.mark.parametrize('bad', [
    [{'op': 'drag', 'points': [[1, 1]]}],
    [{'op': 'drag', 'points': [[1, 1], [2]]}],
    [{'op': 'drag', 'points': [[1, 1], [2, 2.5]]}],
    [{'op': 'drag', 'points': [[1, 1]] * 201}],
    [{'op': 'drag', 'points': [[1, 1], [2, 2]], 'smooth': 1}],
    [{'op': 'drag', 'points': [[1, 1], [2, 2]], 'x': 1, 'y': 1}],
    [{'op': 'drag', 'points': [[1, 1]] * 200, 'duration_ms': 100}] * 6,
    [{'op': 'focus', 'title': ''}], [{'op': 'focus', 'title': 'a\nb'}], [{'op': 'focus'}],
    [{'op': 'focus', 'title': 'x' * 129}],
])
def test_drag_focus_validation_rejects(bad):
    with pytest.raises(P.PointerError):
        P.validate(bad)


def test_drag_outside_screen_rejected_before_press():
    b = FakeBackend()
    with pytest.raises(P.PointerError, match='outside'):
        run([{'op': 'drag', 'points': [[10, 10], [1919, 10], [1930, 10]]}], b)
    assert ('down', 'left') not in b.events


def test_summary_has_no_title_text():
    s = P.summary(P.validate([{'op': 'focus', 'title': 'Secret doc'},
                              {'op': 'drag', 'points': [[1, 2], [3, 4]], 'smooth': True}]))
    assert 'Secret' not in s and 'drag left 2pt smooth 1,2->3,4' in s


# ── keyboard ─────────────────────────────────────────────────────────────
class KeyBackend(FakeBackend):
    def __init__(self, held=()):
        super().__init__()
        self.held = list(held)

    def hotkey(self, mods, vk, ext):
        self.events.append(('hotkey', tuple(mods), vk, ext))

    def type_char(self, ch):
        self.events.append(('char', ch))

    def modifiers_down(self):
        return self.held


def kb(events):
    return [e for e in events if e[0] in ('hotkey', 'char')]


@pytest.mark.parametrize('keys,mods,vk,ext,name', [
    ('ctrl+z', (0x11,), 0x5A, False, 'ctrl+z'),
    ('Ctrl + Shift + S', (0x11, 0x10), 0x53, False, 'ctrl+shift+s'),
    ('delete', (), 0x2E, True, 'delete'),
    ('alt+f4', (0x12,), 0x73, False, 'alt+f4'),
    ('ctrl+plus', (0x11,), 0xBB, False, 'ctrl+plus'),
    ('win', (), 0x5B, True, 'win'),
    ('shift+left', (0x10,), 0x25, True, 'shift+left'),
])
def test_parse_keys(keys, mods, vk, ext, name):
    k = P.parse_keys(keys)
    assert (tuple(k['mods']), k['vk'], k['ext'], k['name']) == (mods, vk, ext, name)


@pytest.mark.parametrize('keys', ['', 'ctrl+', 'ctrl+ctrl+z', 'hyper+z', 'ctrl+zz', 'z+ctrl',
                                  5, None, 'a' * 41])
def test_parse_keys_rejects(keys):
    with pytest.raises(P.PointerError):
        P.parse_keys(keys)


def test_key_and_type_run_in_order():
    b = KeyBackend()
    out, _ = run([{'op': 'key', 'keys': 'ctrl+z', 'count': 3},
                  {'op': 'type', 'text': 'Привет\r\n!'},
                  {'op': 'key', 'keys': 'enter'}], b)
    assert out['steps'] == 3
    assert kb(b.events) == [('hotkey', (0x11,), 0x5A, False)] * 3 + \
        [('char', c) for c in 'Привет\n!'] + [('hotkey', (), 0x0D, False)]


@pytest.mark.parametrize('bad', [
    {'op': 'key'}, {'op': 'key', 'keys': 'ctrl+z', 'count': 0}, {'op': 'key', 'keys': 'ctrl+z', 'count': 21},
    {'op': 'key', 'keys': 'ctrl+z', 'x': 1, 'y': 1}, {'op': 'type', 'text': ''}, {'op': 'type', 'text': 'a' * 501},
    {'op': 'type', 'text': 'a\x1bb'}, {'op': 'type', 'text': 5},
])
def test_keyboard_validation(bad):
    with pytest.raises(P.PointerError):
        P.validate([bad])


def test_held_modifier_stops_keyboard_before_any_key():
    b = KeyBackend(held=[0x11])
    with pytest.raises(P.Takeover):
        run([{'op': 'type', 'text': 'abc'}], b)
    assert kb(b.events) == []


def test_keyboard_unsupported_backend():
    with pytest.raises(P.PointerError, match='Keyboard'):
        run([{'op': 'key', 'keys': 'ctrl+a'}])


def test_type_is_not_logged():
    s = P.summary(P.validate([{'op': 'type', 'text': 'секрет'}, {'op': 'key', 'keys': 'Ctrl+A', 'count': 2}]))
    assert 'секрет' not in s
    assert s == 'type 6ch; key ctrl+ax2'


def test_mouse_moved_during_typing_stops():
    b = KeyBackend()
    b.nudge_after = 3
    with pytest.raises(P.Takeover):
        run([{'op': 'type', 'text': 'x' * 100}], b)
    assert 0 < len(kb(b.events)) < 100


# ── modifiers held during mouse steps, X11 key names ─────────────────────
class ModBackend(KeyBackend):
    def modifier(self, vk, down):
        self.events.append(('mod', vk, down))

    def button(self, b, down):
        self.events.append(('button', b, down))


def mb(events):
    return [e for e in events if e[0] in ('mod', 'button', 'wheel')]


def test_shift_click_wraps_press():
    b = ModBackend()
    out, _ = run([{'op': 'click', 'x': 50, 'y': 60, 'mods': 'Shift'}], b)
    assert out['steps'] == 1
    assert mb(b.events) == [('mod', 0x10, True), ('button', 'left', True),
                            ('button', 'left', False), ('mod', 0x10, False)]


def test_ctrl_shift_drag_releases_button_before_mods_in_reverse():
    b = ModBackend()
    run([{'op': 'drag', 'points': [[10, 10], [200, 10]], 'mods': 'ctrl+shift'}], b)
    ev = mb(b.events)
    assert ev[:3] == [('mod', 0x11, True), ('mod', 0x10, True), ('button', 'left', True)]
    assert ev[-3:] == [('button', 'left', False), ('mod', 0x10, False), ('mod', 0x11, False)]


def test_ctrl_scroll():
    b = ModBackend()
    run([{'op': 'scroll', 'x': 300, 'y': 300, 'dy': -2, 'mods': 'ctrl'}], b)
    ev = [e[:2] if e[0] == 'wheel' else e for e in mb(b.events)]
    assert ev[0] == ('mod', 0x11, True) and ev[-1] == ('mod', 0x11, False)
    assert sum(1 for e in b.events if e[0] == 'wheel') == 2


def test_mods_released_on_takeover_mid_drag():
    b = ModBackend()
    b.nudge_after = 20
    with pytest.raises(P.Takeover):
        run([{'op': 'drag', 'points': [[10, 10], [900, 10]], 'mods': 'shift'}], b)
    ev = mb(b.events)
    assert ev[-2:] == [('button', 'left', False), ('mod', 0x10, False)]


def test_mods_refused_when_user_holds_modifier():
    b = ModBackend()
    b.held = [0x12]
    with pytest.raises(P.Takeover):
        run([{'op': 'click', 'x': 5, 'y': 5, 'mods': 'shift'}], b)
    assert mb(b.events) == []


def test_mods_not_supported_backend():
    with pytest.raises(P.PointerError, match='Keyboard'):
        run([{'op': 'click', 'x': 5, 'y': 5, 'mods': 'shift'}])


@pytest.mark.parametrize('bad', [
    {'op': 'click', 'x': 1, 'y': 1, 'mods': 'shift+z'}, {'op': 'click', 'x': 1, 'y': 1, 'mods': ''},
    {'op': 'click', 'x': 1, 'y': 1, 'mods': 'ctrl+ctrl'}, {'op': 'scroll', 'dy': 1, 'mods': 5},
    {'op': 'move', 'x': 1, 'y': 1, 'mods': 'shift'}, {'op': 'down', 'x': 1, 'y': 1, 'mods': 'shift'},
])
def test_mods_validation(bad):
    with pytest.raises(P.PointerError):
        P.validate([bad])


def test_summary_shows_mods():
    s = P.summary(P.validate([{'op': 'click', 'x': 1, 'y': 2, 'mods': 'shift'}]))
    assert s == 'click leftx1 shift 1,2'


@pytest.mark.parametrize('keys,name', [
    ('Return', 'return'), ('Page_Up', 'pageup'), ('Page_Down', 'pagedown'), ('BackSpace', 'backspace'),
    ('ctrl+shift+Escape', 'ctrl+shift+escape'), ('super+e', 'win+e'), ('Control_L+a', 'ctrl+a'),
    ('Prior', 'pageup'), ('KP_Enter', 'enter'), ('ctrl+equal', 'ctrl+plus'),
])
def test_x11_key_names(keys, name):
    assert P.parse_keys(keys)['name'] == name


def test_job_key_and_mods_pass_core_validation(client):
    """core.py проверяет скрипт для журнала; run() должен получать сырой скрипт,
    иначе разобранные key/mods (dict) не проходят вторую проверку."""
    c, cfg = client
    cfg.data['mode'] = 'full'; cfg.set_exec_enabled(True); cfg.set_pointer_enabled(True)
    c._pointer = P.Pointer(backend=ModBackend(), sleep=lambda s: None)
    res, _ = _job(c, WS(), [{'op': 'key', 'keys': 'ctrl+z'},
                            {'op': 'click', 'x': 10, 'y': 20, 'mods': 'shift'},
                            {'op': 'type', 'text': 'ab'}])
    assert res['status'] == 'ok', res['output']
    assert ('hotkey', (0x11,), 0x5A, False) in c._pointer.backend.events
