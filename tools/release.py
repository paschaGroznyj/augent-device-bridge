"""Native bundle checks and reproducible release asset names; no cross-compilation."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import plistlib
import runpy
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = runpy.run_path(str(ROOT / 'device_bridge' / 'version.py'))['__version__']
ASSETS = {'win64': ('win32', 'x86_64'), 'macos-arm64': ('darwin', 'arm64'),
          'macos-x64': ('darwin', 'x86_64')}


def check_version(tag: str) -> None:
    if tag != 'v' + VERSION:
        raise ValueError(f'tag {tag!r} != version.py v{VERSION}')


def executable() -> Path:
    if sys.platform == 'darwin':
        return ROOT / 'dist/DeviceBridge.app/Contents/MacOS/DeviceBridge'
    if sys.platform == 'win32':
        return ROOT / 'dist/DeviceBridge/DeviceBridge.exe'
    raise RuntimeError('Release builds require a native Windows or macOS runner')


def smoke(report: Path) -> None:
    report = report.resolve()
    report.unlink(missing_ok=True)
    env = dict(os.environ, DEVICE_BRIDGE_SELF_TEST_REPORT=str(report))
    subprocess.run([str(executable()), '--self-test'], cwd=ROOT, env=env,
                   timeout=90, check=True)
    result = json.loads(report.read_text(encoding='utf-8'))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get('ok') is not True or result.get('version') != VERSION:
        raise RuntimeError('Frozen application self-test failed')


def checksum(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def package(asset: str) -> Path:
    expected_os, expected_arch = ASSETS[asset]
    machine = platform.machine().lower()
    machine = {'amd64': 'x86_64', 'aarch64': 'arm64'}.get(machine, machine)
    if (sys.platform, machine) != (expected_os, expected_arch):
        raise RuntimeError(f'{asset} needs {expected_os}/{expected_arch}, got {sys.platform}/{machine}')
    binary = executable()
    if not binary.is_file():
        raise FileNotFoundError(binary)
    target = ROOT / f'DeviceBridge-{asset}.zip'
    target.unlink(missing_ok=True)
    if sys.platform == 'darwin':
        app = ROOT / 'dist/DeviceBridge.app'
        with (app / 'Contents/Info.plist').open('rb') as stream:
            info = plistlib.load(stream)
        if (info.get('CFBundleIdentifier') != 'ru.augent.devicebridge'
                or info.get('CFBundleShortVersionString') != VERSION):
            raise RuntimeError('Bundle identifier/version mismatch')
        arches = subprocess.check_output(['lipo', '-archs', str(binary)], text=True).strip().split()
        if arches != [expected_arch]:
            raise RuntimeError(f'Wrong native architecture: {arches}')
        subprocess.run(['plutil', '-lint', str(app / 'Contents/Info.plist')], check=True)
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)
        # ditto preserves symlinks, resource forks and the .app parent directory.
        subprocess.run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent',
                        str(app), str(target)], check=True)
    else:
        folder = ROOT / 'dist/DeviceBridge'
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(folder.rglob('*')):
                if file.is_file():
                    archive.write(file, file.relative_to(folder))
    digest = checksum(target)
    target.with_suffix('.zip.sha256').write_text(f'{digest}  {target.name}\n', encoding='ascii')
    print(f'{target.name}: {target.stat().st_size} bytes, SHA256 {digest}')
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check-version').add_argument('--tag', required=True)
    commands.add_parser('smoke').add_argument('--report', type=Path, default=ROOT / 'self-test.json')
    commands.add_parser('package').add_argument('--asset', choices=list(ASSETS), required=True)
    args = parser.parse_args()
    if args.command == 'check-version':
        check_version(args.tag)
        print(f'version {VERSION}')
    elif args.command == 'smoke':
        smoke(args.report)
    else:
        package(args.asset)


if __name__ == '__main__':
    main()
