# Build the UI first: (cd ui && npm ci && npm run build).
# Native build only: Windows -> onedir exe; macOS -> signed ad-hoc .app.
import runpy
import sys
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH)
version = runpy.run_path(str(root / 'device_bridge' / 'version.py'))['__version__']
hidden = ['certifi', 'PIL.ImageGrab']
excluded = []
if sys.platform == 'win32':
    hidden += ['webview.platforms.edgechromium', 'clr_loader', 'pythonnet']
elif sys.platform == 'darwin':
    hidden += ['webview.platforms.cocoa', 'objc', 'AppKit', 'Foundation', 'WebKit',
               'Quartz', 'Security', 'PyObjCTools.AppHelper']
    excluded += ['webview.platforms.edgechromium', 'webview.platforms.winforms',
                 'webview.platforms.cef', 'webview.platforms.qt', 'webview.platforms.gtk',
                 'clr', 'clr_loader', 'pythonnet']

a = Analysis([str(root / 'device_bridge' / '__main__.py')], pathex=[str(root)],
             datas=[(str(root / 'device_bridge' / 'web'), 'web')] + copy_metadata('pywebview'),
             hiddenimports=hidden, excludes=excluded)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DeviceBridge', console=False,
          upx=False, version=None, icon=None)
coll = COLLECT(exe, a.binaries, a.datas, name='DeviceBridge', upx=False)
if sys.platform == 'darwin':
    app = BUNDLE(coll, name='DeviceBridge.app', bundle_identifier='ru.augent.devicebridge',
                 version=version, info_plist={
                     'CFBundleShortVersionString': version,
                     'CFBundleVersion': version,
                     'LSMinimumSystemVersion': '11.0',
                     'NSHighResolutionCapable': True,
                     'NSRequiresAquaSystemAppearance': False,
                     'NSDesktopFolderUsageDescription': 'Доступ к файлам только по вашему разрешению.',
                     'NSDocumentsFolderUsageDescription': 'Доступ к файлам только по вашему разрешению.',
                     'NSDownloadsFolderUsageDescription': 'Доступ к файлам только по вашему разрешению.',
                     'NSNetworkVolumesUsageDescription': 'Доступ к файлам только по вашему разрешению.',
                     'NSRemovableVolumesUsageDescription': 'Доступ к файлам только по вашему разрешению.',
                 })
