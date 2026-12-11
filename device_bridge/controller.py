"""UI-agnostic controller: what desktop.py (Tkinter) did, without any widgets.

The web UI talks to it through a small, JSON-only API (see app.Api). All state
changes go through a lock; the connection itself lives in a worker thread.
"""
from __future__ import annotations

from collections import deque
import itertools
import threading
import time

from .core import BridgeClient, normalize_url, valid_notification_text
from .executor import ExecConfig, Executor
from . import i18n
from .pointer import pointer_available

DEFAULT_URL = 'https://augent.uva-advanced.ru'
MAX_LOG = 300
MAX_MESSAGES = 20
MAX_TOKEN = 8192
CLOSE_TIMEOUT = 4.0
STATUSES = ('connecting', 'online', 'reconnecting', 'stopped', 'unauthorized',
            'disconnecting', 'closing')


class Controller:
    def __init__(self, client_factory=BridgeClient, exec_config=None):
        self._lock = threading.RLock()
        self._factory = client_factory
        self._seq = itertools.count(1)
        self._log = deque(maxlen=MAX_LOG)
        self._messages = deque(maxlen=MAX_MESSAGES)
        self._client = None
        self._worker = None
        self._generation = 0
        self._status = 'stopped'
        self._unauthorized = False
        self._disconnecting = False
        self._closing = False
        self._url = DEFAULT_URL
        self._pointer_active = False
        try:
            self._config = exec_config or ExecConfig()
            self._executor = Executor(self._config)
        except Exception:
            self._config = self._executor = None
        self._add_log('log', 'Готово. Вставьте токен устройства и нажмите «Подключить».')

    # ── state ─────────────────────────────────────────────
    def _add_log(self, kind, text):
        self._log.append({'id': next(self._seq), 'ts': time.time(), 'kind': kind, 'text': str(text)[:2000]})

    def _busy(self):
        return self._worker is not None and self._worker.is_alive()

    def state(self, since: int = 0) -> dict:
        with self._lock:
            self._reap()
            cfg = self._config
            return {
                'status': self._status,
                'active': self._client is not None,
                'url': self._url,
                'exec': {
                    'available': cfg is not None,
                    'enabled': bool(cfg and cfg.exec_enabled),
                    'mode': cfg.data.get('mode') if cfg else None,
                    'workspace': str(cfg.workspace) if cfg else None,
                    'shell': self._executor.shell_name() if self._executor else None,
                },
                'pointer': {
                    # supported: this OS can inject input; enabled: the stored toggle.
                    'supported': pointer_available(),
                    'enabled': bool(cfg and cfg.pointer_enabled),
                    'active': self._pointer_active,
                },
                'log': [e for e in self._log if e['id'] > since],
                'messages': [m for m in self._messages if m['id'] > since],
                'cursor': max([0] + [e['id'] for e in self._log] + [m['id'] for m in self._messages]),
            }

    def _reap(self):
        """Worker finished on its own (stop/unauthorized/crash) → back to idle."""
        if self._client is not None and not self._busy():
            self._client = self._worker = None
            self._disconnecting = False
            self._pointer_active = False
            if not self._closing:
                self._status = 'unauthorized' if self._unauthorized else 'stopped'
                self._add_log('log', 'Соединение завершено. Чтобы переподключиться, вставьте токен ещё раз.')

    # ── events from BridgeClient (worker thread) ──────────
    def _sink(self, generation):
        def emit(kind, message):
            with self._lock:
                if generation != self._generation:
                    return
                if kind == 'pointer':
                    self._pointer_active = bool(message)
                    return
                if kind == 'notification':
                    if valid_notification_text(message):
                        self._messages.append({'id': next(self._seq), 'ts': time.time(), 'text': message})
                    return
                if kind == 'status':
                    if message == 'unauthorized':
                        self._unauthorized = True
                    if not self._closing and not self._disconnecting:
                        self._status = 'unauthorized' if self._unauthorized else (
                            message if message in STATUSES else 'connecting')
                if kind == 'status':
                    self._add_log('error' if message == 'unauthorized' else
                                  'ok' if message == 'online' else 'status',
                                  i18n.STATUS.get(message, message))
                else:
                    self._add_log(kind if kind == 'error' else 'log', i18n.tr(message))
        return emit

    # ── commands from UI ──────────────────────────────────
    def connect(self, url: str, token: str) -> dict:
        with self._lock:
            self._reap()
            if self._client is not None or self._closing:
                return {'ok': False, 'error': 'busy'}
            token = (token or '').strip()
            if not token or len(token) > MAX_TOKEN or '\n' in token or '\r' in token:
                self._add_log('error', 'Вставьте один токен устройства, без лишнего текста.')
                return {'ok': False, 'error': 'token'}
            try:
                url = (url or DEFAULT_URL).strip()
                normalize_url(url)
                self._url = url
            except Exception:
                self._add_log('error', 'Неверный адрес сервера.')
                return {'ok': False, 'error': 'url'}
            self._generation += 1
            self._unauthorized = False
            try:
                client = self._factory(self._url, token, on_event=self._sink(self._generation),
                                       executor=self._executor)
            except Exception:
                self._add_log('error', 'Неверный адрес сервера или токен устройства.')
                return {'ok': False, 'error': 'client'}
            worker = threading.Thread(target=self._run, args=(client, self._generation),
                                      name='bridge-worker', daemon=True)
            self._client, self._worker = client, worker
            self._status = 'connecting'
            worker.start()
            return {'ok': True}

    def _run(self, client, generation):
        try:
            client.run()
        except Exception:
            self._sink(generation)('error', 'Ошибка соединения. Проверьте сервер и попробуйте снова.')

    def disconnect(self) -> dict:
        with self._lock:
            if self._client is None or self._disconnecting:
                return {'ok': False}
            self._disconnecting = True
            self._status = 'disconnecting'
            client = self._client
        threading.Thread(target=self._stop_client, args=(client,), daemon=True).start()
        return {'ok': True}

    def _stop_client(self, client):
        try:
            client.stop()
        except Exception:
            with self._lock:
                self._add_log('error', 'Не удалось аккуратно остановить соединение.')

    def set_exec(self, value: bool) -> dict:
        value = bool(value)
        with self._lock:
            if self._config is None:
                return {'ok': False, 'enabled': False}
            try:
                if self._client is not None:
                    self._client.set_exec_enabled(value)
                else:
                    self._config.set_exec_enabled(value)
            except Exception:
                self._add_log('error', 'Не удалось сохранить файл настроек.')
                return {'ok': False, 'enabled': self._config.exec_enabled}
            self._add_log('status', 'Команды агента ' + ('разрешены' if value else 'запрещены'))
            return {'ok': True, 'enabled': value}

    def set_pointer(self, value: bool) -> dict:
        value = bool(value)
        with self._lock:
            if self._config is None:
                return {'ok': False, 'enabled': False}
            try:
                setter = getattr(self._client, 'set_pointer_enabled', None) if self._client else None
                (setter or self._config.set_pointer_enabled)(value)
            except Exception:
                self._add_log('error', 'Не удалось сохранить файл настроек.')
                return {'ok': False, 'enabled': self._config.pointer_enabled}
            self._add_log('status', 'Управление курсором ' + ('разрешено' if value else 'запрещено'))
            return {'ok': True, 'enabled': value}

    def clear_log(self) -> dict:
        with self._lock:
            self._log.clear()
            return {'ok': True}

    def close(self) -> None:
        """Window closing: stop the worker, wait up to CLOSE_TIMEOUT."""
        with self._lock:
            self._closing = True
            self._status = 'closing'
            client, worker = self._client, self._worker
        if client is not None:
            self._stop_client(client)
        if worker is not None:
            worker.join(CLOSE_TIMEOUT)
