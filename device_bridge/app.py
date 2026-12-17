"""Desktop entry point: WebView2 window (pywebview) + TypeScript UI.

No local HTTP port is opened: the UI calls Python through pywebview's js_api
bridge (window.pywebview.api.*), so other processes cannot drive the client.
"""
from __future__ import annotations

import os
import re
import subprocess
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

    def __init__(self, controller: Controller, picker=None):
        self._c = controller
        self._picker = picker  # () -> str | None, the native folder dialog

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

    def set_perm(self, name, value):
        return self._c.set_perm(str(name), bool(value))

    def set_files_scope(self, scope):
        return self._c.set_files_scope(str(scope))

    def set_commands_scope(self, scope):
        return self._c.set_commands_scope(str(scope))

    def choose_folder(self):
        """Native folder dialog; the path never comes from page script."""
        if self._picker is None:
            return {'ok': False, 'error': 'Выбор папки недоступен.'}
        path = self._picker(self._c.workspace_path())
        if not path:
            return {'ok': False, 'cancelled': True}
        return self._c.set_workspace(path)

    def unlock_builtin(self, path):
        """Open one entry of the built-in protected list (the path must be on it)."""
        return self._c.unlock_path(str(path or ''), builtin_only=True)

    def unlock_pick(self, kind):
        """Native dialog: a folder or a program inside a protected folder."""
        if self._picker is None:
            return {'ok': False, 'error': 'Выбор недоступен.'}
        kind = 'file' if kind == 'file' else 'folder'
        path = self._picker(None, kind)
        if not path:
            return {'ok': False, 'cancelled': True}
        return self._c.unlock_path(path)

    def lock_path(self, path):
        return self._c.lock_path(str(path or ''))

    def open_folder(self):
        path = self._c.workspace_path()
        if not path or not os.path.isdir(path):
            return {'ok': False}
        try:
            if sys.platform == 'win32':
                os.startfile(path)  # noqa: S606 — only the configured folder
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', path],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return {'ok': False}
        return {'ok': True}

    def clear_log(self):
        return self._c.clear_log()


def main():
    import webview

    controller = Controller()
    holder = {}

    def pick(current, kind='folder'):
        if kind == 'file':
            res = holder['w'].create_file_dialog(
                webview.OPEN_DIALOG, directory=current or '',
                file_types=('Программы (*.exe;*.bat;*.cmd;*.ps1)', 'Все файлы (*.*)'))
        else:
            res = holder['w'].create_file_dialog(webview.FOLDER_DIALOG, directory=current or '')
        return (res[0] if isinstance(res, (list, tuple)) else res) if res else None

    window = webview.create_window(
        'Device Bridge', html=inline_html(), js_api=Api(controller, picker=pick),
        width=860, height=780, min_size=(720, 640), background_color='#0d0d0d')
    holder['w'] = window
    window.events.closing += lambda: controller.close()
    webview.start(private_mode=True, debug='--debug' in sys.argv)


if __name__ == '__main__':
    main()
