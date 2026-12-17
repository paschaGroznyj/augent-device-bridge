"""Screenshot capture: whole virtual desktop (all monitors) on Windows."""
import io
import json
import uuid

import pytest
from PIL import Image

from device_bridge import transfers
from device_bridge.executor import ExecConfig, Executor, PolicyError
from device_bridge.transfers import FileTransport


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr('device_bridge.transfers.screenshot_available', lambda: True)
    cfg = ExecConfig(tmp_path / 'config' / 'config.json')
    work = tmp_path / 'workspace'
    work.mkdir()
    cfg.data.update(exec_enabled=True, workspace_dir=str(work), blocked_paths=[str(tmp_path / 'blocked')])
    cfg.set_flag('screen_enabled', True)
    return cfg, Executor(cfg)


def png(width, height):
    out = io.BytesIO()
    Image.new('RGB', (width, height), (10, 20, 30)).save(out, format='PNG')
    return out.getvalue()


def test_windows_capture_grabs_all_monitors(env, monkeypatch):
    cfg, ex = env
    t = FileTransport('http://127.0.0.1:1', ex)
    calls = []

    def grab(**kwargs):
        calls.append(kwargs)
        return Image.open(io.BytesIO(png(4160, 1024)))

    monkeypatch.setattr(transfers, '_windows', lambda: True)
    monkeypatch.setattr('PIL.ImageGrab.grab', grab)
    data = t.capture()
    assert calls == [{'all_screens': True}]
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    assert (t.width, t.height) == (4160, 1024)
    assert Image.open(io.BytesIO(data)).size == (4160, 1024)


def test_non_windows_capture_keeps_xdisplay_contract(env, monkeypatch):
    cfg, ex = env
    t = FileTransport('http://127.0.0.1:1', ex)
    calls = []

    def grab(**kwargs):
        calls.append(kwargs)
        return Image.open(io.BytesIO(png(800, 600)))

    monkeypatch.setattr(transfers, '_windows', lambda: False)
    monkeypatch.setattr('PIL.ImageGrab.grab', grab)
    monkeypatch.setattr(transfers.sys, 'platform', 'linux')
    t.capture()
    assert calls == [{'xdisplay': ''}]


def test_capture_still_requires_screen_toggle(env):
    cfg, ex = env
    cfg.set_flag('screen_enabled', False)
    with pytest.raises(PolicyError, match='turned off'):
        FileTransport('http://127.0.0.1:1', ex).capture()


def test_screenshot_metadata_reports_virtual_desktop(env, monkeypatch):
    cfg, ex = env
    t = FileTransport('http://127.0.0.1:1', ex)

    def grab(**kwargs):
        return Image.open(io.BytesIO(png(4160, 1024)))

    monkeypatch.setattr(transfers, '_windows', lambda: True)
    monkeypatch.setattr('PIL.ImageGrab.grab', grab)
    uploaded = {}

    def request(method, identifier, token, timeout, body=None):
        uploaded['body'] = body
        return b'', None

    monkeypatch.setattr(t, 'request', request)
    result = t.run({'operation': 'screenshot', 'transfer_id': str(uuid.uuid4()),
                    'transfer_token': 'x' * 64, 'timeout': 30})
    assert result['status'] == 'ok'
    meta = json.loads(result['output'])
    assert (meta['width'], meta['height']) == (4160, 1024)
    assert Image.open(io.BytesIO(uploaded['body'])).size == (4160, 1024)
