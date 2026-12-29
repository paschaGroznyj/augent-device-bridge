"""Opt-in native UI/JS-bridge smoke test, with isolated config and no remote connection."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from .app import Api, inline_html
from .controller import Controller
from .version import __version__


def main() -> int:
    from .webview_compat import install
    install()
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
        done = threading.Event()
        received = {}

        class SmokeApi(Api):
            # This method exists only in --self-test, not the normal application.
            def finish_self_test(self, data):
                received['data'] = data
                done.set()

        window = None
        try:
            window = webview.create_window('Device Bridge', html=inline_html(),
                                           js_api=SmokeApi(controller), width=860, height=780,
                                           hidden=True, background_color='#0d0d0d')

            def verify():
                try:
                    if not window.events.loaded.wait(20):
                        raise RuntimeError('Native document did not load')
                    # evaluate_js wraps code in eval(), which WKWebView rejects
                    # under the production CSP. run_js executes a literal script;
                    # the real JS -> Python API delivers the asynchronous result.
                    window.run_js("""
                        void (async () => {
                            const deadline = Date.now() + 35000;
                            while (Date.now() < deadline &&
                                   !(window.pywebview?.api?.finish_self_test &&
                                     document.querySelector('#app')?.children.length)) {
                                await new Promise(resolve => setTimeout(resolve, 100));
                            }
                            try {
                                if (!document.querySelector('#app')?.children.length)
                                    throw new Error('Compiled UI did not initialise');
                                const [version, state] = await Promise.all([
                                    window.pywebview.api.version(), window.pywebview.api.state(0)
                                ]);
                                await window.pywebview.api.finish_self_test({
                                    version, execAvailable: state.exec.available,
                                    execEnabled: state.exec.enabled,
                                    pointerSupported: state.pointer.supported,
                                    title: document.title, uiLoaded: true
                                });
                            } catch (error) {
                                if (window.pywebview?.api?.finish_self_test)
                                    await window.pywebview.api.finish_self_test({error: String(error)});
                            }
                        })();
                    """)
                    if not done.wait(45):
                        raise RuntimeError('Compiled UI or Python API promise did not resolve')
                    data = received['data']
                    if not isinstance(data, dict) or data.get('error'):
                        raise RuntimeError(f'Native JS bridge failed: {data!r}')
                    if (data.get('version') != __version__ or data.get('execAvailable') is not True
                            or data.get('execEnabled') is not False):
                        raise RuntimeError(f'Unexpected real Python API response: {data!r}')
                    if sys.platform == 'darwin' and data.get('pointerSupported') is not False:
                        raise RuntimeError('macOS must not advertise the Windows-only input backend')
                    save(ok=True, ui_loaded=True, js_bridge=True, **data)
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
    code = 0 if outcome['ok'] else 1
    if sys.platform == 'darwin':
        # The Cocoa/WKWebView runtime keeps the process alive after the window is
        # destroyed, so the frozen app would hang until the CI smoke timeout.
        # The report is already on disk; skip the Cocoa teardown and exit now.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    return code
