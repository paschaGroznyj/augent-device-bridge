# AuGent Device Bridge для Windows

Настольный клиент, который подключает компьютер к AuGent: проверка связи,
сообщения от агента, команды и файлы по явному разрешению.

- **UI:** TypeScript + Vite (`ui/`), стиль и токены chat-app, тёмная тема, акцент `#90CAD0`.
- **Окно:** pywebview → WebView2 (уже есть в Windows 10/11). Локальный порт не открывается:
  UI вызывает Python через `window.pywebview.api`.
- **Ядро:** `device_bridge/core.py`, `executor.py`, `transfers.py` перенесены из
  `Microservices/device_client` без изменений. Tkinter больше не нужен.
- **Контроллер:** `device_bridge/controller.py` — состояние, журнал, сообщения; переводы
  фиксированных строк ядра в `i18n.py`.

## Разработка
```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
(cd ui && npm ci && npm run build)        # -> device_bridge/web
python dev/serve.py --fake                 # UI в браузере на 127.0.0.1:18230, фейковый сервер
python -m pytest -q tests                  # контроллер и переводы
python tests/ui_shots.py out/              # Playwright-прогон UI
python -m device_bridge                    # настоящее окно (Windows)
```

## Сборка exe
Собирается только на Windows. Сборка идёт в GitHub Actions (`.github/workflows/build-windows.yml`): по тегу `v*` или вручную (Run workflow). Готовый архив — в артефактах запуска `DeviceBridge-win64`.
```powershell
cd ui; npm ci; npm run build; cd ..
pip install -r requirements-dev.txt
pyinstaller --noconfirm device-bridge.spec   # dist/DeviceBridge/DeviceBridge.exe
```

## Релиз

1. Поднять `__version__` в `device_bridge/version.py` и закоммитить в main.
2. `git tag v<версия> && git push origin v<версия>` (тег должен совпадать с version.py, иначе сборка упадёт).
3. Workflow `build-windows` соберёт exe и опубликует GitHub Release с `DeviceBridge-win64.zip`
   и `DeviceBridge-win64.zip.sha256`. Имя файла постоянное, поэтому последняя версия всегда здесь:
   https://github.com/paschaGroznyj/augent-device-bridge/releases/latest/download/DeviceBridge-win64.zip

Ручной запуск workflow (без тега) только собирает artifact, релиз не создаёт.

Протокол и политика команд: `docs-protocol.md`.
