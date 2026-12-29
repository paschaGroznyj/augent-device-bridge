"""Spec structure tested without pretending a Linux host can compile a macOS app."""
import importlib.util
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace, ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def release_module():
    spec = importlib.util.spec_from_file_location('release_tools', ROOT / 'tools/release.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('os_name', ['win32', 'darwin'])
def test_native_spec(os_name, monkeypatch):
    monkeypatch.setattr(sys, 'platform', os_name)
    calls = {}
    # Stub packaging hooks too: this is spec structure, not cross-compilation.
    for name in ('PyInstaller', 'PyInstaller.utils', 'PyInstaller.utils.hooks'):
        module = ModuleType(name)
        if name.endswith('hooks'):
            module.copy_metadata = lambda package: []
        monkeypatch.setitem(sys.modules, name, module)

    def record(name):
        def create(*args, **kwargs):
            calls[name] = kwargs
            return SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[])
        return create

    runpy.run_path(str(ROOT / 'device-bridge.spec'), init_globals={
        'SPECPATH': str(ROOT), **{k: record(k) for k in ('Analysis', 'PYZ', 'EXE', 'COLLECT', 'BUNDLE')}})
    assert calls['EXE']['console'] is False
    hidden = calls['Analysis']['hiddenimports']
    if os_name == 'darwin':
        assert 'webview.platforms.cocoa' in hidden
        assert 'pythonnet' not in hidden and 'clr_loader' not in hidden
        assert calls['BUNDLE']['name'] == 'DeviceBridge.app'
        assert calls['BUNDLE']['bundle_identifier'] == 'ru.augent.devicebridge'
        assert calls['BUNDLE']['info_plist']['CFBundleShortVersionString'] == release_module().VERSION
    else:
        assert 'webview.platforms.edgechromium' in hidden
        assert 'BUNDLE' not in calls


def test_release_version():
    mod = release_module()
    mod.check_version('v' + mod.VERSION)
    for tag in ('v0.0.0', mod.VERSION, 'main', 'v$(echo bad)'):
        with pytest.raises(ValueError):
            mod.check_version(tag)


def test_checksum(tmp_path):
    mod = release_module()
    file = tmp_path / 'test.zip'
    file.write_bytes(b'abc')
    assert mod.checksum(file) == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'


def test_package_refuses_wrong_platform(monkeypatch):
    mod = release_module()
    monkeypatch.setattr(sys, 'platform', 'linux')
    with pytest.raises(RuntimeError, match='needs darwin'):
        mod.package('macos-arm64')


def test_smoke_keeps_production_csp_and_avoids_eval():
    source = (ROOT / 'device_bridge/self_test.py').read_text()
    assert 'window.evaluate_js(' not in source
    assert 'window.run_js(' in source
    assert 'window.pywebview.api.state(0)' in source
    assert "data.get('execAvailable') is not True" in source
    assert 'unsafe-eval' not in (ROOT / 'ui/index.html').read_text()
