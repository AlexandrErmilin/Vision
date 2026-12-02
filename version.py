"""
Единые сведения о версии приложения, адресах выпусков на GitHub
и безопасное определение рабочих каталогов для запуска из исходного кода и .exe.
"""

import os
import sys
from pathlib import Path

APP_NAME = "Vision"
APP_DISPLAY_NAME = "Просмотрщик и редактор проектов деревьев (Vision)"
APP_VERSION = "2.4.1"

GITHUB_OWNER = "AlexandrErmilin"
GITHUB_REPO = "Vision"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
GITHUB_RELEASES_URL = f"{GITHUB_REPO_URL}/releases"
GITHUB_API_LATEST_RELEASE = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)


def is_frozen_app() -> bool:
    """Возвращает True, если программа запущена из собранного исполняемого файла (.exe)."""
    return bool(getattr(sys, "frozen", False))


def get_app_base_dir() -> Path:
    """Возвращает каталог рядом с исполняемым файлом (.exe) или с исходным кодом."""
    if is_frozen_app():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_bundle_dir() -> Path:
    """Возвращает каталог со встроенными ресурсами (внутри сборки PyInstaller или рядом с кодом)."""
    if is_frozen_app():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_user_data_dir() -> Path:
    """Возвращает пользовательский каталог настроек и кэша (%LOCALAPPDATA%\\Vision)."""
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


def is_installed_app() -> bool:
    """Возвращает True, если приложение установлено через мастер установки (присутствует unins*.exe)."""
    if not is_frozen_app():
        return False
    base = get_app_base_dir()
    return (base / "unins000.exe").exists() or any(base.glob("unins*.exe"))
