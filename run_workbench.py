"""Start the local workbench; open its page only after the server is ready."""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import webbrowser

ROOT = Path(__file__).resolve().parent
FALLBACK_RUNTIME = ROOT / '.runtime' / 'python'
if FALLBACK_RUNTIME.is_dir() and str(FALLBACK_RUNTIME) not in sys.path:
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


def _default_log_path() -> Path:
    data_env = os.environ.get('WORKBENCH_DATA_DIR', '').strip()
    if data_env:
        base = Path(data_env)
        if not base.is_absolute():
            base = (ROOT / base).resolve()
    else:
        base = ROOT / 'workbench_data'
    return base / 'runtime' / 'logs' / 'workbench-startup.log'


def main() -> int:
    parser = argparse.ArgumentParser(description='启动本地四六级试卷管理与导出页面')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--open-browser', action='store_true')
    parser.add_argument('--log-file', type=Path, default=_default_log_path())
    args = parser.parse_args()

    log_file = args.log_file if args.log_file.is_absolute() else (ROOT / args.log_file).resolve()
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout),
            RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=2, encoding='utf-8'),
        ],
        force=True,
    )
    url = f'http://127.0.0.1:{args.port}'
    logging.info('启动试卷工作台：%s', url)
    try:
        if workbench_ready(url):
            logging.info('工作台已在运行，使用现有服务。')
            if args.open_browser:
                webbrowser.open(url, new=2)
            return 0
        # Report port conflicts before creating app state or changing job records.
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', args.port))
        if not (ROOT / 'web' / 'dist' / 'index.html').is_file():
            raise RuntimeError('缺少页面文件，请在 web 目录运行 npm run build。')
        import uvicorn
        from exam_workbench.app import create_app

        app = create_app()
        if args.open_browser:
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
