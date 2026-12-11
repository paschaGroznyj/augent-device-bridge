"""Русские тексты для фиксированных сообщений core.py (там они английские:
модуль общий с Linux/macOS и тестами). Неизвестное — как есть."""
from __future__ import annotations

import re

STATUS = {
    'connecting': 'Подключение к серверу…',
    'online': 'Подключено',
    'reconnecting': 'Связь потеряна, переподключаюсь…',
    'stopped': 'Соединение остановлено',
    'unauthorized': 'Сервер не принял токен',
}

EXACT = {
    'Ping answered': 'Проверка связи: ответил серверу',
    'Notification queued': 'Пришло сообщение от агента',
    'Gateway no longer waits for this result': 'Сервер больше не ждёт этот результат',
    'File operation finished': 'Операция с файлом завершена',
    'Running command': 'Выполняю команду агента',
    'Pointer script finished': 'Агент закончил управлять курсором',
    'Gateway temporarily unavailable': 'Сервер временно недоступен, повторю попытку',
    'Protocol mismatch: connection stopped': 'Несовместимая версия протокола: соединение остановлено. Обновите приложение.',
    'Check server URL and nginx WebSocket route (unexpected HTTP response)':
        'Неожиданный ответ сервера. Проверьте адрес сервера.',
    'Connection refused: token expired/revoked, another client active, or ingress denied access. Reconnect manually after checking.':
        'Подключение отклонено: токен истёк или отозван, либо с ним уже подключено другое устройство.',
    'TLS certificate verification failed. Check Windows clock, certificate chain and HTTPS inspection; do not disable TLS verification.':
        'Не удалось проверить сертификат сервера. Проверьте часы Windows и HTTPS-фильтры антивируса или прокси.',
    'TLS certificate is not valid for the current date. Check Windows date, time and time zone.':
        'Сертификат сервера не подходит по дате. Проверьте дату, время и часовой пояс Windows.',
    'TLS certificate issuer is not trusted. An antivirus or proxy may be replacing the certificate (HTTPS inspection).':
        'Издатель сертификата не доверенный. Возможно, антивирус или прокси подменяет сертификат (HTTPS-проверка).',
    'TLS certificate does not match the server name. Check server URL, proxy or DNS.':
        'Сертификат не совпадает с адресом сервера. Проверьте адрес, прокси и DNS.',
    'TLS handshake interrupted or failed. Check server TLS and network/HTTPS inspection.':
        'Защищённое соединение прервано. Проверьте сеть и HTTPS-фильтры.',
    'Proxy connection failed. Check HTTP_PROXY/HTTPS_PROXY/ALL_PROXY settings and proxy availability.':
        'Не удалось подключиться через прокси. Проверьте HTTP_PROXY / HTTPS_PROXY.',
    'DNS lookup failed. Check server hostname and DNS/network settings.':
        'Сервер не найден по имени. Проверьте адрес и подключение к сети.',
    'TCP connection refused. Check server port, firewall and proxy.':
        'Сервер отказал в соединении. Проверьте адрес, брандмауэр и прокси.',
    'Connection or heartbeat timed out. Check network, proxy and gateway availability.':
        'Сервер не ответил вовремя. Проверьте сеть и прокси.',
    'Remote peer closed the connection. Check nginx access/error logs, correct domain/location and network proxy.':
        'Сервер закрыл соединение.',
    'Network socket error. Check network, firewall and proxy settings.':
        'Сетевая ошибка. Проверьте сеть, брандмауэр и прокси.',
    'Connection failed (unclassified). Check client installation and gateway logs.':
        'Не удалось подключиться.',
}

POINTER_STOP = {
    'The user moved the mouse: pointer script stopped': 'вы двинули мышь, агент остановлен',
    'Pointer control was switched off on the device': 'управление курсором выключено',
    'Pointer control is off on the device': 'управление курсором выключено, команда отклонена',
    'Another pointer script is running': 'уже выполняется другая команда курсора',
    'The user is holding a modifier key: keyboard step stopped': 'вы держите Ctrl, Alt, Shift или Win, агент остановлен',
    'Keyboard input is not supported on this system': 'ввод с клавиатуры не поддерживается на этой системе',
}

PATTERNS = [
    (re.compile(r'^Agent controls the pointer: (.*)$'), lambda m: 'Агент управляет курсором: ' + m.group(1)),
    (re.compile(r'^Pointer script stopped: (.*)$'),
     lambda m: 'Курсор: ' + POINTER_STOP.get(m.group(1), 'команда отклонена (' + m.group(1) + ')')),
    (re.compile(r'^Pointer script crashed: (\w+)$'), lambda m: 'Сбой управления курсором: ' + m.group(1)),
    (re.compile(r'^Command finished, exit (-?\d+|None)$'), lambda m: 'Команда завершена, код ' + m.group(1)),
    (re.compile(r'^File operation crashed: (\w+)$'), lambda m: 'Сбой операции с файлом: ' + m.group(1)),
    (re.compile(r'^WebSocket handshake HTTP (\d+|unknown)$'), lambda m: 'Ответ сервера при подключении: HTTP ' + m.group(1)),
    (re.compile(r'^WebSocket upgrade refused \(HTTP (\d+)\)'), lambda m: 'Сервер отклонил WebSocket (HTTP ' + m.group(1) + '). Проверьте адрес сервера.'),
]


def tr(text: str) -> str:
    text = str(text)
    if text in EXACT:
        return EXACT[text]
    for rx, fn in PATTERNS:
        m = rx.match(text)
        if m:
            return fn(m)
    return text
