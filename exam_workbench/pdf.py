from pathlib import Path
import shutil
import subprocess
import os


def capability():
    word=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Microsoft Office/root/Office16/WINWORD.EXE'
    office=shutil.which('soffice') or shutil.which('libreoffice')
    return {'available':word.exists() or bool(office),'engine':'Microsoft Word' if word.exists() else ('LibreOffice' if office else None)}


def convert_pdf(docx_path,pdf_path):
    if os.name=='nt' and capability()['engine']=='Microsoft Word':
        script=Path(__file__).with_name('convert_pdf.ps1')
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                               '-File',str(script),'-InputPath',str(docx_path.resolve()),'-OutputPath',str(pdf_path.resolve())],
                              capture_output=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        office=shutil.which('soffice') or shutil.which('libreoffice')
        if not office:
            raise ValueError('PDF 导出需要 Microsoft Word 或 LibreOffice，请安装后重启服务')
        result=subprocess.run([office,'--headless','--convert-to','pdf','--outdir',str(pdf_path.parent),str(docx_path)],
                              capture_output=True,timeout=120)
    if result.returncode or not pdf_path.exists():
        raise RuntimeError('PDF 转换失败，请确认 Word 可正常启动。'+result.stderr.decode(errors='replace')[-500:])
