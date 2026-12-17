"""Local shell execution for Device Bridge (operation "exec").

The gateway relays shell text verbatim. This module is the only place that
decides whether and where a command runs on this computer.

Config file (JSON, created with defaults on first start):
* Windows: %APPDATA%\\AuGent\\DeviceBridge\\config.json
* macOS:   ~/Library/Application Support/AuGent/DeviceBridge/config.json
* Linux:   $XDG_CONFIG_HOME/augent-device-bridge/config.json (~/.config/...)
Override with the DEVICE_BRIDGE_CONFIG environment variable.

Keys (all written by the desktop UI, "Разрешения" section):
* exec_enabled     - master switch "Доступ к компьютеру", false by default.
                     Everything below works only while it is on.
* commands_enabled - shell commands.
* commands_scope   - "workspace" (default): cwd is inside workspace_dir and
                     paths written in the command text must stay inside it;
                     "all": cwd and paths anywhere except protected paths.
                     The UI shows a warning: with "all" a command can do
                     anything the user account can.
* files_enabled    - file_download / file_upload.
* files_scope      - "all": any file except protected paths;
                     "workspace": only inside workspace_dir.
* screen_enabled   - screenshots of the whole desktop.
* pointer_enabled  - mouse control (pointer.py), Windows only.
* workspace_dir    - working folder (created if missing). The UI refuses a
                     folder that is, or contains, a protected path.
* blocked_paths    - extra protected paths on top of the built-in list
                     (system folders, keys, browser profiles, this config).
* unlocked_paths   - exceptions the user opened in the UI: a whole built-in
                     protected folder (e.g. the Chrome profile) or a folder /
                     program inside one (e.g. ...\\Chrome\\Application\\chrome.exe).
                     An exception only lifts protection; workspace scopes still
                     apply. The client's own config folder and its exe folder
                     are never unlockable, so the agent cannot rewrite policy.
* shell            - "auto" | "powershell" | "cmd" | "bash" | "zsh" | "sh".
* max_timeout      - upper bound in seconds for one command (1..300).
Legacy "mode" ("workspace"/"full") is migrated once: full -> files_scope
"all" + screen_enabled, workspace -> files_scope "workspace".

Limit of the path policy: a shell command is arbitrary code. Checking cwd and
paths written in the command text stops ordinary mistakes and direct
references, not obfuscated ones (computed paths, scripts, encoded strings).
For a hard boundary run the client as a separate OS user without rights to
protected folders. Every command is appended to exec-audit.log next to the
config (command, cwd, exit code; never output).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

MAX_STREAM_BYTES = 60 * 1024   # gateway accepts 64 KiB per stream
MAX_COMMAND = 16000
HARD_MAX_TIMEOUT = 300
MAX_PARALLEL = 2
AUDIT_MAX_BYTES = 1024 * 1024
SHELLS = ('auto', 'powershell', 'cmd', 'bash', 'zsh', 'sh')
FILES_SCOPES = ('all', 'workspace')
COMMANDS_SCOPES = ('workspace', 'all')
BOOL_KEYS = ('exec_enabled', 'commands_enabled', 'files_enabled', 'screen_enabled', 'pointer_enabled')
IS_WINDOWS = sys.platform == 'win32'


class PolicyError(Exception):
    """Refusal with a fixed, user-facing message."""


def config_path() -> Path:
    override = os.environ.get('DEVICE_BRIDGE_CONFIG')
    if override:
        return Path(override)
    if IS_WINDOWS:
        base = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
        return Path(base) / 'AuGent' / 'DeviceBridge' / 'config.json'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'AuGent' / 'DeviceBridge' / 'config.json'
    base = os.environ.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')
    return Path(base) / 'augent-device-bridge' / 'config.json'


def default_workspace() -> Path:
    return Path.home() / 'AuGent-Workspace'


def default_blocked_paths(cfg_dir: Path) -> list[str]:
    """Built-in protected paths: always enforced, config can only add more."""
    home = Path.home()
    common = [str(cfg_dir), str(home / '.ssh'), str(home / '.gnupg'), str(home / '.aws'),
              str(home / '.kube'), str(home / '.docker'), str(home / '.azure'),
              str(home / '.config' / 'gh'), str(home / '.config' / 'gcloud'),
              str(home / '.git-credentials'), str(home / '.netrc')]
    if getattr(sys, 'frozen', False):
        common.append(str(Path(sys.executable).resolve().parent))  # the client itself
    if IS_WINDOWS:
        drive = os.environ.get('SystemDrive', 'C:')
        env = os.environ.get
        local, roaming = home / 'AppData' / 'Local', home / 'AppData' / 'Roaming'
        # Saved passwords, cookies and sessions of browsers and messengers.
        common += [str(local / 'Google' / 'Chrome' / 'User Data'),
                   str(local / 'Microsoft' / 'Edge' / 'User Data'),
                   str(local / 'Yandex' / 'YandexBrowser' / 'User Data'),
                   str(local / 'BraveSoftware' / 'Brave-Browser' / 'User Data'),
                   str(roaming / 'Opera Software'),
                   str(roaming / 'Mozilla' / 'Firefox' / 'Profiles'),
                   str(roaming / 'Telegram Desktop' / 'tdata'),
                   str(local / 'Microsoft' / 'Vault'),
                   str(home / 'NTUSER.DAT')]
        return [env('WINDIR', drive + '\\Windows'),
                env('ProgramFiles', drive + '\\Program Files'),
                env('ProgramFiles(x86)', drive + '\\Program Files (x86)'),
                env('ProgramData', drive + '\\ProgramData'),
                drive + '\\Recovery', drive + '\\System Volume Information',
                drive + '\\$Recycle.Bin',
                str(home / 'AppData' / 'Roaming' / 'Microsoft' / 'Credentials'),
                str(home / 'AppData' / 'Roaming' / 'Microsoft' / 'Protect'),
                str(home / 'AppData' / 'Local' / 'Microsoft' / 'Credentials')] + common
    if sys.platform == 'darwin':
        return ['/System', '/Library', '/bin', '/sbin', '/usr', '/etc', '/private/etc',
                '/private/var/db', '/Applications', str(home / 'Library' / 'Keychains')] + common
    return ['/bin', '/sbin', '/boot', '/dev', '/etc', '/lib', '/lib32', '/lib64', '/proc',
            '/root', '/sys', '/usr', '/var/lib', '/snap'] + common


def hard_blocked_paths(cfg_dir: Path) -> list[str]:
    """Protected paths no exception can open: this config and the client itself."""
    out = [str(cfg_dir)]
    if getattr(sys, 'frozen', False):
        out.append(str(Path(sys.executable).resolve().parent))
    return out


def _default_config(cfg_dir: Path) -> dict:
    return {
        'exec_enabled': False,
        'commands_enabled': True,
        'files_enabled': True,
        'files_scope': 'all',
        'commands_scope': 'workspace',
        'screen_enabled': False,
        'pointer_enabled': False,
        'workspace_dir': str(default_workspace()),
        'blocked_paths': [],
        'unlocked_paths': [],
        'shell': 'auto',
        'max_timeout': 120,
    }


class ExecConfig:
    """Loaded/validated config; save() persists the toggle atomically."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_path()
        self.data = self._load()

    def _load(self) -> dict:
        defaults = _default_config(self.path.parent)
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                raise ValueError
        except FileNotFoundError:
            raw = {}
            self.data = defaults
            self.save()
        except (OSError, ValueError):
            # A broken file never silently enables exec.
            raw = {'exec_enabled': False}
            self.load_error = True
        data = dict(defaults)
        if 'mode' in raw and 'files_scope' not in raw:
            full = raw['mode'] == 'full'
            data['files_scope'] = 'all' if full else 'workspace'
            data['screen_enabled'] = full
        for key in defaults:
            if key in raw:
                data[key] = raw[key]
        for key in BOOL_KEYS:
            if type(data[key]) is not bool:
                data[key] = False
        if data['files_scope'] not in FILES_SCOPES:
            data['files_scope'] = 'workspace'
        if data['commands_scope'] not in COMMANDS_SCOPES:
            data['commands_scope'] = 'workspace'
        if data['shell'] not in SHELLS:
            data['shell'] = 'auto'
        if (type(data['max_timeout']) is not int
                or not 1 <= data['max_timeout'] <= HARD_MAX_TIMEOUT):
            data['max_timeout'] = 120
        if not isinstance(data['workspace_dir'], str) or not data['workspace_dir'].strip():
            data['workspace_dir'] = str(default_workspace())
        blocked = data['blocked_paths']
        if not isinstance(blocked, list) or any(not isinstance(b, str) or not b.strip() for b in blocked):
            data['blocked_paths'] = []
        unlocked = data['unlocked_paths']
        if not isinstance(unlocked, list) or any(not isinstance(u, str) or not u.strip() for u in unlocked):
            data['unlocked_paths'] = []
        return data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, self.path)

    @property
    def exec_enabled(self) -> bool:
        return self.data['exec_enabled']

    def set_exec_enabled(self, value: bool) -> None:
        self.data['exec_enabled'] = bool(value)
        self.save()

    @property
    def pointer_enabled(self) -> bool:
        return self.data['pointer_enabled']

    def set_pointer_enabled(self, value: bool) -> None:
        self.data['pointer_enabled'] = bool(value)
        self.save()

    def set_flag(self, key: str, value: bool) -> None:
        if key not in BOOL_KEYS:
            raise ValueError('unknown permission')
        self.data[key] = bool(value)
        self.save()

    def set_files_scope(self, scope: str) -> None:
        if scope not in FILES_SCOPES:
            raise ValueError('unknown scope')
        self.data['files_scope'] = scope
        self.save()

    def set_commands_scope(self, scope: str) -> None:
        if scope not in COMMANDS_SCOPES:
            raise ValueError('unknown scope')
        self.data['commands_scope'] = scope
        self.save()

    @property
    def commands_scope(self) -> str:
        return self.data['commands_scope']

    def check_workspace(self, text) -> Path:
        """Validate a folder chosen in the UI; raises PolicyError with a user message."""
        if not isinstance(text, str) or not text.strip() or '\x00' in text:
            raise PolicyError('Папка не выбрана.')
        raw = Path(os.path.expanduser(text.strip()))
        if not raw.is_absolute():
            raise PolicyError('Нужен полный путь к папке.')
        path = _real(str(raw))
        if not path.is_dir():
            raise PolicyError('Такой папки нет.')
        if path.parent == path:
            raise PolicyError('Корень диска нельзя сделать рабочей папкой.')
        hit = self.protection(path)
        if hit is not None:
            raise PolicyError('Это защищённая папка: ' + str(hit))
        for b in self.blocked:
            if is_inside(b, path) and self.protection(b) is not None:
                raise PolicyError('В этой папке есть защищённые данные (' + str(b)
                                  + '). Выберите папку поглубже, например Документы\\AuGent.')
        return path

    def set_workspace(self, text) -> Path:
        path = self.check_workspace(text)
        self.data['workspace_dir'] = str(path)
        self.save()
        return path

    @property
    def commands_enabled(self) -> bool:
        return self.data['exec_enabled'] and self.data['commands_enabled']

    @property
    def files_enabled(self) -> bool:
        return self.data['exec_enabled'] and self.data['files_enabled']

    @property
    def screen_enabled(self) -> bool:
        return self.data['exec_enabled'] and self.data['screen_enabled']

    @property
    def workspace(self) -> Path:
        return _real(self.data['workspace_dir'])

    @property
    def blocked(self) -> list[Path]:
        out, seen = [], set()
        for p in default_blocked_paths(self.path.parent) + list(self.data['blocked_paths']):
            real = _real(p)
            if _norm(real) not in seen:
                seen.add(_norm(real))
                out.append(real)
        return out

    @property
    def hard_blocked(self) -> list[Path]:
        return [_real(p) for p in hard_blocked_paths(self.path.parent)]

    @property
    def builtin_blocked(self) -> list[Path]:
        return [_real(p) for p in default_blocked_paths(self.path.parent)]

    @property
    def exceptions(self) -> list[Path]:
        return [_real(p) for p in self.data['unlocked_paths']]

    def protection(self, path: Path) -> Path | None:
        """The protected path that covers `path`, or None if it is open.

        An exception opens a protected folder only if it lies inside it, so a
        narrower custom block inside an opened folder still applies.
        """
        for h in self.hard_blocked:
            if is_inside(path, h):
                return h
        exceptions = self.exceptions
        for b in self.blocked:
            if is_inside(path, b) and not any(is_inside(path, a) and is_inside(a, b) for a in exceptions):
                return b
        return None

    def check_exception(self, text) -> Path:
        """Validate a path the user wants to open; raises PolicyError with a user message."""
        if not isinstance(text, str) or not text.strip() or '\x00' in text:
            raise PolicyError('Путь не выбран.')
        raw = Path(os.path.expanduser(text.strip()))
        if not raw.is_absolute():
            raise PolicyError('Нужен полный путь.')
        path = _real(str(raw))
        if path.parent == path:
            raise PolicyError('Целый диск открыть нельзя.')
        builtin = any(_norm(path) == _norm(b) for b in self.builtin_blocked)
        if not builtin and not path.exists():
            raise PolicyError('Такого пути нет.')
        for h in self.hard_blocked:
            if is_inside(path, h) or is_inside(h, path):
                raise PolicyError('Нельзя открыть ' + str(path) + ': здесь настройки и сам Device Bridge.')
        if not any(is_inside(path, b) for b in self.blocked):
            raise PolicyError(str(path) + ' и так не защищён.')
        return path

    def unlock(self, text) -> Path:
        path = self.check_exception(text)
        if all(_norm(path) != _norm(a) for a in self.exceptions):
            self.data['unlocked_paths'] = list(self.data['unlocked_paths']) + [str(path)]
            self.save()
        return path

    def lock(self, text) -> bool:
        """Remove an exception (closing is always allowed). True if something changed."""
        if not isinstance(text, str) or not text.strip():
            return False
        target = _norm(_real(text))
        keep = [u for u in self.data['unlocked_paths'] if _norm(_real(u)) != target]
        if len(keep) == len(self.data['unlocked_paths']):
            return False
        self.data['unlocked_paths'] = keep
        self.save()
        return True


def _real(value: str) -> Path:
    expanded = os.path.expandvars(os.path.expanduser(str(value).strip()))
    return Path(os.path.realpath(expanded))


def _norm(path: Path) -> str:
    text = os.path.normcase(str(path))
    return text.rstrip('\\/') or text


def is_inside(child: Path, parent: Path) -> bool:
    c, p = _norm(child), _norm(parent)
    if c == p:
        return True
    sep = '\\' if IS_WINDOWS else '/'
    return c.startswith(p.rstrip(sep) + sep)


# A path token starts a word (start of text or after a shell delimiter), so
# `sub/a.txt` is not read as the absolute path `/a.txt`.
_PATH_TOKEN = re.compile(
    r'''(?<![^\s'"`;|&<>(){}=,])(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|/|\.\.?[\\/]|%[^%\s]+%|\$\{[^}]+\}|\$env:[A-Za-z_][A-Za-z0-9_]*|\$[A-Za-z_][A-Za-z0-9_]*)(?:[^\s'"`;|&<>(){}=,]*)''',
    re.IGNORECASE,
)
_ENV_TOKEN = re.compile(
    r'''\$\{env:([^}]+)\}|\$env:([A-Za-z_][A-Za-z0-9_]*)|%([^%]+)%''',
    re.IGNORECASE,
)


def _environment_value(name: str) -> str | None:
    for key, value in os.environ.items():
        if key.lower() == name.lower():
            return value
    return None


def _expand_command_path(token: str) -> str:
    if not IS_WINDOWS:
        return os.path.expandvars(os.path.expanduser(token))

    def replace(match):
        name = match.group(1) or match.group(2) or match.group(3)
        value = _environment_value(name)
        return value if value is not None else match.group(0)

    return os.path.expanduser(_ENV_TOKEN.sub(replace, token))


_URL = re.compile(r'''[A-Za-z][A-Za-z0-9+.-]*://[^\s'"`]*''')
# Bare "..", "~", "/" or "\" as a separate word: `cd ..`, `Set-Location \`.
_BARE = re.compile(r'''(?:^|(?<=[\s'"`;|&(=,]))(\.\.|~|/|\\)(?=$|[\s'"`;|&)])''')


_WORD_SPLIT = re.compile(r'''[\s'"`;|&<>(){}=,]+''')
DEVNULL = ('/dev/null', '/dev/stdout', '/dev/stderr')


def _command_path_tokens(command: str):
    command = _URL.sub(' ', command)
    for match in re.finditer(r'''(['"])(.*?)\1''', command, re.DOTALL):
        token = match.group(2).strip()
        if token:
            yield token
    yield from (match.group(0) for match in _PATH_TOKEN.finditer(command))
    yield from (match.group(1) for match in _BARE.finditer(command))
    # Relative words with separators: `foo/../../x`, `docs\\a.txt`.
    for word in _WORD_SPLIT.split(command):
        if ('/' in word or '\\' in word) and word not in DEVNULL:
            yield word


def _referenced_paths(command: str, cwd: Path):
    """Best-effort: realpaths of absolute/relative paths written in the command text."""
    seen = set()
    for token in _command_path_tokens(command):
        # Sentence punctuation after a path, but keep `..` and `a/..`.
        if token not in ('.', '..'):
            token = re.sub(r'(?<=[^./\\])[.,:]+$', '', token)
        if not token or token in seen or token in DEVNULL:
            continue
        seen.add(token)
        if IS_WINDOWS and re.match(r'(?i)^\$home\b', token):
            token = str(Path.home()) + token[5:]
        elif IS_WINDOWS and token.startswith('$') and not re.match(
                r'''(?i)^\$(?:\{env:[^}]+\}|env:[A-Za-z_][A-Za-z0-9_]*)''', token):
            continue
        # Windows switches (`dir /s`, `ipconfig /all`) are not paths.
        if IS_WINDOWS and re.match(r'^/[^/\\]', token):
            continue
        expanded = _expand_command_path(token)
        candidate = Path(expanded)
        if not candidate.is_absolute():
            candidate = cwd / candidate
        yield token, Path(os.path.realpath(str(candidate)))


def referenced_blocked_path(command: str, cwd: Path, blocked) -> Path | None:
    """blocked: a list of protected paths or ExecConfig.protection (honours exceptions)."""
    for _, real in _referenced_paths(command, cwd):
        if callable(blocked):
            hit = blocked(real)
            if hit is not None:
                return hit
            continue
        for b in blocked:
            if is_inside(real, b):
                return b
    return None


def referenced_outside(command: str, cwd: Path, root: Path) -> str | None:
    """First path in the command text that resolves outside root, else None."""
    for token, real in _referenced_paths(command, cwd):
        if not is_inside(real, root):
            return token
    return None


def resolve_shell(choice: str) -> tuple[str, list[str]]:
    """Return (shell name, argv prefix). The command text is appended."""
    if choice == 'auto':
        if IS_WINDOWS:
            choice = 'powershell'
        else:
            login = os.path.basename(os.environ.get('SHELL', ''))
            choice = login if login in ('bash', 'zsh', 'sh') else ('zsh' if sys.platform == 'darwin' else 'bash')
    if choice == 'powershell':
        exe = shutil.which('pwsh') or shutil.which('powershell') or 'powershell'
        return 'powershell', [exe, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                              '-EncodedCommand']
    if choice == 'cmd':
        return 'cmd', [os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/s', '/c']
    exe = shutil.which(choice) or shutil.which('sh') or '/bin/sh'
    return choice, [exe, '-c']


def _ps_encode(command: str) -> str:
    # UTF-8 console output, then the user command. EncodedCommand avoids quoting.
    prefix = ('$OutputEncoding=[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);'
              '$ProgressPreference="SilentlyContinue";')
    return base64.b64encode((prefix + command).encode('utf-16-le')).decode('ascii')


def _decode(data: bytes) -> str:
    for enc in ('utf-8', 'cp866' if IS_WINDOWS else 'latin-1'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', 'replace')


def _clip(text: str) -> tuple[str, bool]:
    raw = text.encode('utf-8')
    if len(raw) <= MAX_STREAM_BYTES:
        return text, False
    return raw[:MAX_STREAM_BYTES].decode('utf-8', 'ignore') + '\n[output truncated]', True


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if IS_WINDOWS:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


_ONLY_WS = 'Commands are limited to the working folder'
# Refusal text is read by the agent: say what exists and what the user can switch.
_HOW_TO_WIDEN = ('For files elsewhere use file operations (get/send file). To run commands outside it the user '
                 'must switch "Команды" to "Везде, кроме защищённых" in the AuGent Device Bridge window.')


class Executor:
    """Runs one shell command under the local policy. Thread-safe."""

    def __init__(self, config: ExecConfig):
        self.config = config
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL)
        self._audit_lock = threading.Lock()

    def shell_name(self) -> str:
        return resolve_shell(self.config.data['shell'])[0]

    def check(self, command, cwd_text) -> Path:
        cfg = self.config
        if not cfg.exec_enabled:
            raise PolicyError('Command execution is disabled on this device')
        if not cfg.commands_enabled:
            raise PolicyError('Shell commands are turned off on this device (file operations may still work)')
        if not isinstance(command, str) or not command.strip() or len(command) > MAX_COMMAND or '\x00' in command:
            raise PolicyError('Invalid command')
        everywhere = cfg.commands_scope == 'all'
        try:
            cwd = self.safe_path(cwd_text, directory=True, scope='all' if everywhere else 'workspace')
        except PolicyError as exc:
            if not everywhere and str(exc) == 'Path is outside the workspace folder':
                raise PolicyError(_ONLY_WS + ' (cwd outside it). ' + _HOW_TO_WIDEN) from None
            raise
        hit = referenced_blocked_path(command, cwd, cfg.protection)
        if hit is not None:
            raise PolicyError('Command references a protected folder ' + str(hit))
        if not everywhere:
            out = referenced_outside(command, cwd, cfg.workspace)
            if out is not None:
                raise PolicyError(_ONLY_WS + ' ' + str(cfg.workspace) + '; path outside it: ' + out[:200]
                                  + '. ' + _HOW_TO_WIDEN)
        if not cwd.is_dir():
            raise PolicyError('cwd does not exist: ' + str(cwd))
        return cwd

    def safe_path(self, path_text=None, cwd_text=None, *, directory=False, scope=None) -> Path:
        """Shared file/cwd policy: opt-in, realpaths, workspace and blocked paths.

        Relative file paths are rooted at the policy-checked cwd (workspace by
        default), never the process cwd. Does not create parent directories.
        File I/O must still use no-follow/open-fd checks to resist path races.
        """
        cfg = self.config
        if not cfg.exec_enabled:
            raise PolicyError('Command execution is disabled on this device')
        scope = scope or cfg.data['files_scope']
        workspace = cfg.workspace
        # Validate BEFORE mkdir; a configured symlink into a blocked folder is
        # not a reason to create anything there.
        def allowed(path):
            if scope == 'workspace' and not is_inside(path, workspace):
                raise PolicyError('Path is outside the workspace folder')
            if cfg.protection(path) is not None:
                raise PolicyError('Path is inside a protected folder')
            return path
        allowed(workspace)
        workspace.mkdir(parents=True, exist_ok=True)
        def resolve(text, base):
            if text is None:
                return allowed(base)
            if not isinstance(text, str) or not text.strip() or '\x00' in text:
                raise PolicyError('Invalid path')
            raw = Path(os.path.expandvars(os.path.expanduser(text.strip())))
            return allowed(Path(os.path.realpath(str(raw if raw.is_absolute() else base / raw))))
        cwd = resolve(cwd_text, workspace)
        if not cwd.is_dir():
            raise PolicyError('cwd does not exist')
        result = resolve(path_text, cwd)
        if directory and not result.is_dir():
            raise PolicyError('cwd does not exist')
        return result

    def run(self, command, cwd_text=None, timeout=30) -> dict:
        """Return a result dict: status, output, stderr, exit_code, truncated, duration_ms."""
        started = time.monotonic()
        try:
            cwd = self.check(command, cwd_text)
        except PolicyError as exc:
            self._audit(command, cwd_text, 'refused', str(exc))
            return {'status': 'error', 'output': '', 'stderr': str(exc), 'exit_code': 126,
                    'truncated': False, 'duration_ms': 0}
        limit = max(1, min(int(timeout), self.config.data['max_timeout'], HARD_MAX_TIMEOUT))
        if not self._slots.acquire(blocking=False):
            return {'status': 'error', 'output': '', 'stderr': 'Too many commands running on this device',
                    'exit_code': 125, 'truncated': False, 'duration_ms': 0}
        try:
            name, prefix = resolve_shell(self.config.data['shell'])
            argv = prefix + [_ps_encode(command) if name == 'powershell' else command]
            kwargs = {}
            if IS_WINDOWS:
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                kwargs['start_new_session'] = True
            env = dict(os.environ)
            env.pop('DEVICE_BRIDGE_TOKEN', None)
            env['PYTHONIOENCODING'] = 'utf-8'
            try:
                proc = subprocess.Popen(argv, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, **kwargs)
            except OSError as exc:
                msg = 'Shell start failed: ' + type(exc).__name__
                self._audit(command, str(cwd), 'error', msg)
                return {'status': 'error', 'output': '', 'stderr': msg, 'exit_code': 127,
                        'truncated': False, 'duration_ms': int((time.monotonic() - started) * 1000)}
            timed_out = False
            try:
                out, err = proc.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_tree(proc)
                try:
                    out, err = proc.communicate(timeout=5)
                except Exception:
                    out, err = b'', b''
            stdout, t1 = _clip(_decode(out or b''))
            stderr, t2 = _clip(_decode(err or b''))
            code = proc.returncode if proc.returncode is not None else -1
            if timed_out:
                stderr = (stderr + '\n' if stderr else '') + f'Timed out after {limit}s; process tree killed'
                code = 124
            status = 'ok' if code == 0 and not timed_out else 'error'
            self._audit(command, str(cwd), status, f'exit {code}')
            return {'status': status, 'output': stdout, 'stderr': stderr, 'exit_code': int(code),
                    'truncated': t1 or t2, 'duration_ms': int((time.monotonic() - started) * 1000)}
        finally:
            self._slots.release()

    def _audit(self, command, cwd, status, detail) -> None:
        line = json.dumps({'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'status': status,
                           'cwd': str(cwd) if cwd is not None else None,
                           'command': str(command)[:2000], 'detail': detail}, ensure_ascii=False)
        path = self.config.path.parent / 'exec-audit.log'
        with self._audit_lock:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() and path.stat().st_size > AUDIT_MAX_BYTES:
                    os.replace(path, path.with_suffix('.log.1'))
                with open(path, 'a', encoding='utf-8') as fh:
                    fh.write(line + '\n')
            except OSError:
                pass
