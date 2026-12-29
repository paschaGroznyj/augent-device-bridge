# AuGent Device Bridge

Десктопный клиент для Windows и macOS. Одно окно, без браузера и Tkinter.

- **UI:** TypeScript + Vite, без фреймворка, тёмная/светлая тема.
- **Окно:** pywebview → WebView2 (Windows 10/11) или Cocoa/WKWebView (macOS).
  Локальный порт не открывается: UI вызывает Python через `window.pywebview.api`.
- **Ядро:** `device_bridge/core.py`, `executor.py`, `transfers.py`.
- **Контроллер:** состояние, журнал, сообщения; переводы фиксированных строк в `i18n.py`.

## Разработка
```bash
python -m venv .venv
# Windows: .venv\Scripts\python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip install -r requirements-dev.txt
(cd ui && npm ci && npm run build)        # -> device_bridge/web
python dev/serve.py --fake                 # UI в браузере на 127.0.0.1:18230
python -m pytest -q tests
python tests/ui_shots.py out/              # Playwright-прогон UI
python -m device_bridge                    # настоящее окно Windows/macOS
```

## Нативная сборка

PyInstaller не делает cross-compile: Windows собирается на Windows, macOS — на Mac.
Общий workflow `.github/workflows/build-release.yml` собирает три независимых архива:

| Платформа | Раннер GitHub | Архив |
|---|---|---|
| Windows x64 | windows-latest | DeviceBridge-win64.zip |
| macOS Apple Silicon | macos-26 (arm64) | DeviceBridge-macos-arm64.zip |
| macOS Intel | macos-26-intel (x64) | DeviceBridge-macos-x64.zip |

```bash
(cd ui && npm ci && npm run build)
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean device-bridge.spec
python tools/release.py smoke --report self-test.json
# Нативная платформа должна соответствовать выбранному архиву:
python tools/release.py package --asset macos-arm64
```

Windows: `dist/DeviceBridge/DeviceBridge.exe`; macOS: `dist/DeviceBridge.app`.
Mac-архив создаётся через ditto, с сохранением symlink-структуры `.app`.
Cocoa использует version-gated адаптер pywebview 5.4: API-closures и ответы Python
исполняются без new Function/eval; production CSP не ослабляется. При обновлении
pywebview адаптер нужно отдельно перепроверить.
В CI проверяются тесты, запуск frozen-приложения, настоящий Python ↔ JS мост,
архитектура Mach-O, Info.plist и целостность ad-hoc подписи. Self-test не подключается
к серверу, не выполняет команды и использует отдельный временный конфиг.

## macOS: установка и ограничения

1. Выбрать arm64 для M1/M2/M3/M4 и последующих Apple Silicon либо x64 для Intel.
2. Распаковать ZIP и перенести DeviceBridge.app в «Программы».
3. Сборка имеет только **ad-hoc подпись** PyInstaller, без Apple Developer ID и
   notarization. Gatekeeper может заблокировать первый запуск. После попытки открыть
   приложение разрешить его в «Системные настройки → Конфиденциальность и безопасность →
   Всё равно открыть». Это не означает, что сборка нотариально заверена Apple.
4. Для скриншотов выдать DeviceBridge разрешение «Запись экрана» (название зависит
   от версии macOS), затем перезапустить приложение. Внутренний переключатель не заменяет TCC.
5. Для защищённых пользовательских папок macOS может запросить доступ к файлам.
   Не выдавайте «Полный доступ к диску» без конкретной необходимости.

Команды через sh/bash/zsh, передача разрешённых файлов и скриншоты поддерживаются кодом.
Keychains, профили браузеров, сессии Telegram и само приложение защищены от файловых
операций; macOS-проверка защищённых путей учитывает регистр и Unicode. Проверка текста
команд — best-effort, это не OS sandbox и не защита от произвольного вредоносного shell-кода.
**Мышь/клавиатура сейчас только Windows:** macOS корректно сообщает отсутствие backend.
Нативный input backend, Apple Developer ID/notarization и ручная проверка TCC на Mac —
отдельные задачи; CI-проверка GUI не подтверждает выдачу пользовательских разрешений.

## Релиз

1. Поднять `__version__` в `device_bridge/version.py` и версию в ui/package*.json;
   закоммитить изменения в main.
2. `git tag v<версия> && git push origin v<версия>` — тег обязан совпадать с version.py.
3. `build-release` соберёт **все три платформы**, проверит SHA256 и опубликует GitHub Release
   с тремя ZIP и тремя `.zip.sha256`. Если одна сборка упала, release не создаётся.
   Повторный запуск того же тега обновляет файлы в существующем release, не создаёт дубликат.

Постоянные ссылки после публикации релиза с новым workflow:
- https://github.com/paschaGroznyj/augent-device-bridge/releases/latest/download/DeviceBridge-win64.zip
- https://github.com/paschaGroznyj/augent-device-bridge/releases/latest/download/DeviceBridge-macos-arm64.zip
- https://github.com/paschaGroznyj/augent-device-bridge/releases/latest/download/DeviceBridge-macos-x64.zip

Pull request и ручной запуск workflow на ветке создают только Actions artifacts;
публичный release публикуется лишь при запуске на теге v*.
Протокол и политика команд: `docs-protocol.md`.
