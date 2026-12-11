import threading
import time

from device_bridge.controller import Controller
from device_bridge.executor import ExecConfig


class Fake:
    def __init__(self, url, token, on_event=None, executor=None):
        self.emit, self.executor, self.token = on_event, executor, token
        self.stopped = threading.Event()
        self.exec_calls = []

    def set_exec_enabled(self, v):
        self.exec_calls.append(v)
        self.executor.config.set_exec_enabled(v)

    def stop(self):
        self.stopped.set()

    def run(self):
        self.emit('status', 'connecting')
        if self.token == 'bad':
            self.emit('status', 'unauthorized')
            return
        self.emit('status', 'online')
        self.emit('notification', 'привет')
        self.emit('notification', '')  # невалидное — отбрасывается
        self.stopped.wait()
        self.emit('status', 'stopped')


def wait(pred, t=2.0):
    end = time.time() + t
    while time.time() < end:
        if pred():
            return True
        time.sleep(.02)
    return False


def make(tmp_path):
    return Controller(client_factory=Fake, exec_config=ExecConfig(tmp_path / 'c.json'))


def test_connect_online_messages_disconnect(tmp_path):
    c = make(tmp_path)
    assert c.connect('https://example.org', 'tok')['ok']
    assert wait(lambda: c.state()['status'] == 'online' and c.state()['messages'])
    s = c.state()
    assert [m['text'] for m in s['messages']] == ['привет']
    assert c.state(s['cursor'])['messages'] == []
    assert c.connect('https://example.org', 'tok')['error'] == 'busy'
    assert c.disconnect()['ok']
    assert wait(lambda: not c.state()['active'])
    assert c.state()['status'] == 'stopped'


def test_unauthorized_sticks(tmp_path):
    c = make(tmp_path)
    c.connect('https://example.org', 'bad')
    assert wait(lambda: not c.state()['active'])
    assert c.state()['status'] == 'unauthorized'


def test_validation(tmp_path):
    c = make(tmp_path)
    assert c.connect('https://example.org', '')['error'] == 'token'
    assert c.connect('https://example.org', 'a\nb')['error'] == 'token'
    assert c.connect('ftp://example.org', 't')['error'] == 'url'
    assert c.connect('http://example.org', 't')['error'] == 'url'  # только https вне loopback
    assert not c.state()['active']


def test_exec_toggle_persists_and_reaches_client(tmp_path):
    c = make(tmp_path)
    assert c.state()['exec']['enabled'] is False
    assert c.set_exec(True)['enabled'] is True
    assert ExecConfig(tmp_path / 'c.json').exec_enabled is True
    c.connect('https://example.org', 'tok')
    wait(lambda: c.state()['status'] == 'online')
    c.set_exec(False)
    assert c._client.exec_calls == [False]
    c.close()


def test_stale_events_ignored(tmp_path):
    c = make(tmp_path)
    c.connect('https://example.org', 'tok')
    wait(lambda: c.state()['status'] == 'online')
    old = c._sink(c._generation - 1)
    old('notification', 'чужое')
    assert all(m['text'] != 'чужое' for m in c.state()['messages'])
    c.close()


def test_i18n_covers_core_messages():
    """Все фиксированные строки core.py, уходящие в журнал, переведены."""
    import ast, pathlib
    from device_bridge import i18n
    src = pathlib.Path(__file__).resolve().parents[1] / 'device_bridge' / 'core.py'
    left = []
    for node in ast.walk(ast.parse(src.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) \
                and '. Check' in node.value.value:
            if i18n.tr(node.value.value) == node.value.value:
                left.append(node.value.value)
        if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == '_emit' and len(node.args) == 2:
            kind, msg = node.args
            if isinstance(kind, ast.Constant) and kind.value in ('log', 'error') and isinstance(msg, ast.Constant):
                if i18n.tr(msg.value) == msg.value:
                    left.append(msg.value)
    assert left == []
    assert i18n.tr('Command finished, exit 0') == 'Команда завершена, код 0'
    assert i18n.tr('WebSocket handshake HTTP 401').endswith('401')
