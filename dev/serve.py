"""Dev/test harness: serves the built UI in a normal browser and maps
window.pywebview.api.* to POST /api/<method> on 127.0.0.1 (loopback only).

  python dev/serve.py [--port 18230] [--fake]

--fake replaces BridgeClient with a scripted client (no network), so the UI can
be exercised: connecting → online → notifications → exec → disconnect.
Never shipped in the exe.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from device_bridge.app import Api, inline_html, web_root  # noqa: E402
from device_bridge.controller import Controller  # noqa: E402
from device_bridge.executor import ExecConfig  # noqa: E402

SHIM = b"""<script>
window.pywebview={api:new Proxy({},{get:(_,m)=>m==='then'?undefined:(...a)=>fetch('/api/'+m,{method:'POST',
headers:{'Content-Type':'application/json'},body:JSON.stringify(a)}).then(r=>r.json())})};
setTimeout(()=>window.dispatchEvent(new Event('pywebviewready')),30);
</script>"""


class FakeClient:
    """Scripted stand-in for BridgeClient (same constructor/run/stop/set_exec_enabled)."""

    def __init__(self, url, token, on_event=None, executor=None):
        self.emit, self.executor = on_event, executor
        self.stopped = threading.Event()
        self.token = token

    def set_exec_enabled(self, value):
        self.executor.config.set_exec_enabled(value)

    def set_pointer_enabled(self, value):
        self.executor.config.set_pointer_enabled(value)
        if value:
            threading.Thread(target=self._fake_pointer, daemon=True).start()

    def _fake_pointer(self):
        # Имитация скрипта курсора: индикатор «Агент двигает мышь» на ~3 с.
        time.sleep(.3)
        self.emit('pointer', True)
        self.emit('log', 'Agent controls the pointer: move 640,360; click leftx1 640,360; scroll -3,0')
        if self.stopped.wait(3):
            return
        self.emit('pointer', False)
        self.emit('log', 'Pointer script finished')

    def stop(self):
        self.stopped.set()

    def run(self):
        e = self.emit
        e('status', 'connecting')
        if self.token == 'bad':
            time.sleep(.3)
            e('log', 'WebSocket handshake HTTP 401')
            e('status', 'unauthorized')
            e('error', 'Connection refused: token expired/revoked, another client active, or ingress denied access. Reconnect manually after checking.')
            return
        time.sleep(.4)
        e('status', 'online')
        e('log', 'Ping answered')
        for text in ('Сборка завершена: 12 тестов прошли, отчёт лежит в AuGent-Workspace/report.html',
                     'Напоминание: в 18:00 созвон по релизу v1.1.0'):
            time.sleep(.2)
            e('notification', text)
            e('log', 'Notification queued')
        e('log', 'Running command')
        e('log', 'Command finished, exit 0')
        self.stopped.wait()
        e('status', 'stopped')


def make_handler(api):
    web = web_root()

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(web), **kw)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path in ('/', '/index.html') or self.path.startswith('/?'):
                body = inline_html().encode().replace(b'<head>', b'<head>' + SHIM, 1)
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def do_POST(self):
            name = self.path.removeprefix('/api/')
            fn = getattr(api, name, None) if not name.startswith('_') else None
            args = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'[]')
            out = json.dumps(fn(*args) if fn else {'error': 'no method'}, ensure_ascii=False).encode()
            self.send_response(200 if fn else 404)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(out)
    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=18230)
    ap.add_argument('--fake', action='store_true')
    ap.add_argument('--config')
    ap.add_argument('--pick', action='append', default=[],
                    help='paths returned by the fake folder dialog, in order')
    a = ap.parse_args()
    cfg = ExecConfig(Path(a.config)) if a.config else None
    if a.fake:
        import device_bridge.controller as ctl
        ctl.pointer_available = lambda: True  # UI-стенд на Linux: показать переключатель курсора
        ctl.screenshot_available = lambda: True
    c = Controller(client_factory=FakeClient if a.fake else __import__('device_bridge.core', fromlist=['BridgeClient']).BridgeClient,
                   exec_config=cfg)
    picks = list(a.pick)
    picker = (lambda cur, kind='folder': picks.pop(0) if picks else None) if a.fake else None
    ThreadingHTTPServer(('127.0.0.1', a.port), make_handler(Api(c, picker=picker))).serve_forever()


if __name__ == '__main__':
    main()
