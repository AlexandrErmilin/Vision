# -*- mode: python ; coding: utf-8 -*-
"""
Спецификация сборки Vision в быстрозапускаемый исполняемый файл без окна консоли.
Используется режим папки (--onedir) без упаковки UPX для мгновенного старта (~2–4 с)
без распаковки во временную директорию и лишних проверок антивирусом.
"""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

datas = [
    ("dropdown_choices.json", "."),
    ("assets/vision.ico", "assets"),
]
datas += collect_data_files("pyproj")
datas += collect_data_files("pyogrio")

binaries = []
binaries += collect_dynamic_libs("pyogrio")
binaries += collect_dynamic_libs("lazrs")
binaries += collect_dynamic_libs("vtkmodules")

hiddenimports = [
    "lazrs",
    "laspy.compression",
    "laspy.lazbackend",
    "openpyxl",
    "pyogrio",
    "pyogrio._geometry",
    "pyogrio._io",
    "pyogrio._ogr",
    "pyogrio._vsi",
    "pyproj",
    "pyproj.datadir",
    "shapely",
    "geopandas",
    "cv2",
    "PIL",
    "PIL.Image",
    "PIL.ImageOps",
    "PIL.TiffImagePlugin",
    "PIL.TiffTags",
    "PIL.PngImagePlugin",
    "PIL.JpegImagePlugin",
    "sqlite3",
    "pyvista",
    "pyvistaqt",
    "qtpy",
    "requests",
    "packaging",
    "packaging.version",
    "version",
    "updater",
    "project_validator",
    "minimap_window",
    "merge_parts_dialog",
    "map_basemaps",
    "map_styles",
    "vision_app",
    "user_guide_content",
    "attribute_model",
    "point_cloud_viewer",
    "scene_cloud_index",
    "photo_viewer",
    "species_data",
    "ui_common",
    "icons",
] + collect_submodules("vtkmodules")

excludes = [
    "tkinter",
    "_tkinter",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "sphinx",
    "docutils",
    "PyQt5",
    "PySide2",
    "PySide6",
]

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Vision",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/vision.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Vision",
)
