"""pywebview 5.4 Cocoa adapter for the production CSP (no unsafe-eval).

Upstream creates API closures with new Function and uses eval for Python replies.
Keep its native transport, argument marshaling and Promise/error envelopes;
change only those two code-generation paths. Version-gated, macOS only.
"""
from __future__ import annotations

import sys
from importlib.metadata import version

CSP_API_JS = r"""
window.pywebview._createApi = function (funcList) {
    function makeFunction(funcName) {
        return function () {
            var id = (Math.random() + '').substring(2);
            var promise = new Promise(function (resolve, reject) {
                window.pywebview._checkValue(funcName, resolve, reject, id);
            });
            window.pywebview._jsApiCallback(funcName, Array.prototype.slice.call(arguments), id);
            return promise;
        };
    }
    for (var i = 0; i < funcList.length; i++) {
        var entry = funcList[i];
        var hierarchy = entry.func.split('.');
        var name = hierarchy.pop();
        var nested = window.pywebview.api;
        for (var j = 0; j < hierarchy.length; j++) {
            if (!nested[hierarchy[j]]) nested[hierarchy[j]] = {};
            nested = nested[hierarchy[j]];
        }
        var fn = makeFunction(entry.func);
        Object.defineProperty(fn, 'length', {value: entry.params.length, configurable: true});
        nested[name] = fn;
        window.pywebview._returnValues[entry.func] = {};
    }
};
"""


class _LiteralReplyWindow:
    """Only upstream js_bridge_call receives this proxy, never application code.

    Its generated reply is a literal assignment; no evaluated result is used.
    Do not alias Window.evaluate_js globally: that would break its public contract.
    """
    def __init__(self, window):
        self._window = window

    def __getattr__(self, name):
        return getattr(self._window, name)

    def evaluate_js(self, code):
        return self._window.run_js(code)


def install() -> None:
    if sys.platform != 'darwin':
        return
    import webview.util as util

    if getattr(util, '_device_bridge_csp_compat', False):
        return
    if version('pywebview') != '5.4':
        raise RuntimeError('Cocoa CSP adapter must be reviewed for this pywebview version')
    original_load = util.load_js_files
    original_call = util.js_bridge_call

    def load_js_files(window, platform):
        code, finish = original_load(window, platform)
        # Override _createApi before upstream executes finish.js/pywebviewready.
        return code + '\n' + CSP_API_JS, finish

    def js_bridge_call(window, func_name, param, value_id):
        return original_call(_LiteralReplyWindow(window), func_name, param, value_id)

    util.load_js_files = load_js_files
    util.js_bridge_call = js_bridge_call
    # Normally install before backend import; also handle an already-loaded Cocoa.
    cocoa = sys.modules.get('webview.platforms.cocoa')
    if cocoa is not None and getattr(cocoa, 'js_bridge_call', None) is original_call:
        cocoa.js_bridge_call = js_bridge_call
    util._device_bridge_csp_compat = True
