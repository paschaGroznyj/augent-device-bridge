"""Opt-in native UI/JS-bridge smoke test, with isolated config and no remote connection."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from .app import Api, inline_html
from .controller import Controller
from .version import __version__


def main() -> int:
    import webview

    report = Path(os.environ.get('DEVICE_BRIDGE_SELF_TEST_REPORT', 'self-test.json')).resolve()
    outcome = {'ok': False, 'platform': sys.platform, 'version': __version__}
    lock = threading.Lock()

    def save(**fields):
        with lock:
            outcome.update(fields)
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps(outcome, ensure_ascii=False, indent=2), encoding='utf-8')

    def expire():
        save(ok=False, error='Native webview/JS bridge timed out after 60 seconds')
        os._exit(1)

    watchdog = threading.Timer(60, expire)
    watchdog.daemon = True
    watchdog.start()
    with tempfile.TemporaryDirectory(prefix='devicebridge-smoke-') as tmp:
        old = os.environ.get('DEVICE_BRIDGE_CONFIG')
        os.environ['DEVICE_BRIDGE_CONFIG'] = str(Path(tmp) / 'config.json')
        controller = Controller()
        window = None
        try:
            window = webview.create_window('Device Bridge', html=inline_html(),
                                           js_api=Api(controller), width=860, height=780,
                                           hidden=True, background_color='#0d0d0d')

            def verify():
                try:
                    deadline = time.monotonic() + 35
                    while time.monotonic() < deadline:
                        dom = window.evaluate_js("({title: document.title, "
                            "bridge: typeof window.pywebview?.api?.version === 'function', "
                            "app: !!document.querySelector('#app')?.children.length})")
                        if dom and dom.get('bridge') and dom.get('app'):
                            break
                        time.sleep(0.2)
                    else:
                        raise RuntimeError('Compiled UI or pywebview bridge did not initialise')
                    done = threading.Event()
                    result = {}

                    def receive(data):
                        result['data'] = data
                        done.set()

                    window.evaluate_js('Promise.all([window.pywebview.api.version(), '
                        'window.pywebview.api.state(0)]).then(([version, state]) => '
                        '({version, execAvailable: state.exec.available, execEnabled: state.exec.enabled, '
                        'pointerSupported: state.pointer.supported}))', receive)
                    if not done.wait(15):
                        raise RuntimeError('Python API promise did not resolve')
                    data = result['data']
                    if (data.get('version') != __version__ or data.get('execAvailable') is not True
                            or data.get('execEnabled') is not False):
                        raise RuntimeError(f'Unexpected real Python API response: {data!r}')
                    if sys.platform == 'darwin' and data.get('pointerSupported') is not False:
                        raise RuntimeError('macOS must not advertise the Windows-only input backend')
                    save(ok=True, title=dom['title'], ui_loaded=True, js_bridge=True, **data)
                except Exception as exc:
                    save(ok=False, error=f'{type(exc).__name__}: {exc}')
                finally:
                    window.destroy()

            webview.start(verify, gui='cocoa' if sys.platform == 'darwin' else None,
                          private_mode=True, debug=False)
        except Exception as exc:
            save(ok=False, error=f'{type(exc).__name__}: {exc}')
        finally:
            watchdog.cancel()
            controller.close()
            if old is None:
                os.environ.pop('DEVICE_BRIDGE_CONFIG', None)
            else:
                os.environ['DEVICE_BRIDGE_CONFIG'] = old
    if not report.exists():
        save(ok=False, error='Native webview exited without completing self-test')
    return 0 if outcome['ok'] else 1
