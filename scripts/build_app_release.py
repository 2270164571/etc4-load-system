"""Build incremental hot-update bundle (app-bundle-vX.Y.Z.zip) and app_manifest.json for GitHub Releases."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from exam_workbench.version import APP_VERSION, RUNTIME_VERSION


def _should_skip(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in ('__pycache__', '.pytest_cache', '.mypy_cache', '.DS_Store'):
            return True
    if rel_path.suffix in ('.pyc', '.pyo'):
        return True
    return False


def build_release(
    *,
    version: str,
    tag: str,
    min_runtime_version: int,
    out_dir: Path,
    changelog: list[str],
    windows_installer: str = '',
    macos_installer: str = '',
) -> tuple[Path, Path]:
    backend_dir = ROOT / 'exam_workbench'
    frontend_dist = ROOT / 'web' / 'dist'
    if not (backend_dir / '__init__.py').is_file():
        raise RuntimeError(f'缺少后端源码目录：{backend_dir}')
    if not (frontend_dist / 'index.html').is_file():
        raise RuntimeError(f'缺少前端构建产物：{frontend_dist}，请先在 web 目录运行 npm run build')

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_name = f'app-bundle-v{version}.zip'
    bundle_path = out_dir / bundle_name

    with zipfile.ZipFile(bundle_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for base, prefix in ((backend_dir, Path('exam_workbench')), (frontend_dist, Path('web/dist'))):
            for file_path in sorted(base.rglob('*')):
                if not file_path.is_file():
                    continue
                rel = file_path.relative_to(base)
                if _should_skip(rel):
                    continue
                arcname = (prefix / rel).as_posix()
                zf.write(file_path, arcname)

    hasher = hashlib.sha256()
    with bundle_path.open('rb') as fp:
        for chunk in iter(lambda: fp.read(64 * 1024), b''):
            hasher.update(chunk)
    digest = hasher.hexdigest().lower()

    installers: dict[str, str] = {}
    if windows_installer.strip():
        installers['windows'] = windows_installer.strip()
    if macos_installer.strip():
        installers['macos'] = macos_installer.strip()

    manifest = {
        'app_version': version,
        'tag': tag,
        'min_runtime_version': min_runtime_version,
        'published_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'changelog': changelog,
        'bundle': {
            'filename': bundle_name,
            'size': bundle_path.stat().st_size,
            'sha256': digest,
        },
        'installers': installers,
    }
    manifest_path = out_dir / 'app_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return bundle_path, manifest_path


def main() -> int:
    parser = argparse.ArgumentParser(description='构建增量热更新包（app-bundle.zip）与 app_manifest.json')
    parser.add_argument('--version', default=APP_VERSION, help=f'发布版本号（默认 {APP_VERSION}）')
    parser.add_argument('--tag', default='', help='GitHub Release Tag（默认 v<version>）')
    parser.add_argument('--min-runtime', type=int, default=RUNTIME_VERSION, help=f'最低运行时版本（默认 {RUNTIME_VERSION}）')
    parser.add_argument('--out-dir', type=Path, default=ROOT / 'output' / 'app_release', help='输出目录')
    parser.add_argument('--note', action='append', default=[], help='更新日志条目（可多次传入）')
    parser.add_argument('--windows-installer', default='', help='可选 Windows 安装包文件名')
    parser.add_argument('--macos-installer', default='', help='可选 macOS 安装包文件名')
    args = parser.parse_args()

    version = args.version.strip().lstrip('v')
    tag = args.tag.strip() or f'v{version}'
    bundle_path, manifest_path = build_release(
        version=version,
        tag=tag,
        min_runtime_version=args.min_runtime,
        out_dir=args.out_dir.resolve(),
        changelog=[n.strip() for n in args.note if n.strip()],
        windows_installer=args.windows_installer,
        macos_installer=args.macos_installer,
    )
    print(f'已生成更新包：{bundle_path} ({bundle_path.stat().st_size} bytes)')
    print(f'已生成清单：{manifest_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
