from pathlib import Path
from threading import Lock
import json
import shutil
import subprocess
import tempfile
import os
import sys

_PDF_ENGINE_LOCK = Lock()


def _find_libreoffice():
    found = shutil.which('soffice') or shutil.which('libreoffice')
    if found:
        return found
    if sys.platform == 'darwin':
        mac_cand = Path('/Applications/LibreOffice.app/Contents/MacOS/soffice')
        if mac_cand.is_file():
            return str(mac_cand)
    elif os.name == 'nt':
        for base in (os.environ.get('ProgramFiles', ''), os.environ.get('ProgramFiles(x86)', '')):
            if not base:
                continue
            cand = Path(base) / 'LibreOffice' / 'program' / 'soffice.exe'
            if cand.is_file():
                return str(cand)
    return None


def capability():
    word = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Microsoft Office/root/Office16/WINWORD.EXE'
    office = _find_libreoffice()
    return {
        'available': (os.name == 'nt' and word.exists()) or bool(office),
        'engine': 'Microsoft Word' if (os.name == 'nt' and word.exists()) else ('LibreOffice' if office else None),
    }


def convert_pdfs(pairs: list[tuple[Path, Path]]) -> dict[Path, str | None]:
    """Convert multiple (docx_path, pdf_path) pairs, reusing a single engine process per batch."""
    if not pairs:
        return {}
    normalized = [(Path(src), Path(dst)) for src, dst in pairs]
    outcomes: dict[Path, str | None] = {}

    if os.name == 'nt' and capability()['engine'] == 'Microsoft Word':
        script = Path(__file__).with_name('convert_pdf.ps1')
        with _PDF_ENGINE_LOCK, tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pairs_path = tmp_root / 'pairs.json'
            result_path = tmp_root / 'results.json'
            payload = [
                {'input': str(src.resolve()), 'output': str(dst.resolve())}
                for src, dst in normalized
            ]
            pairs_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            timeout = max(120, 45 * len(normalized))
            result = subprocess.run(
                [
                    'powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', str(script),
                    '-PairsJson', str(pairs_path),
                    '-ResultJson', str(result_path),
                ],
                capture_output=True,
                timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            by_output: dict[str, str | None] = {}
            if result_path.exists():
                try:
                    raw = json.loads(result_path.read_text(encoding='utf-8-sig') or '[]')
                    if isinstance(raw, dict):
                        raw = [raw]
                    for entry in raw:
                        by_output[str(Path(entry['output']).resolve())] = entry.get('error')
                except Exception:
                    pass
            stderr_tail = result.stderr.decode(errors='replace')[-500:]
            for _, dst in normalized:
                resolved_dst = str(dst.resolve())
                err = by_output.get(resolved_dst)
                if err:
                    outcomes[dst] = f'PDF 转换失败：{err}'
                elif result.returncode or not dst.exists():
                    outcomes[dst] = 'PDF 转换失败，请确认 Word 可正常启动。' + stderr_tail
                else:
                    outcomes[dst] = None
        return outcomes

    office = _find_libreoffice()
    if not office:
        raise ValueError('PDF 导出需要 Microsoft Word 或 LibreOffice，请安装后重启服务')

    by_dir: dict[Path, list[tuple[Path, Path]]] = {}
    for src, dst in normalized:
        by_dir.setdefault(dst.parent, []).append((src, dst))

    with _PDF_ENGINE_LOCK:
        for out_dir, group in by_dir.items():
            timeout = max(120, 45 * len(group))
            result = subprocess.run(
                [office, '--headless', '--convert-to', 'pdf', '--outdir', str(out_dir), *(str(src) for src, _ in group)],
                capture_output=True,
                timeout=timeout,
            )
            stderr_tail = result.stderr.decode(errors='replace')[-500:]
            for src, dst in group:
                generated = out_dir / f'{src.stem}.pdf'
                if generated != dst and generated.exists() and not dst.exists():
                    generated.replace(dst)
                if result.returncode or not dst.exists():
                    outcomes[dst] = 'PDF 转换失败，请确认 LibreOffice 可正常启动。' + stderr_tail
                else:
                    outcomes[dst] = None
    return outcomes


def convert_pdf(docx_path, pdf_path):
    src, dst = Path(docx_path), Path(pdf_path)
    outcomes = convert_pdfs([(src, dst)])
    err = outcomes.get(dst)
    if err:
        raise RuntimeError(err)
