"""
Скрипт сборки выпуска Vision для Windows:
1. Проверяет или создаёт значок assets/vision.ico.
2. Собирает быструю папку-приложение через PyInstaller (Vision.spec, режим --onedir без окна .cmd).
3. Создаёт переносимый архив dist/Vision_<version>_win64.zip.
4. При наличии Inno Setup (ISCC.exe) собирает установщик dist/Vision_Setup_<version>.exe.
5. Записывает контрольные суммы в dist/SHA256SUMS.txt.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import List, Optional

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from version import APP_VERSION


def _find_iscc() -> Optional[Path]:
    in_path = shutil.which("ISCC") or shutil.which("iscc")
    if in_path:
        return Path(in_path)
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _create_portable_zip(src_dir: Path, out_zip: Path) -> Path:
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file():
                rel = file_path.relative_to(src_dir.parent)
                zf.write(file_path, arcname=str(rel))
    return out_zip


def main() -> int:
    root = Path(__file__).resolve().parent
    os.chdir(root)

    ico_path = root / "assets" / "vision.ico"
    if not ico_path.exists():
        subprocess.check_call([sys.executable, str(root / "scripts" / "generate_icon.py")])

    spec_path = root / "Vision.spec"
    dist_dir = root / "dist"
    app_out_dir = dist_dir / "Vision"

    print(f"=== Сборка Vision {APP_VERSION} через PyInstaller ===")
    subprocess.check_call(
        [sys.executable, "-m", "PyInstaller", str(spec_path), "--noconfirm", "--clean"]
    )

    exe_path = app_out_dir / "Vision.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Не найден собранный файл {exe_path}")

    artifacts: List[Path] = []

    zip_path = dist_dir / f"Vision_{APP_VERSION}_win64.zip"
    print(f"=== Упаковка переносимой сборки: {zip_path.name} ===")
    _create_portable_zip(app_out_dir, zip_path)
    artifacts.append(zip_path)

    iscc = _find_iscc()
    iss_path = root / "installer" / "Vision.iss"
    if iscc and iss_path.exists():
        print(f"=== Сборка установщика Inno Setup: {iscc} ===")
        subprocess.check_call([str(iscc), f"/DAppVersion={APP_VERSION}", str(iss_path)])
        setup_exe = dist_dir / f"Vision_Setup_{APP_VERSION}.exe"
        if setup_exe.exists():
            artifacts.append(setup_exe)
    else:
        print("[Предупреждение] Inno Setup (ISCC.exe) не найден — установщик .exe не собран локально.")

    sums_path = dist_dir / "SHA256SUMS.txt"
    lines = [f"{_sha256_file(art)}  {art.name}" for art in artifacts]
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("=== Готовые файлы выпуска ===")
    for art in artifacts + [sums_path]:
        size_mb = art.stat().st_size / (1024 * 1024)
        print(f"  - {art} ({size_mb:.1f} МБ)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
