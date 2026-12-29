import sys
from pathlib import Path

import pytest

from device_bridge import executor as policy

pytestmark = pytest.mark.skipif(sys.platform == 'win32', reason='macOS path regression tests need POSIX paths')


@pytest.fixture
def mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(policy, 'IS_WINDOWS', False)
    home = tmp_path / 'Home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    workspace = home / 'Work'
    workspace.mkdir()
    cfg = policy.ExecConfig(home / 'Config' / 'config.json')
    cfg.data['workspace_dir'] = str(workspace)
    cfg.set_exec_enabled(True)
    cfg.set_commands_scope('all')
    return home, workspace, cfg, policy.Executor(cfg)


@pytest.mark.parametrize('relative', [
    '.SSH/id_ed25519', 'Library/Keychains/login.keychain-db',
    'library/application support/google/chrome/Default/Cookies',
    'Library/Safari/History.db', 'Library/Application Support/Firefox/profiles.ini',
    'Library/Containers/ru.keepcoder.Telegram/session',
])
def test_macos_private_data_blocked_in_files_and_commands(mac, relative):
    home, _, _, ex = mac
    path = home / relative
    with pytest.raises(policy.PolicyError, match='protected'):
        ex.safe_path(str(path))
    with pytest.raises(policy.PolicyError, match='protected'):
        ex.check(f'cat "{path}"', None)


def test_macos_protected_match_normalises_unicode_without_loose_prefixes(mac):
    _, workspace, _, _ = mac
    assert policy._inside_protected(workspace / 'CAFE\u0301' / 'key', workspace / 'Café')
    assert not policy._inside_protected(workspace / '.ssh-not-private', workspace / '.ssh')


def test_macos_workspace_boundary_not_casefolded(mac):
    home, _, cfg, ex = mac
    cfg.set_files_scope('workspace')
    # On a case-sensitive volume this could be a different directory.
    with pytest.raises(policy.PolicyError, match='outside'):
        ex.safe_path(str(home / 'work' / 'file.txt'))


def test_frozen_macos_protects_entire_bundle(mac, monkeypatch):
    home, _, cfg, ex = mac
    bundle = home / 'Downloads' / 'DeviceBridge.app'
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(bundle / 'Contents/MacOS/DeviceBridge'))
    with pytest.raises(policy.PolicyError, match='protected'):
        ex.safe_path(str(bundle / 'Contents/Resources/web/index.html'))


def test_macos_normal_workspace_file_remains_allowed(mac):
    _, workspace, _, ex = mac
    assert ex.safe_path('notes.txt') == workspace / 'notes.txt'
