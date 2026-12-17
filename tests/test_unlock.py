"""Исключения из защищённых папок: открыть встроенную папку или программу внутри неё."""
import sys

import pytest

from device_bridge import executor as ex_mod
from device_bridge.controller import Controller
from device_bridge.executor import ExecConfig, Executor, PolicyError


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    chrome = home / 'Browser' / 'User Data'; (chrome / 'Default').mkdir(parents=True)
    (chrome / 'Default' / 'Cookies').write_text('c')
    (chrome / 'Local State').write_text('k')
    app = home / 'Apps' / 'Chrome' / 'Application'; app.mkdir(parents=True)
    (app / 'chrome.exe').write_text('exe')
    (home / '.ssh').mkdir(); (home / '.ssh' / 'id_rsa').write_text('secret')
    ws = home / 'Work'; ws.mkdir()
    monkeypatch.setattr('pathlib.Path.home', classmethod(lambda cls: home))
    real = ex_mod.default_blocked_paths
    monkeypatch.setattr(ex_mod, 'default_blocked_paths',
                        lambda d: real(d) + [str(chrome), str(home / 'Apps')])
    cfg = ExecConfig(tmp_path / 'cfg' / 'config.json')
    cfg.data['workspace_dir'] = str(ws); cfg.set_exec_enabled(True)
    return cfg, Executor(cfg), home, chrome, app


def test_unlock_builtin_folder(env):
    cfg, ex, home, chrome, _ = env
    with pytest.raises(PolicyError):
        ex.safe_path(str(chrome / 'Default' / 'Cookies'))
    cfg.unlock(str(chrome))
    assert ex.safe_path(str(chrome / 'Default' / 'Cookies')) == (chrome / 'Default' / 'Cookies').resolve()
    assert ExecConfig(cfg.path).data['unlocked_paths'] == [str(chrome.resolve())]  # persisted
    with pytest.raises(PolicyError):  # other protected folders stay closed
        ex.safe_path(str(home / '.ssh' / 'id_rsa'))
    assert cfg.lock(str(chrome)) is True
    with pytest.raises(PolicyError):
        ex.safe_path(str(chrome / 'Default' / 'Cookies'))


def test_unlock_program_inside_protected(env):
    cfg, ex, home, _, app = env
    exe = app / 'chrome.exe'
    cfg.unlock(str(exe))
    assert ex.safe_path(str(exe)) == exe.resolve()
    with pytest.raises(PolicyError):  # sibling files are still protected
        ex.safe_path(str(home / 'Apps' / 'Chrome' / 'other.dll'))


def test_commands_honour_exception(env):
    cfg, ex, _, chrome, _ = env
    cfg.set_commands_scope('all')
    cmd = 'type "' + str(chrome / 'Local State') + '"'
    with pytest.raises(PolicyError, match='protected'):
        ex.check(cmd, None)
    cfg.unlock(str(chrome))
    assert ex.check(cmd, None)


def test_custom_block_inside_unlocked_still_applies(env):
    cfg, ex, _, chrome, _ = env
    cfg.data['blocked_paths'] = [str(chrome / 'Default')]
    cfg.unlock(str(chrome))
    ex.safe_path(str(chrome / 'Local State'))
    with pytest.raises(PolicyError):
        ex.safe_path(str(chrome / 'Default' / 'Cookies'))


def test_cannot_unlock_own_config_or_unprotected(env, tmp_path):
    cfg, ex, home, _, _ = env
    for bad in (str(cfg.path.parent), str(cfg.path), str(cfg.path.parent.parent)):
        with pytest.raises(PolicyError, match='Нельзя'):
            cfg.unlock(bad)
    with pytest.raises(PolicyError, match='не защищён'):
        cfg.unlock(str(home / 'Work'))
    with pytest.raises(PolicyError):
        cfg.unlock('relative/path')
    with pytest.raises(PolicyError):
        cfg.unlock(str(home / 'Browser' / 'User Data' / 'nope'))
    # hand-edited config cannot open the client's own folder either
    cfg.data['unlocked_paths'] = [str(cfg.path.parent)]
    with pytest.raises(PolicyError):
        ex.safe_path(str(cfg.path))


def test_broken_unlocked_value_is_reset(tmp_path):
    p = tmp_path / 'c.json'
    p.write_text('{"unlocked_paths": "C:\\\\"}')
    assert ExecConfig(p).data['unlocked_paths'] == []


def test_controller_builtin_only_and_state(env, monkeypatch):
    cfg, _, home, chrome, _ = env
    c = Controller(exec_config=cfg)
    r = c.unlock_path(str(home / 'Apps' / 'Chrome' / 'Application' / 'chrome.exe'), builtin_only=True)
    assert r['ok'] is False  # page script may only open listed entries
    r = c.unlock_path(str(chrome.resolve()), builtin_only=True)
    assert r['ok'] is True
    st = c.state()['exec']
    assert str(chrome.resolve()) in st['unlocked'] and str(cfg.path.parent.resolve()) in st['hard']
    assert c.lock_path(str(chrome))['ok'] is True and c.state()['exec']['unlocked'] == []
