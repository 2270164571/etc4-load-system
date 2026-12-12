from pathlib import Path
import shutil
import subprocess
import os
import sys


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


def convert_pdf(docx_path, pdf_path):
    if os.name == 'nt' and capability()['engine'] == 'Microsoft Word':
        script = Path(__file__).with_name('convert_pdf.ps1')
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
             '-File', str(script), '-InputPath', str(docx_path.resolve()), '-OutputPath', str(pdf_path.resolve())],
            capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        office = _find_libreoffice()
        if not office:
            raise ValueError('PDF 导出需要 Microsoft Word 或 LibreOffice，请安装后重启服务')
        result = subprocess.run(
            [office, '--headless', '--convert-to', 'pdf', '--outdir', str(pdf_path.parent), str(docx_path)],
            capture_output=True, timeout=120,
        )
    if result.returncode or not pdf_path.exists():
        raise RuntimeError('PDF 转换失败，请确认 Word 或 LibreOffice 可正常启动。' + result.stderr.decode(errors='replace')[-500:])
