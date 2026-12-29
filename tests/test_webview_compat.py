import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from device_bridge.webview_compat import CSP_API_JS, _LiteralReplyWindow, install


def test_reply_proxy_does_not_change_public_window_method():
    calls = []
    window = SimpleNamespace(run_js=lambda code: calls.append(code),
                             evaluate_js=lambda code: 'original', uid='master')
    proxy = _LiteralReplyWindow(window)
    proxy.evaluate_js('window.returned = 1;')
    assert calls == ['window.returned = 1;']
    assert proxy.uid == 'master'
    assert window.evaluate_js('anything') == 'original'


def test_original_pywebview_success_and_error_envelopes_without_eval():
    from webview.util import js_bridge_call
    scripts = []
    done = threading.Event()

    def receive(code):
        scripts.append(code)
        done.set()

    def fail(value):
        raise ValueError(value)

    def no_eval(code):
        raise AssertionError('Production CSP must not need eval')

    window = SimpleNamespace(_functions={'echo': lambda value: {'got': value}, 'fail': fail},
                             _js_api=None, run_js=receive, evaluate_js=no_eval)
    js_bridge_call(_LiteralReplyWindow(window), 'echo', ['hello'], 'one')
    assert done.wait(3)
    assert '"got": "hello"' in scripts[-1] and 'isError' not in scripts[-1]
    done.clear()
    js_bridge_call(_LiteralReplyWindow(window), 'fail', ['expected-error'], 'two')
    assert done.wait(3)
    assert 'isError: true' in scripts[-1] and 'ValueError' in scripts[-1]


@pytest.mark.skipif(not shutil.which('node'), reason='Node is required for JS closure unit test')
def test_csp_api_closures_preserve_methods_arguments_and_rejection():
    # Unit transport stub only: real Cocoa/JS/Python smoke is a separate CI step.
    script = """
    global.window = {};
    let pending = {}, calls = [];
    window.pywebview = {
      api: {}, _returnValues: {},
      _checkValue: (name, resolve, reject, id) => {pending[id] = {resolve, reject};},
      _jsApiCallback: (name, args, id) => {
        calls.push([name, args]);
        if (name === 'fail') pending[id].reject(new Error('expected'));
        else pending[id].resolve({name, args});
      }
    };
    """ + CSP_API_JS + """
    window.pywebview._createApi([
      {func:'echo', params:['value']}, {func:'nested.echo', params:['a','b']},
      {func:'fail',params:[]}
    ]);
    (async () => {
      const first = await window.pywebview.api.echo({text:'Привет'});
      const second = await window.pywebview.api.nested.echo(1, false);
      let rejected = false;
      try { await window.pywebview.api.fail(); } catch(e) { rejected = e.message === 'expected'; }
      console.log(JSON.stringify({first,second,rejected,length:window.pywebview.api.nested.echo.length}));
    })().catch(e => {console.error(e);process.exit(1)});
    """
    # --disallow-code-generation-from-strings enforces no eval/new Function.
    result = subprocess.run(['node', '--disallow-code-generation-from-strings', '-e', script],
                            check=True, text=True, capture_output=True, encoding='utf-8')
    data = json.loads(result.stdout)
    assert data['first'] == {'name': 'echo', 'args': [{'text': 'Привет'}]}
    assert data['second'] == {'name': 'nested.echo', 'args': [1, False]}
    assert data['rejected'] is True and data['length'] == 2


def test_install_only_on_macos(monkeypatch):
    import webview.util as util
    monkeypatch.setattr(sys, 'platform', 'linux')
    original = util.js_bridge_call
    install()
    assert util.js_bridge_call is original


def test_install_injects_override_before_finish_and_is_idempotent(monkeypatch):
    import webview.util as util
    monkeypatch.setattr(sys, 'platform', 'darwin')
    original = lambda window, platform: ('original-api-script', 'finish-script')
    monkeypatch.setattr(util, 'load_js_files', original)
    monkeypatch.setattr(util, 'js_bridge_call', util.js_bridge_call)
    monkeypatch.setattr(util, '_device_bridge_csp_compat', False, raising=False)
    install()
    injected = util.load_js_files
    code, finish = injected(None, 'cocoa')
    assert code.startswith('original-api-script') and code.endswith(CSP_API_JS)
    assert finish == 'finish-script'
    install()
    assert util.load_js_files is injected
