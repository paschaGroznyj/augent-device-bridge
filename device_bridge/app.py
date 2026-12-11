"""Desktop entry point: WebView2 window (pywebview) + TypeScript UI.

No local HTTP port is opened: the UI calls Python through pywebview's js_api
bridge (window.pywebview.api.*), so other processes cannot drive the client.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .controller import Controller
from .version import __version__


def web_root() -> Path:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    return base / 'web' if (base / 'web').is_dir() else base / 'device_bridge' / 'web'


def inline_html() -> str:
    """index.html with CSS/JS inlined: WebView2 gets a single document via
    NavigateToString, so neither file:// module loading nor a local HTTP
    server is needed."""
    root = web_root()
    html = (root / 'index.html').read_text(encoding='utf-8')
    for m in re.findall(r'<link rel="stylesheet"[^>]*href="\./([^"]+)"[^>]*>', html):
        css = (root / m).read_text(encoding='utf-8')
        html = re.sub(r'<link rel="stylesheet"[^>]*href="\./' + re.escape(m) + r'"[^>]*>',
                      lambda _: '<style>' + css + '</style>', html)
    for m in re.findall(r'<script type="module"[^>]*src="\./([^"]+)"[^>]*></script>', html):
        js = (root / m).read_text(encoding='utf-8').replace('</script', '<\\/script')
        html = re.sub(r'<script type="module"[^>]*src="\./' + re.escape(m) + r'"[^>]*></script>',
                      lambda _: '<script type="module">' + js + '</script>', html)
    return html


class Api:
    """Exposed to JS. Only JSON-serialisable arguments/results."""

    def __init__(self, controller: Controller):
        self._c = controller

    def version(self):
        return __version__

    def state(self, since=0):
        return self._c.state(int(since or 0))

    def connect(self, url, token):
        return self._c.connect(str(url or ''), str(token or ''))

    def disconnect(self):
        return self._c.disconnect()

    def set_exec(self, value):
        return self._c.set_exec(bool(value))

    def set_pointer(self, value):
        return self._c.set_pointer(bool(value))

    def clear_log(self):
        return self._c.clear_log()


def main():
    import webview

    controller = Controller()
    window = webview.create_window(
        'Device Bridge', html=inline_html(), js_api=Api(controller),
        width=860, height=780, min_size=(720, 640), background_color='#0d0d0d')
    window.events.closing += lambda: controller.close()
    webview.start(private_mode=True, debug='--debug' in sys.argv)


if __name__ == '__main__':
    main()
