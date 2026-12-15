# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for CET Exam Workbench (Windows .exe & macOS .app)."""
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / 'web' / 'dist'), 'web/dist'),
    (str(ROOT / 'exam_workbench' / 'convert_pdf.ps1'), 'exam_workbench'),
]

for rel_dir in (
    'exam_workbench/answer_prompts',
    'exam_workbench/speaklab/voice_samples',
    'exam_workbench/speaklab/seed_data',
):
    cand = ROOT / rel_dir
    if cand.is_dir():
        datas.append((str(cand), rel_dir))

# Collect lightweight package data files (RapidOCR ONNX models + pyspellchecker dicts + docx templates)
for pkg in ('rapidocr_onnxruntime', 'spellchecker', 'docx'):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports = [
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'uvicorn.lifespan.off',
    'rapidocr_onnxruntime',
    'onnxruntime',
    'fitz',
]
hiddenimports += collect_submodules('exam_workbench')

# Explicitly exclude heavy ML frameworks so dev venvs never bloat the desktop package
excludes = [
    'torch',
    'torchvision',
    'torchaudio',
    'transformers',
    'timm',
    'huggingface_hub',
    'marker',
    'surya',
    'mineru',
    'magic_pdf',
    'paddle',
    'paddleocr',
    'tensorflow',
    'scipy',
    'matplotlib',
    'pytest',
    'tkinter',
    'IPython',
    'jupyter',
]

a = Analysis(
    [str(ROOT / 'run_workbench.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CET-Workbench',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=(sys.platform == 'win32'),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='CET-Workbench',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='CET-Workbench.app',
        icon=None,
        bundle_identifier='xyz.2270164.cet-workbench',
        info_plist={
            'CFBundleDisplayName': '四六级试卷工作台',
            'CFBundleShortVersionString': '2.1.0',
            'NSHighResolutionCapable': True,
        },
    )
