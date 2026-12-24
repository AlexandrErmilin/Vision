"""
Модуль комплексной проверки целостности проекта Vision перед сохранением и сдачей:
выявляет отсутствующие или лишние файлы (.las/.laz, фото), дубликаты имён,
незаполненные породы и диаметры, аномальные значения высоты/диаметра,
отсутствующие координаты, несоответствия разделов и остаточные служебные папки.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pandas as pd
from PyQt6 import QtCore, QtGui, QtWidgets

from attribute_model import (
    CLASS_CONFIG,
    ProjectDataManager,
    detect_class_from_filename,
    detect_class_from_string,
)

SEVERITY_LABELS_RU = {
    "error": "Ошибка",
    "warning": "Предупреждение",
    "info": "Замечание",
}

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
VEGETATION_CLASSES = {"t", "b", "g", "f", "m", "h", "v"}


@dataclass
class ValidationIssue:
    """Единичное замечание или ошибка, выявленная при проверке проекта."""

    severity: str  # "error" | "warning" | "info"
    category: str  # "Файлы" | "Свойства" | "Геометрия" | "Координаты" | "Служебные файлы"
    row_index: Optional[int]
    filename: str
    message: str


def _to_float_safe(val: Any) -> float:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return 0.0
    try:
        s = str(val).replace(",", ".").strip()
        if not s or s.lower() in ("nan", "none"):
            return 0.0
        res = float(s)
        return res if math.isfinite(res) else 0.0
    except (ValueError, TypeError):
        return 0.0


def _clean_text(val: Any) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    s = str(val).strip()
    return "" if s.lower() in ("nan", "none") else s


def validate_project(
    project_manager: ProjectDataManager,
    df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """
    Выполняет полную проверку целостности проекта и возвращает словарь:
    {"issues": List[ValidationIssue], "summary": Dict[str, Any]}.
    """
    issues: List[ValidationIssue] = []
    target_df = df if df is not None else project_manager.df
    project_dir = Path(project_manager.project_dir)

    # 1. Остаточные служебные папки в корне проекта
    try:
        for child in sorted(project_dir.iterdir(), key=lambda p: p.name):
            if not child.is_dir():
                continue
            if child.name.startswith(("_tmp_ren_", "_tmp_undo_merge_")):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        category="Служебные файлы",
                        row_index=None,
                        filename=child.name,
                        message=(
                            f"Обнаружена незавершённая временная папка перемещения '{child.name}'. "
                            "Проверьте сохранность файлов внутри перед дальнейшей перенумерацией."
                        ),
                    )
                )
            elif child.name.startswith("_orphans_backup_"):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Служебные файлы",
                        row_index=None,
                        filename=child.name,
                        message=(
                            f"Присутствует папка сохранённых ранее неучтённых файлов '{child.name}'."
                        ),
                    )
                )
            elif child.name.startswith(".vision_merged_backup_") or child.name == ".vision_trash":
                issues.append(
                    ValidationIssue(
                        severity="info",
                        category="Служебные файлы",
                        row_index=None,
                        filename=child.name,
                        message=(
                            f"Служебная резервная папка '{child.name}' занимает место на диске; "
                            "можно очистить после окончательной проверки."
                        ),
                    )
                )
    except Exception:
        pass

    if target_df is None or target_df.empty:
        issues.append(
            ValidationIssue(
                severity="error",
                category="Файлы",
                row_index=None,
                filename="Таблица проекта",
                message="Таблица объектов пуста — не найдено ни одной записи.",
            )
        )
        return {
            "issues": issues,
            "summary": {
                "total_rows": 0,
                "species_filled": 0,
                "species_missing": 0,
                "trees_without_diam": 0,
                "without_photos": 0,
                "emergency_count": 0,
                "errors": sum(1 for x in issues if x.severity == "error"),
                "warnings": sum(1 for x in issues if x.severity == "warning"),
                "infos": sum(1 for x in issues if x.severity == "info"),
            },
        }

    # Проверка дубликатов FileName
    fn_first_row: Dict[str, int] = {}
    seen_las_resolved = set()

    species_filled = 0
    species_missing = 0
    trees_without_diam = 0
    without_photos = 0
    emergency_count = 0

    for r in range(len(target_df)):
        row_series = target_df.iloc[r]
        row_dict = row_series.to_dict()

        fn = _clean_text(row_dict.get("FileName"))
        fn_key = fn.lower()
        if fn:
            if fn_key in fn_first_row:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        category="Файлы",
                        row_index=r,
                        filename=fn,
                        message=(
                            f"Повторяющееся имя файла '{fn}' "
                            f"(уже встречается в строке {fn_first_row[fn_key] + 1})."
                        ),
                    )
                )
            else:
                fn_first_row[fn_key] = r
        else:
            issues.append(
                ValidationIssue(
                    severity="error",
                    category="Файлы",
                    row_index=r,
                    filename=f"Строка {r + 1}",
                    message="Пустое имя файла в строке таблицы.",
                )
            )

        cls_code = project_manager.get_class_of_row(row_dict)
        expected_lf = CLASS_CONFIG.get(cls_code, {}).get("name", "")

        # Проверка файла облака точек .las/.laz
        las_path = project_manager.get_las_path_for_row(row_dict)
        if not las_path or not las_path.exists():
            issues.append(
                ValidationIssue(
                    severity="error",
                    category="Файлы",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message=f"Не найден файл облака точек (.las/.laz) для '{fn or f'строки {r + 1}'}'.",
                )
            )
        else:
            try:
                seen_las_resolved.add(las_path.resolve())
            except Exception:
                seen_las_resolved.add(las_path)

        # Проверка соответствия раздела по префиксу имени и Жизненной форме
        lf = _clean_text(row_dict.get("LifeForm"))
        fn_cls = detect_class_from_filename(fn) if fn else cls_code
        fn_has_known_prefix = bool(
            fn and (fn.split("_", 1)[0].lower() in CLASS_CONFIG)
        )
        lf_cls = detect_class_from_string(lf) if lf else None
        if fn_has_known_prefix and lf and lf_cls != fn_cls:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Свойства",
                    row_index=r,
                    filename=fn,
                    message=(
                        f"Несоответствие раздела: имя файла указывает на «{CLASS_CONFIG[fn_cls]['name']}», "
                        f"а в таблице указано «{lf}»."
                    ),
                )
            )

        # Проверка фотографий и путей в столбце photos
        manual_photos_str = _clean_text(row_dict.get("photos"))
        if manual_photos_str:
            broken_parts = []
            for part in manual_photos_str.split(";"):
                p_clean = part.strip()
                if not p_clean:
                    continue
                p_obj = Path(p_clean)
                if not p_obj.is_absolute():
                    p_obj = project_dir / p_clean
                if not p_obj.exists():
                    broken_parts.append(p_clean)
            if broken_parts:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Файлы",
                        row_index=r,
                        filename=fn or f"Строка {r + 1}",
                        message=f"Битая ссылка на фото в столбце таблицы: {', '.join(broken_parts[:2])}.",
                    )
                )

        found_photos = project_manager.get_photos_for_row(row_dict)
        if not found_photos and cls_code in VEGETATION_CLASSES:
            without_photos += 1
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Файлы",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message="Для объекта не найдено ни одной фотографии.",
                )
            )

        # Проверка породы
        species = _clean_text(row_dict.get("Species"))
        if species:
            species_filled += 1
        else:
            species_missing += 1
            if cls_code in ("t", "b"):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Свойства",
                        row_index=r,
                        filename=fn or f"Строка {r + 1}",
                        message="Не заполнена порода (вид) объекта.",
                    )
                )

        # Проверка диаметра и высоты
        diam = _to_float_safe(row_dict.get("Diam_cm"))
        height = _to_float_safe(row_dict.get("Height_m"))

        if cls_code == "t" and diam <= 0.0:
            trees_without_diam += 1
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Геометрия",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message="Для дерева не указан диаметр ствола (Диаметр = 0 см).",
                )
            )
        elif diam > 200.0:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Геометрия",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message=f"Аномально большой диаметр ствола: {diam:.1f} см (> 200 см).",
                )
            )

        if cls_code in VEGETATION_CLASSES:
            if height <= 0.0:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Геометрия",
                        row_index=r,
                        filename=fn or f"Строка {r + 1}",
                        message="Нулевая или отсутствующая высота объекта (Высота = 0 м).",
                    )
                )
            elif cls_code == "t" and height < 0.5:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Геометрия",
                        row_index=r,
                        filename=fn or f"Строка {r + 1}",
                        message=f"Подозрительно малая высота для дерева: {height:.2f} м (< 0.5 м).",
                    )
                )
            elif height > 60.0:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        category="Геометрия",
                        row_index=r,
                        filename=fn or f"Строка {r + 1}",
                        message=f"Аномально большая высота объекта: {height:.1f} м (> 60 м).",
                    )
                )

        # Проверка координат (Lat/Lon или geometry)
        lat = _to_float_safe(row_dict.get("Lat"))
        lon = _to_float_safe(row_dict.get("Lon"))
        geom = row_dict.get("geometry")
        has_geom = geom is not None and not getattr(geom, "is_empty", True)
        if not has_geom and abs(lat) < 1e-9 and abs(lon) < 1e-9:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Координаты",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message="Отсутствуют координаты расположения объекта (Широта/Долгота = 0 и нет геометрии).",
                )
            )
        elif abs(lat) > 90.0 or abs(lon) > 180.0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    category="Координаты",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message=(
                        f"Координаты вне диапазона WGS84: широта={lat:.6f}, долгота={lon:.6f}."
                    ),
                )
            )

        # Аварийные и сухостойные деревья (для итогового контроля перед сдачей)
        status_str = _clean_text(row_dict.get("Status"))
        low_status = status_str.lower()
        if "аварий" in low_status or "сухост" in low_status:
            emergency_count += 1
            issues.append(
                ValidationIssue(
                    severity="info",
                    category="Свойства",
                    row_index=r,
                    filename=fn or f"Строка {r + 1}",
                    message=f"Объект отмечен со статусом «{status_str}» — рекомендуется контрольный просмотр.",
                )
            )

    # Поиск неучтённых облаков .las/.laz на диске (исключая исходную сцену проекта в корне)
    scene_resolved = None
    scene_path = getattr(project_manager, "scene_cloud_path", None)
    if scene_path is not None:
        try:
            scene_resolved = scene_path.resolve()
        except Exception:
            scene_resolved = scene_path

    checked_orphan_paths = set()
    for _key, las_p in sorted(project_manager.las_index.items(), key=lambda kv: str(kv[1])):
        try:
            las_resolved = las_p.resolve()
        except Exception:
            las_resolved = las_p
        if las_resolved in checked_orphan_paths:
            continue
        checked_orphan_paths.add(las_resolved)
        if scene_resolved is not None and las_resolved == scene_resolved:
            continue
        if las_resolved not in seen_las_resolved:
            try:
                rel = las_p.relative_to(project_dir).as_posix()
            except ValueError:
                rel = las_p.name
            issues.append(
                ValidationIssue(
                    severity="warning",
                    category="Файлы",
                    row_index=None,
                    filename=las_p.name,
                    message=f"Неучтённый файл облака '{rel}' присутствует на диске, но отсутствует в таблице.",
                )
            )

    issues.sort(key=lambda it: (SEVERITY_ORDER.get(it.severity, 9), it.row_index if it.row_index is not None else 10**9))

    return {
        "issues": issues,
        "summary": {
            "total_rows": len(target_df),
            "species_filled": species_filled,
            "species_missing": species_missing,
            "trees_without_diam": trees_without_diam,
            "without_photos": without_photos,
            "emergency_count": emergency_count,
            "errors": sum(1 for x in issues if x.severity == "error"),
            "warnings": sum(1 for x in issues if x.severity == "warning"),
            "infos": sum(1 for x in issues if x.severity == "info"),
        },
    }


class ProjectValidationDialog(QtWidgets.QDialog):
    """Окно результатов проверки целостности проекта с фильтрацией и переходом к объекту."""

    jump_to_row = QtCore.pyqtSignal(int)

    def __init__(
        self,
        report: Dict[str, Any],
        refresh_callback: Optional[Callable[[], Dict[str, Any]]] = None,
        parent=None,
        is_dark: bool = True,
    ):
        super().__init__(parent)
        self.report = report
        self.refresh_callback = refresh_callback
        self.is_dark = bool(is_dark)
        self._filtered_issues: List[ValidationIssue] = []

        self.setWindowTitle("Проверка целостности проекта")
        self.resize(900, 580)
        self._init_ui()
        self._apply_theme()
        self._populate_data()

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        self.lbl_summary = QtWidgets.QLabel("")
        self.lbl_summary.setWordWrap(True)
        font_sum = self.lbl_summary.font()
        font_sum.setBold(True)
        self.lbl_summary.setFont(font_sum)
        root.addWidget(self.lbl_summary)

        filter_row = QtWidgets.QHBoxLayout()
        filter_row.addWidget(QtWidgets.QLabel("Уровень:"))
        self.combo_severity = QtWidgets.QComboBox()
        self.combo_severity.addItem("Все уровни", "all")
        self.combo_severity.addItem("Ошибки", "error")
        self.combo_severity.addItem("Предупреждения", "warning")
        self.combo_severity.addItem("Замечания", "info")
        self.combo_severity.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.combo_severity)

        filter_row.addWidget(QtWidgets.QLabel("Категория:"))
        self.combo_category = QtWidgets.QComboBox()
        self.combo_category.addItem("Все категории", "all")
        for cat in ("Файлы", "Свойства", "Геометрия", "Координаты", "Служебные файлы"):
            self.combo_category.addItem(cat, cat)
        self.combo_category.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.combo_category)

        filter_row.addWidget(QtWidgets.QLabel("Поиск:"))
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Имя файла или текст замечания...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filters)
        filter_row.addWidget(self.search_edit, 1)
        root.addLayout(filter_row)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Уровень", "Категория", "Объект", "Описание"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemDoubleClicked.connect(lambda _it: self._on_jump_clicked())
        self.table.itemSelectionChanged.connect(self._update_jump_button)
        root.addWidget(self.table, 1)

        btn_row = QtWidgets.QHBoxLayout()
        self.btn_jump = QtWidgets.QPushButton("Перейти к объекту")
        self.btn_jump.clicked.connect(self._on_jump_clicked)
        btn_row.addWidget(self.btn_jump)

        self.btn_refresh = QtWidgets.QPushButton("Проверить снова")
        self.btn_refresh.clicked.connect(self._on_refresh_clicked)
        btn_row.addWidget(self.btn_refresh)

        self.btn_export = QtWidgets.QPushButton("Сохранить отчёт (CSV)...")
        self.btn_export.clicked.connect(self._on_export_csv)
        btn_row.addWidget(self.btn_export)

        btn_row.addStretch()
        self.btn_close = QtWidgets.QPushButton("Закрыть")
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def _apply_theme(self):
        if self.is_dark:
            self.setStyleSheet(
                """
                QDialog { background-color: #16171d; color: #edf2f4; }
                QLabel { color: #edf2f4; }
                QTableWidget {
                    background-color: #1e1f29; color: #edf2f4;
                    gridline-color: #2d2f3d; border: 1px solid #2d2f3d;
                }
                QHeaderView::section {
                    background-color: #262936; color: #edf2f4;
                    border: 1px solid #2d2f3d; padding: 4px 6px;
                }
                QLineEdit, QComboBox {
                    background-color: #1e1f29; color: #edf2f4;
                    border: 1px solid #3a3f52; border-radius: 4px; padding: 4px 6px;
                }
                QPushButton {
                    background-color: #262936; color: #edf2f4;
                    border: 1px solid #3a3f52; border-radius: 5px; padding: 6px 12px;
                }
                QPushButton:hover { background-color: #323646; }
                QPushButton:disabled { color: #6c757d; }
                """
            )
        else:
            self.setStyleSheet(
                """
                QDialog { background-color: #f8f9fa; color: #212529; }
                QLabel { color: #212529; }
                QTableWidget {
                    background-color: #ffffff; color: #212529;
                    gridline-color: #dee2e6; border: 1px solid #ced4da;
                }
                QHeaderView::section {
                    background-color: #e9ecef; color: #212529;
                    border: 1px solid #ced4da; padding: 4px 6px;
                }
                QLineEdit, QComboBox {
                    background-color: #ffffff; color: #212529;
                    border: 1px solid #ced4da; border-radius: 4px; padding: 4px 6px;
                }
                QPushButton {
                    background-color: #e9ecef; color: #212529;
                    border: 1px solid #ced4da; border-radius: 5px; padding: 6px 12px;
                }
                QPushButton:hover { background-color: #dee2e6; }
                QPushButton:disabled { color: #adb5bd; }
                """
            )

    def _populate_data(self):
        s = self.report.get("summary", {})
        total = int(s.get("total_rows", 0))
        filled = int(s.get("species_filled", 0))
        pct = int(round((filled * 100.0) / total)) if total > 0 else 0
        self.lbl_summary.setText(
            f"Всего объектов: {total}  |  Заполнено пород: {filled} ({pct}%)  |  "
            f"Ошибок: {s.get('errors', 0)}  |  Предупреждений: {s.get('warnings', 0)}  |  "
            f"Замечаний: {s.get('infos', 0)}"
        )
        self._apply_filters()

    def _apply_filters(self):
        sev_filter = self.combo_severity.currentData()
        cat_filter = self.combo_category.currentData()
        query = self.search_edit.text().strip().lower().replace("ё", "е")

        all_issues: List[ValidationIssue] = self.report.get("issues", [])
        filtered: List[ValidationIssue] = []
        for iss in all_issues:
            if sev_filter != "all" and iss.severity != sev_filter:
                continue
            if cat_filter != "all" and iss.category != cat_filter:
                continue
            if query:
                hay = f"{iss.filename} {iss.category} {iss.message}".lower().replace("ё", "е")
                if query not in hay:
                    continue
            filtered.append(iss)

        self._filtered_issues = filtered
        self.table.setRowCount(len(filtered))

        for r, iss in enumerate(filtered):
            sev_item = QtWidgets.QTableWidgetItem(SEVERITY_LABELS_RU.get(iss.severity, iss.severity))
            cat_item = QtWidgets.QTableWidgetItem(iss.category)
            obj_item = QtWidgets.QTableWidgetItem(iss.filename)
            msg_item = QtWidgets.QTableWidgetItem(iss.message)

            if iss.severity == "error":
                fg = QtGui.QColor("#ff6b6b" if self.is_dark else "#c92a2a")
            elif iss.severity == "warning":
                fg = QtGui.QColor("#ffd166" if self.is_dark else "#b35900")
            else:
                fg = QtGui.QColor("#74c0fc" if self.is_dark else "#1864ab")
            sev_item.setForeground(QtGui.QBrush(fg))
            font_b = sev_item.font()
            font_b.setBold(True)
            sev_item.setFont(font_b)

            self.table.setItem(r, 0, sev_item)
            self.table.setItem(r, 1, cat_item)
            self.table.setItem(r, 2, obj_item)
            self.table.setItem(r, 3, msg_item)

        self.table.setColumnWidth(0, 125)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(2, 145)
        self._update_jump_button()

    def _update_jump_button(self):
        row = self.table.currentRow()
        can_jump = (
            0 <= row < len(self._filtered_issues)
            and self._filtered_issues[row].row_index is not None
        )
        self.btn_jump.setEnabled(can_jump)

    def _on_jump_clicked(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._filtered_issues):
            idx = self._filtered_issues[row].row_index
            if idx is not None:
                self.jump_to_row.emit(int(idx))

    def _on_refresh_clicked(self):
        if self.refresh_callback is not None:
            self.report = self.refresh_callback()
            self._populate_data()

    def _on_export_csv(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Сохранить отчёт проверки проекта",
            "Отчёт_проверки_проекта.csv",
            "Таблицы CSV (*.csv)",
        )
        if not path:
            return
        try:
            self.export_to_csv(Path(path))
        except OSError as ex:
            QtWidgets.QMessageBox.critical(
                self,
                "Ошибка сохранения отчёта",
                f"Не удалось сохранить отчёт в файл:\n{path}\n\nПричина: {ex}",
            )
            return
        QtWidgets.QMessageBox.information(
            self,
            "Отчёт сохранён",
            f"Отчёт проверки проекта успешно сохранён в файл:\n{path}",
        )

    def export_to_csv(self, target_path: Path) -> None:
        """Сохраняет текущие отфильтрованные строки отчёта в CSV в кодировке UTF-8."""
        with open(target_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["Уровень", "Категория", "Объект", "Строка", "Описание"])
            for iss in self._filtered_issues:
                writer.writerow([
                    SEVERITY_LABELS_RU.get(iss.severity, iss.severity),
                    iss.category,
                    iss.filename,
                    "" if iss.row_index is None else iss.row_index + 1,
                    iss.message,
                ])
