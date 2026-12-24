"""
Быстрая точка входа графического приложения Vision (.exe без окна консоли).
Мгновенно отображает заставку запуска на чистом PyQt6, перенаправляет стандартные потоки
в оконном режиме и перехватывает критические ошибки с записью в журнал.
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
os.environ.setdefault("QT_API", "pyqt6")

from PyQt6 import QtCore, QtGui, QtWidgets

from version import APP_NAME, APP_VERSION, get_bundle_dir, get_user_data_dir, is_frozen_app


def _rotate_log_if_large(path: Path, max_bytes: int) -> None:
    """Ротирует журнал в .old при превышении заданного размера."""
    try:
        if path.exists() and path.stat().st_size > max_bytes:
            old_path = path.with_suffix(path.suffix + ".old")
            if old_path.exists():
                old_path.unlink(missing_ok=True)
            path.replace(old_path)
    except Exception:
        pass


def _setup_safe_streams() -> Path:
    """Гарантирует наличие рабочих sys.stdout/stderr и возвращает путь к папке журналов."""
    log_dir = get_user_data_dir() / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        log_dir = Path(os.environ.get("TEMP") or ".")

    log_file = log_dir / "vision.log"
    _rotate_log_if_large(log_file, 5 * 1024 * 1024)
    if sys.stdout is None or sys.stderr is None:
        try:
            stream = open(log_file, "a", encoding="utf-8", buffering=1)
        except Exception:
            stream = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    return log_dir


def _install_crash_hook(log_dir: Path) -> None:
    """Перехватывает необработанные исключения, сохраняет отчёт и показывает понятное окно (GUI-поток)."""
    crash_log = log_dir / "crash.log"
    state = {"in_hook": False}

    def _handle_exception(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        if state["in_hook"]:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        state["in_hook"] = True
        try:
            _rotate_log_if_large(crash_log, 2 * 1024 * 1024)
            details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            try:
                with open(crash_log, "a", encoding="utf-8") as f:
                    f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
                    f.write(details)
            except Exception:
                pass
            app = QtWidgets.QApplication.instance()
            if app is not None and QtCore.QThread.currentThread() == app.thread():
                QtWidgets.QMessageBox.critical(
                    None,
                    "Критическая ошибка",
                    f"Произошёл непредвиденный сбой в работе программы.\n\n"
                    f"{exc_value}\n\nПодробности сохранены в файл:\n{crash_log}",
                )
        finally:
            state["in_hook"] = False

    sys.excepthook = _handle_exception


def _create_splash_pixmap(icon_path: Path) -> QtGui.QPixmap:
    """Создаёт аккуратную стартовую заставку без внешних изображений."""
    w, h = 440, 230
    pm = QtGui.QPixmap(w, h)
    pm.fill(QtCore.Qt.GlobalColor.transparent)

    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    rect = QtCore.QRectF(2, 2, w - 4, h - 4)
    grad = QtGui.QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, QtGui.QColor("#16171d"))
    grad.setColorAt(1.0, QtGui.QColor("#182b23"))
    p.setBrush(QtGui.QBrush(grad))
    p.setPen(QtGui.QPen(QtGui.QColor("#40916c"), 2.0))
    p.drawRoundedRect(rect, 14, 14)

    if icon_path.exists():
        ico = QtGui.QIcon(str(icon_path))
        ico.paint(p, QtCore.QRect(28, 40, 72, 72))

    p.setPen(QtGui.QColor("#edf2f4"))
    title_font = QtGui.QFont("Segoe UI", 22, QtGui.QFont.Weight.Bold)
    p.setFont(title_font)
    p.drawText(QtCore.QRect(118, 42, 295, 42), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{APP_NAME} {APP_VERSION}")

    p.setPen(QtGui.QColor("#95d5b2"))
    sub_font = QtGui.QFont("Segoe UI", 10)
    p.setFont(sub_font)
    p.drawText(
        QtCore.QRect(118, 86, 300, 44),
        QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap,
        "Просмотр и редактирование проектов\nлазерного сканирования и фотосъёмки",
    )

    p.setPen(QtGui.QColor("#adb5bd"))
    p.drawText(QtCore.QRect(28, 175, 384, 30), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "Подготовка модулей...")
    p.end()
    return pm


def _run_self_test(out_json: str) -> int:
    """Проверяет целостность сборки .exe и наличие всех ключевых библиотек без показа GUI."""
    t0 = time.perf_counter()
    required_modules = [
        "PyQt6",
        "PyQt6.QtWidgets",
        "qtpy",
        "numpy",
        "pandas",
        "openpyxl",
        "laspy",
        "lazrs",
        "geopandas",
        "pyogrio",
        "pyproj",
        "shapely",
        "cv2",
        "PIL",
        "pyvista",
        "pyvistaqt",
        "vtkmodules",
        "requests",
        "packaging",
        "version",
        "updater",
        "project_validator",
        "minimap_window",
        "merge_parts_dialog",
        "map_basemaps",
        "map_styles",
        "user_guide_content",
        "scene_cloud_index",
        "species_data",
        "attribute_model",
        "photo_viewer",
        "point_cloud_viewer",
        "ui_common",
        "icons",
        "vision_app",
    ]
    loaded = []
    missing = {}
    for mod in required_modules:
        try:
            __import__(mod)
            loaded.append(mod)
        except Exception as e:
            missing[mod] = f"{type(e).__name__}: {e}"

    from species_data import DEFAULT_DROPDOWN_FILE, COMMON_SPECIES
    elapsed = round(time.perf_counter() - t0, 3)
    report = {
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "frozen": is_frozen_app(),
        "elapsed_sec": elapsed,
        "dropdown_exists": DEFAULT_DROPDOWN_FILE.exists(),
        "species_count": len(COMMON_SPECIES),
        "loaded_count": len(loaded),
        "missing": missing,
        "ok": len(missing) == 0 and DEFAULT_DROPDOWN_FILE.exists() and len(COMMON_SPECIES) > 100,
    }
    out_p = Path(out_json)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


def main() -> int:
    log_dir = _setup_safe_streams()
    _install_crash_hook(log_dir)

    if len(sys.argv) >= 3 and sys.argv[1] == "--self-test":
        return _run_self_test(sys.argv[2])

    if hasattr(QtCore.Qt, "HighDpiScaleFactorRoundingPolicy"):
        QtWidgets.QApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("PhotoTree Vision")

    icon_path = get_bundle_dir() / "assets" / "vision.ico"
    if icon_path.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon_path)))

    splash = QtWidgets.QSplashScreen(_create_splash_pixmap(icon_path))
    splash.show()
    splash.showMessage(
        "  Загрузка модулей графики и облаков точек...",
        QtCore.Qt.AlignmentFlag.AlignBottom | QtCore.Qt.AlignmentFlag.AlignLeft,
        QtGui.QColor("#d8f3dc"),
    )
    app.processEvents()

    from vision_app import VisionMainWindow

    splash.showMessage(
        "  Инициализация главного окна...",
        QtCore.Qt.AlignmentFlag.AlignBottom | QtCore.Qt.AlignmentFlag.AlignLeft,
        QtGui.QColor("#d8f3dc"),
    )
    app.processEvents()

    initial_dir = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    window = VisionMainWindow(None)
    window.show()
    splash.finish(window)
    if initial_dir:
        QtCore.QTimer.singleShot(0, lambda d=initial_dir: window.load_project(d))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
