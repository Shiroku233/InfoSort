# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder 打包：python -m infosort serve 的 Windows exe。"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH)

datas = []
binaries = []
for source, target in [
    (ROOT / "infosort" / "templates", "infosort/templates"),
    (ROOT / "infosort" / "prompts", "infosort/prompts"),
    (ROOT / "frontend" / "dist", "frontend/dist"),
]:
    if source.exists():
        datas.append((str(source), target))
datas += collect_data_files("jieba")
# 可选 ASR：把 faster-whisper 的 VAD 资源与 ctranslate2/onnxruntime 的 DLL 打进去
for package in ("faster_whisper", "ctranslate2", "onnxruntime"):
    try:
        datas += collect_data_files(package)
    except Exception:
        pass
    try:
        binaries += collect_dynamic_libs(package)
    except Exception:
        pass

hiddenimports = [
    "faster_whisper",
    "ctranslate2",
    "av",
    "onnxruntime",
    "tokenizers",
    "huggingface_hub",
    "python_multipart",
    "multipart",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "uvicorn.protocols.utils",
    "uvicorn.importer",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "mypy", "ruff", "tkinter", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="InfoSort",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="InfoSort",
)
