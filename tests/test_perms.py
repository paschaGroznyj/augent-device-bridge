"""Раздел «Разрешения»: рабочая папка, команды только в ней, файлы кроме защищённых."""
import json
import sys

import pytest

from device_bridge.core import BridgeClient
from device_bridge.executor import ExecConfig, Executor, PolicyError


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr('device_bridge.transfers.screenshot_available', lambda: True)
    home = tmp_path / 'home'; (home / '.ssh').mkdir(parents=True)
    (home / '.ssh' / 'id_rsa').write_text('secret')
    (home / 'Docs').mkdir(); (home / 'Docs' / 'a.txt').write_text('a')
    ws = home / 'Work'; ws.mkdir()
    monkeypatch.setattr('pathlib.Path.home', classmethod(lambda cls: home))
    cfg = ExecConfig(tmp_path / 'cfg' / 'config.json')
    cfg.data['workspace_dir'] = str(ws); cfg.set_exec_enabled(True)
    return cfg, Executor(cfg), home, ws


def test_defaults_and_old_mode_migration(tmp_path):
    cfg = ExecConfig(tmp_path / 'c.json')
    assert cfg.data['exec_enabled'] is False and cfg.data['files_scope'] == 'all'
    assert cfg.data['screen_enabled'] is False and cfg.data['pointer_enabled'] is False
    old = tmp_path / 'old.json'
    old.write_text(json.dumps({'mode': 'workspace', 'exec_enabled': True}))
    c = ExecConfig(old)
    assert c.data['files_scope'] == 'workspace' and c.data['screen_enabled'] is False
    old.write_text(json.dumps({'mode': 'full'}))
    c = ExecConfig(old)
    assert c.data['files_scope'] == 'all' and c.data['screen_enabled'] is True


def test_commands_only_in_workspace(env):
    cfg, ex, home, ws = env
    assert ex.check('dir', None) == ws.resolve()
    for cmd in ('cat ' + str(home / 'Docs' / 'a.txt'), 'cd ..', 'type ../Docs/a.txt'):
        with pytest.raises(PolicyError):
            ex.check(cmd, None)
    with pytest.raises(PolicyError):
        ex.check('dir', str(home / 'Docs'))
    (ws / 'sub').mkdir()
    assert ex.check('cat sub/x.txt', None) == ws.resolve()
    assert ex.check('curl https://example.org/a/b', None) == ws.resolve()


def test_commands_toggle(env):
    cfg, ex, _, _ = env
    cfg.set_flag('commands_enabled', False)
    with pytest.raises(PolicyError, match='turned off'):
        ex.check('dir', None)


def test_files_all_except_protected(env):
    cfg, ex, home, _ = env
    assert ex.safe_path(str(home / 'Docs' / 'a.txt')) == (home / 'Docs' / 'a.txt').resolve()
    with pytest.raises(PolicyError):
        ex.safe_path(str(home / '.ssh' / 'id_rsa'))
    cfg.set_files_scope('workspace')
    with pytest.raises(PolicyError):
        ex.safe_path(str(home / 'Docs' / 'a.txt'))
    with pytest.raises(ValueError):
        cfg.set_files_scope('everything')


def test_builtin_protected_cannot_be_removed(env):
    cfg, _, home, _ = env
    cfg.data['blocked_paths'] = []
    assert (home / '.ssh').resolve() in cfg.blocked
    assert cfg.path.parent.resolve() in cfg.blocked  # своя папка с config.json


def test_choose_workspace(env, tmp_path):
    cfg, _, home, _ = env
    new = home / 'Docs' / 'AuGent'; new.mkdir()
    assert cfg.set_workspace(str(new)) == new.resolve()
    for bad in (str(home / '.ssh'), str(home), str(tmp_path / 'nope'), '/' if sys.platform != 'win32' else 'C:\\'):
        with pytest.raises(PolicyError):
            cfg.set_workspace(bad)
    assert cfg.workspace == new.resolve()


def test_capabilities_follow_toggles(env):
    cfg, ex, _, _ = env
    c = BridgeClient('https://example.org', 'x' * 32, executor=ex)
    assert set(c.capabilities()) >= {'exec', 'files'} and 'screenshot' not in c.capabilities()
    cfg.set_flag('screen_enabled', True)
    assert 'screenshot' in c.capabilities()
    cfg.set_flag('files_enabled', False); cfg.set_flag('screen_enabled', False)
    assert 'files' not in c.capabilities()
    cfg.set_exec_enabled(False)
    assert c.capabilities() == ['ping', 'notify']


def test_commands_scope_all_except_protected(env):
    cfg, ex, home, ws = env
    assert cfg.commands_scope == 'workspace'
    with pytest.raises(PolicyError, match='Везде, кроме защищённых'):
        ex.check('type ' + str(home / 'Docs' / 'a.txt'), None)
    cfg.set_commands_scope('all')
    assert cfg.commands_scope == 'all'
    # пути вне рабочей папки и cwd вне её теперь разрешены
    assert ex.check('type ' + str(home / 'Docs' / 'a.txt'), None) == ws.resolve()
    assert ex.check('dir', str(home / 'Docs')) == (home / 'Docs').resolve()
    # защищённые папки остаются под запретом и в команде, и как cwd
    with pytest.raises(PolicyError, match='protected'):
        ex.check('type ' + str(home / '.ssh' / 'id_rsa'), None)
    with pytest.raises(PolicyError):
        ex.check('dir', str(home / '.ssh'))
    with pytest.raises(ValueError):
        cfg.set_commands_scope('full')


def test_commands_scope_persists_and_bad_value_falls_back(tmp_path):
    p = tmp_path / 'c.json'
    c = ExecConfig(p); c.set_commands_scope('all')
    assert ExecConfig(p).commands_scope == 'all'
    p.write_text(json.dumps({'commands_scope': 'full'}))
    assert ExecConfig(p).commands_scope == 'workspace'
