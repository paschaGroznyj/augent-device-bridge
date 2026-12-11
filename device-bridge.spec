# PyInstaller: onedir, без консоли. Сначала собрать UI: (cd ui && npm ci && npm run build)
# pyinstaller device-bridge.spec  ->  dist/DeviceBridge/DeviceBridge.exe
a = Analysis(['device_bridge/__main__.py'], pathex=['.'],
             datas=[('device_bridge/web', 'web')],
             hiddenimports=['certifi', 'webview.platforms.edgechromium', 'clr_loader', 'pythonnet', 'PIL.ImageGrab'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DeviceBridge', console=False,
          upx=False, version=None, icon=None)
coll = COLLECT(exe, a.binaries, a.datas, name='DeviceBridge', upx=False)
