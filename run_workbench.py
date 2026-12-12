"""Start the local workbench; open its page only after the server is ready."""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import shutil
import socket
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import webbrowser

def _detect_bundle_root() -> Path:
    if getattr(sys, 'frozen', False):
        meipass = getattr(sys, '_MEIPASS', '')
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = _detect_bundle_root()
FALLBACK_RUNTIME = ROOT / '.runtime' / 'python'
if not getattr(sys, 'frozen', False) and FALLBACK_RUNTIME.is_dir() and str(FALLBACK_RUNTIME) not in sys.path:
    # Append at the end so packages in .venv take priority while .runtime acts as offline fallback.
    sys.path.append(str(FALLBACK_RUNTIME))


def workbench_ready(url: str) -> bool:
    # Local readiness checks must not pass through system HTTP proxies.
    try:
        with build_opener(ProxyHandler({})).open(url + '/api/health', timeout=1) as response:
            return json.load(response).get('service') == 'exam-workbench'
    except (URLError, OSError, ValueError):
        return False


def open_when_ready(url: str) -> None:
    for _ in range(120):
        if workbench_ready(url):
            try:
                webbrowser.open(url, new=2)
            except Exception:
                logging.exception('浏览器未能自动打开，请手动访问 %s', url)
            return
        time.sleep(0.25)
    logging.error('页面尚未就绪，请查看启动日志。地址：%s', url)


def _resolve_data_dir() -> Path:
    data_env = os.environ.get('WORKBENCH_DATA_DIR', '').strip()
    if data_env:
        base = Path(data_env)
        if not base.is_absolute():
            base = (ROOT / base).resolve()
        return base
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        portable = exe_dir / 'workbench_data'
        if portable.is_dir():
            return portable
        if os.name == 'nt':
            local_app = os.environ.get('LOCALAPPDATA', '').strip()
            if local_app:
                return (Path(local_app) / 'CET-Exam-Workbench' / 'workbench_data').resolve()
            return (Path.home() / 'AppData' / 'Local' / 'CET-Exam-Workbench' / 'workbench_data').resolve()
        if sys.platform == 'darwin':
            return (Path.home() / 'Library' / 'Application Support' / 'CET-Exam-Workbench' / 'workbench_data').resolve()
        xdg = os.environ.get('XDG_DATA_HOME', '').strip()
        if xdg:
            return (Path(xdg) / 'CET-Exam-Workbench' / 'workbench_data').resolve()
        return (Path.home() / '.local' / 'share' / 'CET-Exam-Workbench' / 'workbench_data').resolve()
    return (ROOT / 'workbench_data').resolve()


def _default_log_path() -> Path:
    return _resolve_data_dir() / 'runtime' / 'logs' / 'workbench-startup.log'


def _activate_hot_update_overlay(data_dir: Path) -> Path | None:
    """Prepend validated incremental hot-update directory to sys.path before importing exam_workbench."""
    current = data_dir / 'app_updates' / 'current'
    meta_path = current / 'meta.json'
    if not (
        meta_path.is_file()
        and (current / 'exam_workbench' / '__init__.py').is_file()
        and (current / 'web' / 'dist' / 'index.html').is_file()
    ):
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        min_runtime = int(meta.get('min_runtime_version') or 1)
        runtime_ver = 1
        version_file = ROOT / 'exam_workbench' / 'version.py'
        if version_file.is_file():
            for line in version_file.read_text(encoding='utf-8').splitlines():
                if line.strip().startswith('RUNTIME_VERSION'):
                    runtime_ver = int(line.split('=', 1)[1].strip())
                    break
        if min_runtime > runtime_ver:
            logging.warning('跳过不兼容的热更新包（需要运行时 v%s，当前 v%s）。', min_runtime, runtime_ver)
            return None
    except Exception:
        logging.warning('热更新包 meta.json 读取失败，已忽略覆盖层。')
        return None

    overlay_str = str(current)
    if overlay_str not in sys.path:
        sys.path.insert(0, overlay_str)
    os.environ['EXAM_WORKBENCH_ACTIVE_UPDATE_DIR'] = overlay_str
    os.environ['EXAM_WORKBENCH_FRONTEND_DIR'] = str(current / 'web' / 'dist')
    logging.info('已启用热更新版本 v%s（%s）', meta.get('app_version') or 'unknown', current)
    return current


def _auto_rollback_broken_overlay(data_dir: Path) -> None:
    updates_root = data_dir / 'app_updates'
    current = updates_root / 'current'
    previous = updates_root / 'previous'
    try:
        if current.exists():
            shutil.rmtree(current, ignore_errors=True)
        if previous.is_dir():
            shutil.move(str(previous), str(current))
            logging.warning('检测到热更新启动失败，已自动回滚到上一版本，请重新启动工作台。')
        else:
            logging.warning('检测到热更新启动失败，已自动清除覆盖层并恢复内置版本，请重新启动工作台。')
    except Exception:
        logging.exception('自动回滚热更新覆盖层失败')


def main() -> int:
    parser = argparse.ArgumentParser(description='启动本地四六级试卷管理与导出页面')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--open-browser', action='store_true')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--log-file', type=Path, default=_default_log_path())
    args = parser.parse_args()
    should_open_browser = (args.open_browser or getattr(sys, 'frozen', False)) and not args.no_browser

    log_file = args.log_file if args.log_file.is_absolute() else (ROOT / args.log_file).resolve()
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_handlers: list[logging.Handler] = [
        RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=2, encoding='utf-8'),
    ]
    if sys.stdout is not None:
        log_handlers.insert(0, logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        handlers=log_handlers,
        force=True,
    )
    url = f'http://127.0.0.1:{args.port}'
    logging.info('启动试卷工作台：%s', url)
    try:
        if workbench_ready(url):
            logging.info('工作台已在运行，使用现有服务。')
            if should_open_browser:
                webbrowser.open(url, new=2)
            return 0
        # Report port conflicts before creating app state or changing job records.
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', args.port))
        data_dir = _resolve_data_dir()
        active_overlay = _activate_hot_update_overlay(data_dir)
        frontend_dir = Path(os.environ.get('EXAM_WORKBENCH_FRONTEND_DIR') or (ROOT / 'web' / 'dist'))
        if not (frontend_dir / 'index.html').is_file():
            raise RuntimeError('缺少页面文件，请在 web 目录运行 npm run build。')
        import uvicorn
        try:
            from exam_workbench.app import create_app

            app = create_app()
        except Exception:
            if active_overlay is not None:
                _auto_rollback_broken_overlay(data_dir)
            raise
        if should_open_browser:
            threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        logging.info('启动日志：%s；关闭此窗口即可停止服务。', log_file.relative_to(ROOT) if log_file.is_relative_to(ROOT) else log_file)
        os.environ['EXAM_WORKBENCH_HEALTH_URL'] = f'{url}/api/health'
        uvicorn.run(app, host='127.0.0.1', port=args.port, log_config=None)
        return 0
    except KeyboardInterrupt:
        return 0
    except (Exception, SystemExit):
        logging.exception('工作台启动失败。请查看以上错误或启动日志：%s', log_file)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
