import sys
import os

# Настройка High-DPI масштабирования для мониторов Windows перед инициализацией GUI
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
os.environ.setdefault("QT_API", "pyqt6")

import json
from pathlib import Path
from typing import Optional, Union, Dict, List, Tuple
import numpy as np

from PyQt6 import QtWidgets, QtCore, QtGui

from point_cloud_viewer import PointCloudViewer
from photo_viewer import PhotoViewer
from attribute_model import TreeTableModel, ProjectDataManager, CLASS_CONFIG, detect_class_from_string, detect_class_from_filename
from species_data import (
    COMMON_SPECIES, STATUS_CHOICES, LIFE_FORMS,
    HABITUS_CHOICES, CROWN_DEFECTS_CHOICES, STEM_DEFECTS_CHOICES,
    DEFAULT_DROPDOWN_FILE, load_dropdown_choices, find_dropdown_choices_file,
    ensure_editable_dropdown_file,
)
from version import APP_DISPLAY_NAME, APP_VERSION, GITHUB_REPO_URL, get_bundle_dir
from updater import UpdateCheckWorker, UpdateDialog
from project_validator import validate_project, ProjectValidationDialog
from minimap_window import MiniMapWindow


from ui_common import (
    DARK_STYLESHEET, LIGHT_STYLESHEET,
    EditableDropdown, EditableComboBoxDelegate
)
from icons import get_icon, get_pixmap


def _safe_float(val, default: float = 0.0) -> float:
    """Безопасно преобразует значение (включая NaN, None и запятую) к конечному float."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return default
    try:
        s = str(val).replace(',', '.').strip()
        if not s or s.lower() in ('nan', 'none'):
            return default
        res = float(s)
        return res if np.isfinite(res) else default
    except (ValueError, TypeError):
        return default


def _safe_str(val, default: str = "") -> str:
    """Безопасно преобразует строковое значение, очищая NaN и None."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return default
    s = str(val)
    return default if s.strip().lower() in ('nan', 'none') else s


# Соответствие русских букв физической латинской раскладке ЙЦУКЕН для защиты от конфликтов горячих клавиш
RU_TO_EN_KEY_MAP: Dict[str, str] = {
    'Й': 'Q', 'Ц': 'W', 'У': 'E', 'К': 'R', 'Е': 'T', 'Н': 'Y', 'Г': 'U', 'Ш': 'I', 'Щ': 'O', 'З': 'P',
    'Х': '[', 'Ъ': ']',
    'Ф': 'A', 'Ы': 'S', 'В': 'D', 'А': 'F', 'П': 'G', 'Р': 'H', 'О': 'J', 'Л': 'K', 'Д': 'L',
    'Ж': ';', 'Э': "'",
    'Я': 'Z', 'Ч': 'X', 'С': 'C', 'М': 'V', 'И': 'B', 'Т': 'N', 'Ь': 'M', 'Б': ',', 'Ю': '.',
}

EN_TO_RU_KEY_MAP: Dict[str, str] = {v: k for k, v in RU_TO_EN_KEY_MAP.items()}

# Соответствие кодов виртуальных клавиш Windows (независимо от раскладки)
_VK_TO_EN_KEY: Dict[int, str] = {
    **{code: chr(code) for code in range(ord('A'), ord('Z') + 1)},
    **{code: chr(code) for code in range(ord('0'), ord('9') + 1)},
    0xDB: '[',
    0xDD: ']',
    0xBA: ';',
    0xDE: "'",
    0xBC: ',',
    0xBE: '.',
    0xBF: '/',
    0xBB: '=',
    0xBD: '-',
}

# Системные и интерфейсные клавиши/комбинации, запрещённые для пользовательского биндинга
RESERVED_SHORTCUTS: Dict[str, str] = {
    "W": "Переход к предыдущему объекту",
    "S": "Переход к следующему объекту",
    "A": "Предыдущее фото объекта",
    "D": "Следующее фото объекта",
    "UP": "Переход к предыдущему объекту",
    "DOWN": "Переход к следующему объекту",
    "LEFT": "Предыдущее фото объекта",
    "RIGHT": "Следующее фото объекта",
    "PAGEUP": "Быстрый переход на 10 объектов назад",
    "PAGEDOWN": "Быстрый переход на 10 объектов вперёд",
    "HOME": "Переход к первому объекту",
    "END": "Переход к последнему объекту",
    "E": "Включение / выключение ластика облака точек",
    "[": "Уменьшение кисти ластика / размера точек",
    "]": "Увеличение кисти ластика / размера точек",
    "F1": "Открыть подробное руководство пользователя",
    "F2": "Редактировать текущую ячейку таблицы",
    "F10": "Переключение темы оформления (Светлая / Тёмная)",
    "CTRL+O": "Открыть папку проекта",
    "CTRL+S": "Сохранить изменения проекта",
    "CTRL+F": "Перейти к строке поиска",
    "CTRL+M": "Открыть или скрыть окно мини-карты",
    "CTRL+Z": "Отменить действие ластика облака точек",
    "CTRL+Y": "Повторить действие ластика облака точек",
    "CTRL+SHIFT+Z": "Повторить действие ластика облака точек",
    "ALT+SHIFT+BACKSPACE": "Системное сочетание повтора",
    "ALT+F4": "Выход из программы",
    "CTRL+C": "Копирование текста",
    "CTRL+V": "Вставка текста",
    "CTRL+X": "Вырезание текста",
    "CTRL+A": "Выделение текста",
    "RETURN": "Подтверждение / переход к вводу породы",
    "ENTER": "Подтверждение / переход к вводу породы",
    "SHIFT+RETURN": "Быстрый переход к вводу диаметра",
    "SHIFT+ENTER": "Быстрый переход к вводу диаметра",
    "CTRL+RETURN": "Быстрый переход к выбору состояния",
    "CTRL+ENTER": "Быстрый переход к выбору состояния",
    "ESCAPE": "Отмена / возврат к таблице",
    "ESC": "Отмена / возврат к таблице",
    "TAB": "Переключение поля ввода",
    "BACKTAB": "Обратное переключение поля ввода",
    "SPACE": "Навигация / пробел",
    "BACKSPACE": "Удаление символа",
    "DELETE": "Удаление текста",
    "DEL": "Удаление текста",
}

BINDABLE_FIELDS: Dict[str, str] = {
    "Species": "Порода (вид)",
    "Status": "Состояние",
    "LifeForm": "Жизненная форма",
    "Class": "Раздел / папка (перенос)",
    "Habitus": "Габитус",
    "Crown_Defects": "Дефекты кроны",
    "Stem_Defects": "Дефекты ствола",
    "Comment": "Примечание",
}


def normalize_key_sequence(key_seq: str) -> str:
    """
    Приводит комбинацию клавиш к каноническому портативному виду (например 'Ctrl+1', 'W', 'Alt+B'),
    автоматически конвертируя русские символы раскладки ЙЦУКЕН в соответствующие латинские клавиши.
    """
    raw = str(key_seq or "").strip()
    if not raw:
        return ""
    if raw == "+":
        tokens = ["+"]
    elif raw.endswith("++"):
        head = raw[:-2]
        tokens = [t.strip() for t in head.split("+") if t.strip()] + ["+"]
    else:
        tokens = [t.strip() for t in raw.split("+") if t.strip()]
    mapped_tokens: List[str] = []
    for tok in tokens:
        up = tok.upper()
        if len(up) == 1 and up in RU_TO_EN_KEY_MAP:
            mapped_tokens.append(RU_TO_EN_KEY_MAP[up])
        else:
            mapped_tokens.append(tok)
    candidate = "+".join(mapped_tokens)
    seq = QtGui.QKeySequence(candidate)
    if seq.isEmpty():
        return ""
    return seq.toString(QtGui.QKeySequence.SequenceFormat.PortableText)


def is_key_sequence_reserved(key_seq: str) -> Tuple[bool, str]:
    """Проверяет, занята ли комбинация клавиш системными функциями или горячими клавишами UI."""
    norm = normalize_key_sequence(key_seq)
    if not norm:
        return True, "Пустая или некорректная комбинация клавиш"
    reason = RESERVED_SHORTCUTS.get(norm.upper())
    if reason:
        return True, reason
    return False, ""


class KeySequenceCaptureEdit(QtWidgets.QLineEdit):
    """Поле захвата клавиши или сочетания клавиш (например 1, Q, Alt+1, Ctrl+2) нажатием на клавиатуре."""
    keyCaptured = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setPlaceholderText("Нажмите клавишу или сочетание (например: 1, Alt+1, Ctrl+2)...")
        self.setClearButtonEnabled(True)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        key = event.key()
        if key in (
            QtCore.Qt.Key.Key_Control,
            QtCore.Qt.Key.Key_Shift,
            QtCore.Qt.Key.Key_Alt,
            QtCore.Qt.Key.Key_Meta,
            QtCore.Qt.Key.Key_unknown,
        ):
            event.accept()
            return

        if key in (QtCore.Qt.Key.Key_Backspace, QtCore.Qt.Key.Key_Delete) and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier:
            self.clear()
            self.keyCaptured.emit("")
            event.accept()
            return

        mods = event.modifiers() & (
            QtCore.Qt.KeyboardModifier.ControlModifier
            | QtCore.Qt.KeyboardModifier.AltModifier
            | QtCore.Qt.KeyboardModifier.ShiftModifier
            | QtCore.Qt.KeyboardModifier.MetaModifier
        )
        # Если нажата русская буква без или с модификаторами — приводим к физической латинской клавише
        text_ch = (event.text() or "").strip()
        if len(text_ch) == 1 and text_ch.upper() in RU_TO_EN_KEY_MAP:
            base = RU_TO_EN_KEY_MAP[text_ch.upper()]
            mod_parts: List[str] = []
            if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
                mod_parts.append("Ctrl")
            if mods & QtCore.Qt.KeyboardModifier.AltModifier:
                mod_parts.append("Alt")
            if mods & QtCore.Qt.KeyboardModifier.ShiftModifier and base.isalpha():
                mod_parts.append("Shift")
            raw_seq = "+".join(mod_parts + [base])
        else:
            comb = QtCore.QKeyCombination(mods, QtCore.Qt.Key(key))
            raw_seq = QtGui.QKeySequence(comb).toString(QtGui.QKeySequence.SequenceFormat.PortableText)

        norm = normalize_key_sequence(raw_seq)
        self.setText(norm)
        self.keyCaptured.emit(norm)
        event.accept()


class KeyBindingsDialog(QtWidgets.QDialog):
    """
    Диалоговое окно настройки пользовательских горячих клавиш
    для быстрого присвоения пород, состояний, жизненных форм, дефектов и переноса по разделам.
    """
    def __init__(self, main_window: "VisionMainWindow", parent=None):
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.setWindowTitle("Назначение клавиш — быстрое заполнение пород и свойств")
        self.resize(780, 540)
        self._init_ui()
        self._refresh_table()
        self._on_field_changed()

    def _init_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(10)

        info_box = QtWidgets.QLabel(
            "<b>Как работает назначение клавиш:</b> привяжите свободную клавишу или сочетание (например <code>1</code>, <code>2</code>, "
            "<code>Ctrl+1</code>, <code>Alt+1</code>, <code>F2..F9</code>) к любому значению породы, состояния или другого поля.<br>"
            "При просмотре объекта достаточно нажать заданную клавишу (вне поля ввода текста) — значение подставится мгновенно.<br>"
            "<i>Служебные клавиши программы (<code>W, A, S, D, E, [, ], F1, F10, Ctrl+S, Ctrl+O, Ctrl+Z, Ctrl+Y</code> и стрелки) защищены от перезаписи.</i>"
        )
        is_dark = getattr(self.main_window, "is_dark_theme", True)
        border_col = "#3d405b" if is_dark else "#ced4da"
        info_box.setWordWrap(True)
        info_box.setStyleSheet(f"padding: 6px 8px; border: 1px solid {border_col}; border-radius: 4px;")
        layout.addWidget(info_box)

        form_group = QtWidgets.QGroupBox("Добавить новое назначение клавиши")
        form_layout = QtWidgets.QGridLayout(form_group)

        form_layout.addWidget(QtWidgets.QLabel("Категория:"), 0, 0)
        self.combo_field = QtWidgets.QComboBox()
        for f_key, f_label in BINDABLE_FIELDS.items():
            self.combo_field.addItem(f_label, f_key)
        self.combo_field.currentIndexChanged.connect(self._on_field_changed)
        form_layout.addWidget(self.combo_field, 0, 1)

        form_layout.addWidget(QtWidgets.QLabel("Значение:"), 0, 2)
        self.value_dropdown = EditableDropdown()
        self.value_dropdown.setMinimumWidth(230)
        form_layout.addWidget(self.value_dropdown, 0, 3)

        form_layout.addWidget(QtWidgets.QLabel("Клавиша:"), 1, 0)
        self.key_edit = KeySequenceCaptureEdit()
        self.key_edit.keyCaptured.connect(self._on_key_captured)
        self.key_edit.textChanged.connect(self._on_key_captured)
        form_layout.addWidget(self.key_edit, 1, 1)

        self.lbl_key_status = QtWidgets.QLabel("Нажмите клавишу в поле слева")
        self.lbl_key_status.setStyleSheet("color: #8d99ae; font-size: 11px;")
        form_layout.addWidget(self.lbl_key_status, 1, 2, 1, 2)

        layout.addWidget(form_group)

        btn_row = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton("Добавить назначение")
        self.btn_add.setAutoDefault(False)
        self.btn_add.setDefault(False)
        self.btn_add.setStyleSheet("background-color: #2b7a4b; color: #fff; font-weight: bold;")
        self.btn_add.clicked.connect(self._on_add_clicked)
        btn_row.addWidget(self.btn_add)

        self.btn_remove = QtWidgets.QPushButton("Удалить выбранное")
        self.btn_remove.setAutoDefault(False)
        self.btn_remove.setDefault(False)
        self.btn_remove.clicked.connect(self._on_remove_clicked)
        btn_row.addWidget(self.btn_remove)

        self.btn_clear = QtWidgets.QPushButton("Очистить все")
        self.btn_clear.setAutoDefault(False)
        self.btn_clear.setDefault(False)
        self.btn_clear.clicked.connect(self._on_clear_clicked)
        btn_row.addWidget(self.btn_clear)

        self.btn_presets = QtWidgets.QPushButton("Заранее заданные настройки (1–5)")
        self.btn_presets.setAutoDefault(False)
        self.btn_presets.setDefault(False)
        self.btn_presets.setToolTip("Быстро привязать клавиши 1–5 к заранее заданным настройкам частых пород: Берёза, Сосна, Ель, Клён, Липа")
        self.btn_presets.clicked.connect(self._on_presets_clicked)
        btn_row.addWidget(self.btn_presets)

        btn_row.addStretch()

        self.btn_help = QtWidgets.QPushButton("Справка")
        self.btn_help.setAutoDefault(False)
        self.btn_help.setDefault(False)
        self.btn_help.clicked.connect(lambda _c=False: self.main_window.action_open_user_guide("sec10"))
        btn_row.addWidget(self.btn_help)

        layout.addLayout(btn_row)

        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Клавиша", "Категория", "Значение"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(1, 210)
        self.table.cellClicked.connect(self._on_table_row_clicked)
        layout.addWidget(self.table)

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addStretch()
        self.btn_close = QtWidgets.QPushButton("Закрыть")
        self.btn_close.setAutoDefault(False)
        self.btn_close.setDefault(False)
        self.btn_close.clicked.connect(self.accept)
        bottom_row.addWidget(self.btn_close)
        layout.addLayout(bottom_row)

    def _on_field_changed(self):
        field = self.combo_field.currentData()
        choices = load_dropdown_choices(project_dir=getattr(self.main_window, "current_project_dir", None))
        items_map = {
            "Species": choices.get("species", COMMON_SPECIES),
            "Status": choices.get("status", STATUS_CHOICES),
            "LifeForm": choices.get("life_forms", LIFE_FORMS),
            "Class": [f"{code} — {cfg['name']}" for code, cfg in CLASS_CONFIG.items()],
            "Habitus": choices.get("habitus", HABITUS_CHOICES),
            "Crown_Defects": choices.get("crown_defects", CROWN_DEFECTS_CHOICES),
            "Stem_Defects": choices.get("stem_defects", STEM_DEFECTS_CHOICES),
            "Comment": [],
        }
        self.value_dropdown.set_items(items_map.get(field, []))
        self.value_dropdown.setText("")

    def _on_table_row_clicked(self, row: int, _col: int):
        if 0 <= row < len(self.main_window.custom_bindings):
            b = self.main_window.custom_bindings[row]
            idx_f = self.combo_field.findData(b.get("field", ""))
            if idx_f >= 0:
                self.combo_field.setCurrentIndex(idx_f)
            val = b.get("value", "")
            if b.get("field") == "Class" and val in CLASS_CONFIG:
                val = f"{val} — {CLASS_CONFIG[val]['name']}"
            self.value_dropdown.setText(val)

    def _on_key_captured(self, key_str: str):
        is_dark = getattr(self.main_window, "is_dark_theme", True)
        norm = normalize_key_sequence(key_str)
        if not norm:
            self.lbl_key_status.setText("Нажмите клавишу в поле слева")
            self.lbl_key_status.setStyleSheet(
                f"color: {'#8d99ae' if is_dark else '#6c757d'}; font-size: 11px;"
            )
            return
        reserved, reason = is_key_sequence_reserved(norm)
        if reserved:
            self.lbl_key_status.setText(f"Запрещено ({norm}): {reason}")
            self.lbl_key_status.setStyleSheet(
                f"color: {'#ff6b6b' if is_dark else '#c92a2a'}; font-weight: bold; font-size: 11px;"
            )
            return
        existing = self.main_window.find_custom_binding(norm)
        if existing:
            f_label = BINDABLE_FIELDS.get(existing["field"], existing["field"])
            self.lbl_key_status.setText(f"Уже занято ({norm}): {f_label} = {existing['value']}")
            self.lbl_key_status.setStyleSheet(
                f"color: {'#ffd166' if is_dark else '#b07d00'}; font-weight: bold; font-size: 11px;"
            )
            return
        self.lbl_key_status.setText(f"Свободно: {norm}")
        self.lbl_key_status.setStyleSheet(
            f"color: {'#52b788' if is_dark else '#2b7a4b'}; font-weight: bold; font-size: 11px;"
        )

    def _refresh_table(self):
        self.table.setRowCount(0)
        for row_idx, b in enumerate(self.main_window.custom_bindings):
            self.table.insertRow(row_idx)
            self.table.setItem(row_idx, 0, QtWidgets.QTableWidgetItem(b["key"]))
            self.table.setItem(row_idx, 1, QtWidgets.QTableWidgetItem(BINDABLE_FIELDS.get(b["field"], b["field"])))
            self.table.setItem(row_idx, 2, QtWidgets.QTableWidgetItem(b["value"]))

    def _on_add_clicked(self):
        key_seq = self.key_edit.text().strip()
        field = self.combo_field.currentData()
        value = self.value_dropdown.canonical_text().strip()
        if field == "Class" and "—" in value:
            value = value.split("—", 1)[0].strip()
        ok, msg = self.main_window.add_custom_binding(key_seq, field, value, show_warning=True)
        if ok:
            self.key_edit.clear()
            self._refresh_table()

    def _on_remove_clicked(self):
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item and self.main_window.remove_custom_binding(item.text()):
            self._refresh_table()
            self._on_key_captured(self.key_edit.text())

    def _on_clear_clicked(self):
        self.main_window.clear_custom_bindings()
        self._refresh_table()
        self._on_key_captured(self.key_edit.text())

    def _on_presets_clicked(self):
        presets = [
            ("1", "Species", "Берёза"),
            ("2", "Species", "Сосна"),
            ("3", "Species", "Ель"),
            ("4", "Species", "Клён"),
            ("5", "Species", "Липа"),
        ]
        added = 0
        for k, fld, val in presets:
            ok, _ = self.main_window.add_custom_binding(k, fld, val, show_warning=False)
            if ok:
                added += 1
        self._refresh_table()
        QtWidgets.QMessageBox.information(
            self,
            "Заранее заданные настройки применены",
            f"Добавлено назначений: {added}.\nКлавиши 1–5 теперь назначают породы: Берёза, Сосна, Ель, Клён, Липа.",
        )


class UserGuideDialog(QtWidgets.QDialog):
    """
    Подробное встроенное руководство пользователя по всем возможностям программы:
    структура проекта, навигация, работа с таблицей и карточкой свойств, трёхмерное облако точек,
    срезы, замеры диаметра и габаритов, ластик очистки шума, фото и наложение масок,
    назначение клавиш и автосохранение.
    """
    def __init__(self, parent=None, is_dark: bool = True):
        super().__init__(parent)
        self.is_dark = bool(is_dark)
        self.setWindowTitle("Подробное руководство пользователя")
        self.resize(1040, 720)
        self._init_ui()
        self._apply_theme()

    def _chapters(self):
        return [
            ("sec1", "1. Назначение и структура проекта", """
                <h2 id="sec1">1. Назначение и структура проекта</h2>
                <p>Программа <b>Vision</b> предназначена для визуального контроля, исправления ошибок разметки,
                очистки трёхмерных облаков точек и заполнения таксационных и общих свойств объектов после
                лазерного сканирования и фотосъёмки.</p>
                <h3>Поддерживаемые разделы и папки объектов</h3>
                <p>Каждый объект проекта относится к одному из 8 разделов (папок с буквенным обозначением в имени файла):</p>
                <ul>
                    <li><b>Деревья (<code>t/</code>)</b> — файлы вида <code>t_0001.las</code></li>
                    <li><b>Кустарники (<code>b/</code>)</b> — файлы вида <code>b_0001.las</code></li>
                    <li><b>Антропогенные объекты (<code>a/</code>)</b> — файлы вида <code>a_0001.las</code></li>
                    <li><b>Газоны (<code>g/</code>)</b> — файлы вида <code>g_0001.las</code></li>
                    <li><b>Цветники (<code>f/</code>)</b> — файлы вида <code>f_0001.las</code></li>
                    <li><b>Растительные массивы (<code>m/</code>)</b> — файлы вида <code>m_0001.las</code></li>
                    <li><b>Живые изгороди (<code>h/</code>)</b> — файлы вида <code>h_0001.las</code></li>
                    <li><b>Вертикальное озеленение (<code>v/</code>)</b> — файлы вида <code>v_0001.las</code></li>
                </ul>
                <h3>Состав файлов проекта</h3>
                <ul>
                    <li><b>Облака точек</b>: форматы <code>.las</code> и сжатый <code>.laz</code> в подпапках разделов.</li>
                    <li><b>Фотографии</b>: хранятся в папке <code>photos/</code> (или подпапках по разделам) и автоматически привязываются к объекту по имени файла или по столбцу таблицы.</li>
                    <li><b>Таблицы данных</b>: программа синхронно работает с таблицами в форматах <code>CSV</code>, <code>Excel (.xlsx)</code> и <code>GeoPackage (.gpkg)</code> с сохранением исходной пространственной геометрии и системы координат.</li>
                    <li><b>Привязка камеры</b>: файл калибровки и позиций камеры (<code>camera_meta.json</code>) используется для проецирования облака точек поверх фотографии.</li>
                    <li><b>Справочники выбора</b>: файл <code>dropdown_choices.json</code> задаёт выпадающие списки пород, состояний, габитуса и дефектов.</li>
                </ul>
                <p><i>Защита данных и резервное копирование:</i> при открытии проекта программа автоматически заполняет только пустые значения высоты, площади кроны и координат по облакам точек (не перезаписывая уже введённые данные), а перед перезаписью таблиц и облаков создаёт резервные копии с расширением <code>.bak</code> и выполняет запись безопасно через временный файл.</p>
            """),
            ("sec2", "2. Главное окно, меню и панели", """
                <h2 id="sec2">2. Главное окно, меню и панели</h2>
                <h3>Верхняя строка меню</h3>
                <ul>
                    <li><b>Файл</b>: открытие папки проекта (<code>Ctrl+O</code>), список <i>Недавние проекты</i>, сохранение изменений (<code>Ctrl+S</code>), <i>Проверить целостность проекта...</i>, <i>Полная перенумерация проекта</i>, <i>Настройка назначения клавиш</i>, работа с файлом справочников (<i>Открыть</i> и <i>Перезагрузить без перезапуска</i>), выход (<code>Alt+F4</code>).</li>
                    <li><b>Вид</b>: включение и скрытие панелей <i>Трёхмерное облако точек</i> и <i>Фотография объекта</i>, открытие или скрытие окна мини-карты (<code>Ctrl+M</code>), <i>Восстановить исходное расположение окон</i>, переключение темы <i>Светлая / Тёмная тема</i> (<code>F10</code>).</li>
                    <li><b>Справка</b>: открытие данного руководства пользователя (<code>F1</code>), ручная проверка обновлений и переключатель автоматической проверки при запуске, сведения <i>О программе</i>.</li>
                    <li><b>Правый верхний угол</b>: постоянный быстрый доступ к флажку <b>«Автосохранение»</b>, кнопке <b>«Назначение клавиш»</b> и кнопке <b>«Справка (F1)»</b>.</li>
                </ul>
                <h3>Основная панель инструментов и строка состояния</h3>
                <ul>
                    <li><b>Открыть папку</b> и <b>Сохранить (Ctrl+S)</b> — загрузка проекта и запись всех изменений в таблицы и очищенные облака точек.</li>
                    <li><b>Пред. (W)</b>, счётчик положения и <b>След. (S)</b> — переход по отфильтрованному списку объектов.</li>
                    <li><b>Поиск</b> и <b>Фильтр</b> — мгновенный поиск по тексту и отбор по разделу проекта или по наличию проблем (<i>Только с проблемами</i>).</li>
                    <li><b>Перенумеровать</b> — сквозное упорядочивание имён файлов и строк таблицы без пропусков.</li>
                    <li><b>Проверка</b> — запуск подробной проверки целостности проекта.</li>
                    <li><b>Карта</b> — открытие или переключение отдельного окна мини-карты (подложки OSM / OTM и точечные объекты из GeoPackage).</li>
                    <li><b>Нижняя строка состояния</b>: слева отображаются подсказки и результаты выполненных операций, справа — сводка открытого проекта и число объектов.</li>
                </ul>
                <h3>Несколько мониторов и запоминание интерфейса</h3>
                <ul>
                    <li>Окна <b>«Трёхмерное облако точек»</b> и <b>«Фотография объекта»</b> можно открепить кнопкой <b>«Открепить»</b>, перенести на второй экран или развернуть. Кнопка <b>«Закрепить»</b> или пункт меню <i>Вид → Восстановить исходное расположение окон</i> возвращает исходную компоновку.</li>
                    <li>Программа запоминает положение и размеры окон, ширину столбцов таблицы, текущую тему и настройки трёхмерного просмотра между запусками.</li>
                </ul>
            """),
            ("sec3", "3. Таблица, поиск и карточка свойств", """
                <h2 id="sec3">3. Таблица объектов, поиск и карточка свойств</h2>
                <p>Таблица в нижней левой части и <b>«Карточка свойств объекта»</b> справа всегда синхронизированы: изменение в карточке сразу обновляет строку таблицы, и наоборот.</p>
                <h3>Цветовая индикация состояния</h3>
                <p>Строки и столбец «Состояние» подсвечиваются цветом: <i>Хорошее</i> — зелёным, <i>Удовлетворительное</i> — жёлтым, <i>Неудовлетворительное</i> — оранжевым, <i>Аварийное</i> и <i>Сухостой</i> — красным.</p>
                <h3>Поля карточки свойств объекта</h3>
                <ul>
                    <li><b>Файл</b> — текущее имя объекта (например, <code>t_0012.las</code>).</li>
                    <li><b>Раздел / тип</b> — единый выбор раздела папки и базового типа объекта (Деревья, Кустарники, Антропоген и др.) плюс кнопка быстрого переключения (<b>«В кусты (b)»</b> / <b>«В деревья (t)»</b>). При этом пользовательские уточнения в столбце таблицы <code>LifeForm</code> сохраняются.</li>
                    <li><b>Порода (вид)</b> — алфавитный справочник (~200 наименований, включая родовые названия: <i>Берёза</i>, <i>Сосна</i>, <i>Ель</i>, <i>Липа</i>, <i>Клён</i> и др.) с умным автодополнением.</li>
                    <li><b>Диаметр ствола (на 1.3 м)</b> — значение в см; также заполняется из инструментов замера в облаке точек.</li>
                    <li><b>Высота растения (м)</b> и <b>Площадь кроны (м²)</b> — могут правиться вручную или пересчитываться по облаку точек кнопкой обновления рядом со значением площади кроны.</li>
                    <li><b>Состояние</b>, <b>Габитус</b>, <b>Дефекты кроны</b>, <b>Дефекты ствола</b>, <b>Примечание</b> — выпадающие списки с поддержкой свободного ввода и текстовое поле примечания.</li>
                </ul>
                <h3>Правила поиска и автодополнения</h3>
                <ul>
                    <li>Поиск в строке <b>«Поиск»</b> (<code>Ctrl+F</code> / <code>Ctrl+А</code>) ищет без учёта регистра одновременно по имени файла, породе, жизненной форме, состоянию и примечанию совместно с выбранным фильтром раздела.</li>
                    <li>Автодополнение в полях со списком ищет строго <b>по началу слова</b>, при этом буквы <b>«е» и «ё» считаются равнозначными</b> (ввод <code>бере</code> сразу предложит <code>Берёза</code>).</li>
                    <li>Клавишами <b>↑ / ↓</b> выбирается нужный вариант из выпадающего списка, <b>Enter</b> подтверждает ввод, а <b>Backspace / Ctrl+Backspace / Esc</b> позволяют быстро исправить или отменить ввод.</li>
                    <li>Пользовательские списки вариантов можно изменять в <code>dropdown_choices.json</code> через меню <i>Файл → Открыть файл справочников выбора</i> и сразу применять без перезапуска пунктом <i>Перезагрузить справочники из файла</i>.</li>
                </ul>
            """),
            ("sec4", "4. Управление с клавиатуры без мыши", """
                <h2 id="sec4">4. Быстрая работа с клавиатуры (почти без мыши)</h2>
                <p>Интерфейс спроектирован так, чтобы основной поток разметки можно было выполнять последовательно с клавиатуры:</p>
                <ol>
                    <li>После подтверждения (<b>Enter</b>) или отмены (<b>Esc</b>) в поле поиска, породы, габитуса, дефектов или числовом поле фокус автоматически возвращается к навигации по таблице.</li>
                    <li>Из режима просмотра таблицы нажмите <b>Enter</b>, чтобы сразу перейти к вводу породы; введите первые буквы (например, <code>сос</code>), при необходимости выберите вариант стрелками и нажмите <b>Enter</b> — значение запишется, а фокус вернётся на строку таблицы.</li>
                    <li>Чтобы перейти к следующему объекту, сразу нажмите <b>S</b> (или <b>Ы</b> в русской раскладке, либо <b>↓</b>).</li>
                </ol>
                <h3>Ключевые сочетания редактирования и навигации</h3>
                <ul>
                    <li><b>W / ↑ / Ц</b> и <b>S / ↓ / Ы</b> — переход к предыдущему / следующему объекту.</li>
                    <li><b>PageUp / PageDown</b> — шаг на 10 объектов назад / вперёд; <b>Home / End</b> — в начало или конец списка.</li>
                    <li><b>A / ← / Ф</b> и <b>D / → / В</b> — переключение на предыдущую / следующую фотографию текущего объекта.</li>
                    <li><b>Enter</b> (в режиме навигации) — открыть ввод <b>Породы</b>.</li>
                    <li><b>Shift + Enter</b> — быстро перейти к вводу <b>Диаметра ствола</b>.</li>
                    <li><b>Ctrl + Enter</b> — быстро перейти к выбору <b>Состояния</b>.</li>
                    <li><b>Tab / Shift + Tab</b> — переход между полями карточки свойств.</li>
                    <li><b>F2</b> — редактировать текущую выбранную ячейку прямо в таблице.</li>
                    <li><b>Esc</b> — закрыть выпадающий список, отменить редактирование или выключить активный инструмент и вернуть фокус в таблицу.</li>
                    <li>Для всех буквенных горячих клавиш автоматически поддерживается русская раскладка клавиатуры (<code>Ц, Ы, Ф, В, У, Х, Ъ, Я, Н, А</code>).</li>
                </ul>
            """),
            ("sec5", "5. Перенос разделов и перенумерация", """
                <h2 id="sec5">5. Перенос объектов между разделами и перенумерация</h2>
                <h3>Как перенести объект в другой раздел</h3>
                <ul>
                    <li><b>Через карточку свойств</b>: выберите целевой раздел в списке <b>«Раздел / тип»</b> или нажмите кнопку быстрого переноса рядом с ним (<b>«В кусты (b)»</b> / <b>«В деревья (t)»</b>).</li>
                    <li><b>Через таблицу</b>: нажмите правой кнопкой мыши по строке объекта и выберите целевой раздел в контекстном меню.</li>
                    <li><b>Через назначение клавиш</b>: привяжите свободную клавишу к действию переноса в другой раздел для разметки в одно нажатие.</li>
                </ul>
                <h3>Что происходит автоматически при переносе</h3>
                <ul>
                    <li>Файлы облака точек (<code>.las/.laz</code>) и фотографии объекта перемещаются в целевую папку с новым порядковым номером.</li>
                    <li>Обновляются пути в файле привязки камеры <code>camera_meta.json</code>, таблицах проекта и поле <code>LifeForm</code>.</li>
                    <li>Выполняется сквозная перенумерация оставшихся и целевых файлов без пропусков, а выделение таблицы автоматически остаётся на вашей рабочей строке.</li>
                </ul>
                <h3>Полная перенумерация проекта</h3>
                <p>Кнопка <b>«Перенумеровать»</b> на панели инструментов (или меню <i>Файл → Полная перенумерация проекта</i>) проверяет и выравнивает порядковые номера всех файлов проекта в <code>t/</code>, <code>b/</code>, <code>a/</code> и других разделах по порядку, сохраняя существующие резервные копии <code>.las.bak</code> и синхронизируя таблицы.</p>
            """),
            ("sec6", "6. 3D облако точек: просмотр и ракурсы", """
                <h2 id="sec6">6. Просмотр трёхмерного облака точек</h2>
                <ul>
                    <li><b>Управление камерой мышью</b>: левая кнопка мыши — свободное вращение вокруг объекта; правая или средняя кнопка — смещение сцены; колесо мыши — плавное приближение и отдаление.</li>
                    <li><b>Режимы раскраски</b>: список <b>«Цвет»</b> переключает отображение — <i>По высоте (Z)</i>, <i>По интенсивности</i>, <i>Естественные цвета</i> (если RGB есть в файле) или <i>Однотонный</i>.</li>
                    <li><b>Размер точек</b>: числовое поле <b>«Точки»</b> (от 1 до 25 пикс.) или клавиши <b>[</b> / <b>]</b> (в русской раскладке <b>Х / Ъ</b>), когда инструмент ластика выключен.</li>
                    <li><b>Быстрые ракурсы</b>: <b>«Объём»</b> (изометрия), <b>«Сверху»</b> (вид сверху на крону/ствол), <b>«Спереди»</b> (максимально вписывает объект по высоте окна), <b>«Сбоку»</b> (профиль сбоку).</li>
                    <li><b>Координатная подложка</b>: включите флажок <b>«Подложка»</b> для отображения измерительной сетки. После включения справа сразу появляется список <b>«Сечение»</b> для выбора шага деления (<i>5 см, 10 см, 20 см, 50 см, 1 м</i>).</li>
                    <li><b>Открепление окна</b>: кнопка <b>«Открепить»</b> выносит трёхмерное окно на отдельный экран; кнопка <b>«Закрепить»</b> возвращает его обратно.</li>
                </ul>
            """),
            ("sec7", "7. Срезы, замер диаметра и габаритов", """
                <h2 id="sec7">7. Срезы облака точек и замер диаметра и габаритов</h2>
                <h3>Инструмент срезов</h3>
                <ul>
                    <li>Список <b>«Срез»</b> переключает режим: <i>Всё облако</i>, <i>Горизонт. (Z)</i> (поперечное сечение ствола на заданной высоте), <i>Профиль (XZ)</i> и <i>Профиль (YZ)</i>.</li>
                    <li>Положение среза регулируется ползунком или точным числовым полем в метрах; толщина слоя выбирается в списке толщины от <b>5 см</b> до <b>50 см</b>.</li>
                    <li>Кнопка <b>«1.3 м (ствол)»</b> мгновенно устанавливает горизонтальный срез на стандартную таксационную высоту замера диаметра ствола (1,30 м от основания; для низких объектов безопасно ограничивается верхней точкой). В вертикальных срезах кнопка сбрасывает плоскость к центру <code>0.00 м</code>.</li>
                    <li>Кнопка <b>«На срез»</b> ориентирует камеру строго перпендикулярно текущей плоскости среза.</li>
                </ul>
                <h3>Автоподбор диаметра, ручная линейка и расчёт габаритов</h3>
                <ul>
                    <li><b>«Подобрать D»</b> — автоматически включает горизонтальный срез, отсеивает шум/ветви и вписывает окружность в ствол, отображая вычисленный диаметр в сантиметрах прямо на панели.</li>
                    <li><b>«Линейка»</b> — ручное измерение расстояния между двумя точками: включите кнопку, укажите левой кнопкой мыши первую точку, а второй левый или правый щелчок зафиксирует отрезок. Повторное нажатие правой кнопкой мыши сбрасывает замер.</li>
                    <li><b>«В таблицу»</b> — записывает измеренный диаметр в сантиметрах в поле карточки свойств и таблицу объектов.</li>
                    <li><b>Пересчёт высоты и площади кроны</b>: кнопка обновления рядом с полем <b>«Площадь кроны»</b> в карточке свойств вычисляет высоту растения и площадь проекции кроны по актуальному файлу <code>.las/.laz</code>, не затрагивая внешние географические координаты.</li>
                </ul>
            """),
            ("sec8", "8. Очистка облака ластиком и откат правок", """
                <h2 id="sec8">8. Очистка облака точек ластиком и откат правок</h2>
                <ul>
                    <li><b>Включение ластика</b>: нажмите кнопку <b>«Ластик»</b> на панели среза или клавишу <b>E</b> (в русской раскладке <b>У</b>). Зажмите левую кнопку мыши и проведите кистью по лишним точкам (посторонние ветви, земля, шумы). Ластик работает как на полном облаке, так и на активном срезе.</li>
                    <li><b>Панель ластика</b> (появляется при включении инструмента или наличии правок/резервной копии):
                        <ul>
                            <li><b>Кисть</b> — точный радиус кисти в метрах (от <code>0.02 м</code> до <code>2.00 м</code>); также плавно меняется клавишами <b>[ / Х</b> и <b>] / Ъ</b>.</li>
                            <li><b>Насквозь</b> — если флажок включён, удаляются все точки под курсором по глубине луча; если выключен — стираются только ближайшие к камере видимые точки.</li>
                        </ul>
                    </li>
                    <li><b>Управление правками и откатом</b>:
                        <ul>
                            <li><b>«Отменить»</b> (<code>Ctrl+Z</code> / <code>Ctrl+Я</code>) — отменяет последний мазок ластика шаг за шагом.</li>
                            <li><b>«Повторить»</b> (<code>Ctrl+Y</code> / <code>Ctrl+Shift+Z</code> / <code>Ctrl+Н</code>) — возвращает отменённое стирание.</li>
                            <li><b>«Сбросить правки»</b> — сбрасывает все текущие несохранённые удаления ластика до состояния открытого файла (активна, когда в облаке есть стёртые точки).</li>
                            <li><b>«Вернуть исходное»</b> — восстанавливает на диск исходный неочищенный файл из резервной копии <code>.las.bak</code> и автоматически пересчитывает высоту и площадь кроны (активна при наличии файла <code>.bak</code>).</li>
                        </ul>
                    </li>
                    <li><b>Сохранение</b>: кнопка <b>«Сохранить облако»</b> записывает очищенное облако на диск с созданием резервной копии <code>.las.bak</code> (при первом сохранении). Если вы переходите к другому объекту без нажатия кнопки сохранения, правки очищенного облака сохраняются автоматически, а показатели высоты и кроны синхронизируются с таблицей.</li>
                </ul>
            """),
            ("sec9", "9. Фотографии и наложение маски", """
                <h2 id="sec9">9. Просмотр фотографий и наложение маски облака</h2>
                <ul>
                    <li><b>Переключение снимков одного объекта</b>: кнопки <b>← / →</b> на панели фотографии, клавиши <b>A / D</b> (в русской раскладке <b>Ф / В</b>) или клавиши-стрелки <b>← / →</b>.</li>
                    <li><b>Коррекция ориентации и быстрая загрузка</b>: программа автоматически учитывает ориентацию кадра по встроенным метаданным камеры и кэширует последние просмотренные снимки для плавного перелистывания.</li>
                    <li><b>Масштаб и перемещение</b>: прокрутка колеса мыши плавно приближает или отдаляет область точно под курсором; левая кнопка мыши перетаскивает увеличенное фото; кнопка <b>«В окно»</b> или двойное нажатие по снимку целиком вписывают кадр; кнопка <b>«1:1»</b> отображает исходный масштаб 100%.</li>
                    <li><b>«Наложить маску»</b>: отображает поверх фотографии контур или проекцию точек текущего трёхмерного облака (используя готовые изображения масок в проекте либо автоматическую проекцию по данным <code>camera_meta.json</code>). При активном режиме кнопка подсвечивается как <b>«Маска: ВКЛ»</b>.</li>
                    <li><b>Открепление окна</b>: кнопка <b>«Открепить»</b> выносит окно фотографии на отдельный монитор или в свободное окно; кнопка <b>«Закрепить»</b> возвращает его в главное окно.</li>
                </ul>
            """),
            ("sec10", "10. Назначение клавиш и автосохранение", """
                <h2 id="sec10">10. Назначение клавиш и автосохранение</h2>
                <h3>Пользовательское назначение клавиш</h3>
                <p>Позволяет назначить любую свободную клавишу или сочетание клавиш для мгновенного заполнения свойств текущего объекта в одно нажатие:</p>
                <ul>
                    <li>Откройте настройку через кнопку <b>«Назначение клавиш»</b> в правом верхнем углу окна или через меню <i>Файл → Настройка назначения клавиш</i>.</li>
                    <li>Выберите <b>Поле</b> (<i>Порода (вид)</i>, <i>Состояние</i>, <i>Жизненная форма</i>, <i>Раздел / папка (перенос)</i>, <i>Габитус</i>, <i>Дефекты кроны</i>, <i>Дефекты ствола</i> или <i>Примечание</i>) и введите либо выберите нужное <b>Значение</b>.</li>
                    <li>Нажмите в поле <b>«Клавиша»</b> и нажмите нужную клавишу или сочетание (например, <code>1..9</code>, <code>Q</code>, <code>Alt+1</code>, <code>Ctrl+1</code>, <code>F3..F9</code>), затем нажмите <b>«Добавить назначение»</b>.</li>
                    <li>Кнопка <b>«Заранее заданные настройки (1–5)»</b> быстро добавляет типовой набор для клавиш <code>1–5</code>: <i>Берёза, Сосна, Ель, Клён, Липа</i>.</li>
                    <li>Программа защищает служебные клавиши управления и редактирования (<code>W, A, S, D, E, [, ], F1, F2, F10, Ctrl+S, Ctrl+O, Ctrl+Z, Ctrl+Y, Ctrl+F, Ctrl+M, Enter, Esc, Tab, Пробел</code> и их русские аналоги) от случайной перезаписи.</li>
                    <li>Для применения назначенной клавиши просто нажмите её при просмотре таблицы или окна облака/фото, когда курсор не находится внутри поля ввода текста.</li>
                </ul>
                <h3>Автосохранение и защита несохранённых правок</h3>
                <ul>
                    <li>Флажок <b>«Автосохранение»</b> в правом верхнем углу автоматически сохраняет все правки таблиц и облаков на диск сразу после их внесения (состояние флажка запоминается).</li>
                    <li>При выключенном автосохранении несохранённые правки обозначаются символом <code>*</code> в заголовке окна, а при попытке закрыть программу или открыть другой проект выводится диалог с выбором: <b>«Сохранить»</b>, <b>«Закрыть без сохранения»</b> или <b>«Отмена»</b>.</li>
                </ul>
            """),
            ("sec11", "11. Проверка проекта и окно мини-карты", """
                <h2 id="sec11">11. Проверка целостности проекта и окно мини-карты</h2>
                <h3>Проверка целостности проекта</h3>
                <p>Кнопка <b>«Проверка»</b> на основной панели (или меню <i>Файл → Проверить целостность проекта...</i>) анализирует проект и выявляет несоответствия:</p>
                <ul>
                    <li>отсутствующая или пустая порода, нулевой или незаполненный диаметр ствола у деревьев;</li>
                    <li>отсутствующие файлы облаков <code>.las/.laz</code>, отсутствующие или недоступные фотографии;</li>
                    <li>дубликаты имён файлов <code>FileName</code>, отсутствующие или некорректные координаты, неучтённые файлы в папках проекта, не внесённые в таблицу.</li>
                </ul>
                <p>В окне проверки доступны отбор по важности (<i>Ошибки</i>, <i>Предупреждения</i>, <i>Информация</i>), фильтр по категории, строка поиска, быстрый переход к проблемному объекту двойным нажатием или кнопкой <b>«Перейти к объекту»</b>, а также выгрузка отчёта в файл <b>CSV</b>.</p>
                <h3>Окно мини-карты (OSM / OTM и GeoPackage)</h3>
                <ul>
                    <li>Открывается кнопкой <b>«Карта»</b>, пунктом меню <i>Вид → Окно мини-карты (OSM / OTM)...</i> или клавишей <b>Ctrl+M</b>.</li>
                    <li>Отображает пространственные точки объектов из <code>GeoPackage (.gpkg)</code> поверх выбранной картографической подложки: <b>OpenStreetMap (OSM)</b>, <b>OpenTopoMap (OTM)</b> или автономной схемы без загрузки карт из сети.</li>
                    <li>Поддерживает раскраску точек по состоянию или по разделу объекта, перетаскивание карты левой кнопкой мыши, масштабирование колесом мыши и кнопку выравнивания вида по всем объектам проекта.</li>
                    <li>Работает в двусторонней связи с таблицей: нажатие по маркеру на карте выделяет объект в главной таблице (и загружает его облако/фото), а выбор строки в таблице подсвечивает и центрирует соответствующую точку на мини-карте.</li>
                </ul>
            """),
            ("sec12", "12. Обновления, горячие клавиши и советы", """
                <h2 id="sec12">12. Обновления и сводная таблица горячих клавиш</h2>
                <h3>Обновление программы через встроенный механизм</h3>
                <ul>
                    <li>Через меню <i>Справка → Проверить обновления...</i> (или автоматически при запуске, если включён пункт <i>Проверять обновления при запуске</i>) программа проверяет наличие новой версии на GitHub.</li>
                    <li>При появлении новой версии отображается список изменений, выполняется загрузка установщика (или переносимого архива для версии без установки), проверка контрольной суммы SHA-256 и безопасный запуск обновления.</li>
                </ul>
                <h3>Полная сводная таблица горячих клавиш</h3>
                <table border="1" cellspacing="0" cellpadding="5" width="100%">
                    <tr><th align="left">Клавиша / действие</th><th align="left">Назначение</th></tr>
                    <tr><td><b>W / ↑ / Ц</b></td><td>Предыдущий объект в таблице</td></tr>
                    <tr><td><b>S / ↓ / Ы</b></td><td>Следующий объект в таблице</td></tr>
                    <tr><td><b>PageUp / PageDown</b></td><td>Переход на 10 объектов назад / вперёд</td></tr>
                    <tr><td><b>Home / End</b></td><td>Переход к первому / последнему объекту списка</td></tr>
                    <tr><td><b>A / ← / Ф</b></td><td>Предыдущая фотография текущего объекта</td></tr>
                    <tr><td><b>D / → / В</b></td><td>Следующая фотография текущего объекта</td></tr>
                    <tr><td><b>Enter</b> (в режиме просмотра)</td><td>Перейти к вводу породы (повторный <b>Enter</b> фиксирует ввод и возвращает к навигации)</td></tr>
                    <tr><td><b>Shift + Enter</b> / <b>Ctrl + Enter</b></td><td>Быстрый переход к вводу диаметра ствола / выбору состояния</td></tr>
                    <tr><td><b>Tab / Shift + Tab</b></td><td>Последовательный переход между полями карточки свойств</td></tr>
                    <tr><td><b>F2</b> (в таблице)</td><td>Редактировать выбранную ячейку прямо в таблице</td></tr>
                    <tr><td><b>Esc</b></td><td>Отменить ввод, закрыть список, выключить инструмент и вернуть фокус к таблице</td></tr>
                    <tr><td><b>Ctrl + F</b> (или <b>Ctrl + А</b>)</td><td>Перейти к строке поиска (повторно по <b>Enter</b> / <b>Esc</b> вернуть навигацию)</td></tr>
                    <tr><td><b>E / У</b></td><td>Включить или выключить ластик облака точек</td></tr>
                    <tr><td><b>[ / Х</b> и <b>] / Ъ</b></td><td>Изменить радиус кисти ластика (если включён) или размер точек в 3D</td></tr>
                    <tr><td><b>Ctrl + Z</b> (или <b>Ctrl + Я</b>)</td><td>Отменить последний мазок ластика</td></tr>
                    <tr><td><b>Ctrl + Y</b> / <b>Ctrl + Shift + Z</b> (или <b>Ctrl + Н</b>)</td><td>Повторить отменённый мазок ластика</td></tr>
                    <tr><td><b>Ctrl + S</b></td><td>Сохранить изменения проекта (CSV, Excel, GeoPackage и облака точек)</td></tr>
                    <tr><td><b>Ctrl + O</b></td><td>Открыть другую папку проекта</td></tr>
                    <tr><td><b>Ctrl + M</b></td><td>Открыть или скрыть окно мини-карты (OSM / OTM)</td></tr>
                    <tr><td><b>F1</b></td><td>Открыть подробное руководство пользователя</td></tr>
                    <tr><td><b>F10</b></td><td>Переключить светлую и тёмную тему оформления</td></tr>
                </table>
            """),
        ]

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        search_row = QtWidgets.QHBoxLayout()
        search_row.addWidget(QtWidgets.QLabel("Поиск по справке:"))
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Введите слово (например: ластик, диаметр, срез, проверка, карта, клавиши)...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._find_next)
        search_row.addWidget(self.search_edit)

        self.btn_find = QtWidgets.QPushButton("Найти далее")
        self.btn_find.clicked.connect(self._find_next)
        search_row.addWidget(self.btn_find)
        root.addLayout(search_row)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)

        self.toc_list = QtWidgets.QListWidget()
        self.toc_list.setMinimumWidth(250)
        self.toc_list.setMaximumWidth(310)
        for anchor, title, _html in self._chapters():
            item = QtWidgets.QListWidgetItem(title)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, anchor)
            self.toc_list.addItem(item)
        self.toc_list.setCurrentRow(0)
        self.toc_list.currentRowChanged.connect(self._on_chapter_selected)
        splitter.addWidget(self.toc_list)

        self.browser = QtWidgets.QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        body_parts = "".join(
            f"<div class='section-card'>{html}</div>" for _anchor, _title, html in self._chapters()
        )
        self.browser.setHtml(self._wrap_html(body_parts))
        splitter.addWidget(self.browser)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, 1)

        bottom = QtWidgets.QHBoxLayout()
        bottom.addStretch()
        self.btn_close = QtWidgets.QPushButton("Закрыть")
        self.btn_close.clicked.connect(self.accept)
        bottom.addWidget(self.btn_close)
        root.addLayout(bottom)

    def _wrap_html(self, body_html: str) -> str:
        if self.is_dark:
            bg = "#16171d"
            card = "#1e1f29"
            border = "#2d2f3d"
            fg = "#edf2f4"
            accent = "#6ea8fe"
            code_bg = "#2b2d3c"
        else:
            bg = "#f8f9fa"
            card = "#ffffff"
            border = "#dee2e6"
            fg = "#212529"
            accent = "#1971c2"
            code_bg = "#e9ecef"
        return f"""
        <html><head><style>
            body {{ background-color: {bg}; color: {fg}; font-family: "Segoe UI", Arial, sans-serif; font-size: 10pt; line-height: 1.5; margin: 10px; }}
            .section-card {{ background-color: {card}; border: 1px solid {border}; border-radius: 6px; padding: 12px 16px; margin-bottom: 14px; }}
            h2 {{ color: {accent}; margin-top: 2px; border-bottom: 1px solid {border}; padding-bottom: 4px; }}
            h3 {{ color: {accent}; margin-top: 10px; margin-bottom: 4px; }}
            code {{ background-color: {code_bg}; padding: 1px 4px; border-radius: 3px; font-family: Consolas, monospace; }}
            li {{ margin-bottom: 4px; }}
            table {{ border-color: {border}; margin-top: 6px; }}
            th {{ background-color: {code_bg}; }}
        </style></head><body>{body_html}</body></html>
        """

    def _apply_theme(self):
        if self.is_dark:
            self.setStyleSheet("QDialog { background-color: #16171d; color: #edf2f4; }")
        else:
            self.setStyleSheet("QDialog { background-color: #f4f6f9; color: #212529; }")

    def _on_chapter_selected(self, row: int):
        item = self.toc_list.item(row)
        if not item:
            return
        anchor = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if anchor:
            self.browser.scrollToAnchor(anchor)

    def _find_next(self):
        query = self.search_edit.text().strip()
        if not query:
            return
        found = self.browser.find(query)
        if not found:
            cursor = self.browser.textCursor()
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.Start)
            self.browser.setTextCursor(cursor)
            if not self.browser.find(query):
                QtWidgets.QMessageBox.information(
                    self,
                    "Поиск по справке",
                    f"По запросу «{query}» ничего не найдено.",
                )

    def show_section(self, anchor: str):
        for i in range(self.toc_list.count()):
            if self.toc_list.item(i).data(QtCore.Qt.ItemDataRole.UserRole) == anchor:
                self.toc_list.setCurrentRow(i)
                self.browser.scrollToAnchor(anchor)
                break


class TreeFilterProxyModel(QtCore.QSortFilterProxyModel):
    """
    Кастомный прокси-фильтр для таблицы деревьев, поддерживающий одновременную
    независимую фильтрацию по классу объектов и текстовому поиску по ключевым колонкам.
    Поиск выполняется по подстроке без поломок на regex-спецсимволах (скобки, плюсы и т.д.).
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search_text: str = ""
        self.class_filter_mode: Union[int, str] = 0  # 0 - Все, 1 - t, 2 - b, 3 - a, 4 - прочие кроме t, b, a, или строковый код класса ('t', 'b', ...)

    def set_search_text(self, text: str):
        self.search_text = (text or "").strip().lower().replace("ё", "е")
        self.invalidateFilter()

    def set_class_filter_mode(self, mode: Union[int, str]):
        self.class_filter_mode = mode
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QtCore.QModelIndex) -> bool:
        model = self.sourceModel()
        if not model:
            return True

        # 1. Проверка фильтра по классу
        if self.class_filter_mode not in (0, "all", "", None):
            fn_col = model._columns.index('FileName') if hasattr(model, '_columns') and 'FileName' in model._columns else 0
            idx_fn = model.index(source_row, fn_col, source_parent)
            fn_val = str(model.data(idx_fn) or '')
            c = detect_class_from_filename(fn_val)

            mode = self.class_filter_mode
            if mode == 1 or mode == 't':
                if c != 't':
                    return False
            elif mode == 2 or mode == 'b':
                if c != 'b':
                    return False
            elif mode == 3 or mode == 'a':
                if c != 'a':
                    return False
            elif mode == 4 or mode == 'other':
                if c in ('t', 'b', 'a'):
                    return False
            elif mode == 5 or mode == 'g':
                if c != 'g':
                    return False
            elif mode == 6 or mode == 'f':
                if c != 'f':
                    return False
            elif mode == 7 or mode == 'm':
                if c != 'm':
                    return False
            elif mode == 8 or mode == 'h':
                if c != 'h':
                    return False
            elif mode == 9 or mode == 'v':
                if c != 'v':
                    return False
            elif isinstance(mode, str) and mode in CLASS_CONFIG:
                if c != mode:
                    return False

        # 2. Проверка текстового поиска (FileName, Species, LifeForm, Status, Comment) с учётом е/ё
        if self.search_text:
            search_cols = ['FileName', 'Species', 'LifeForm', 'Status', 'Comment']
            matched = False
            for col_name in search_cols:
                if hasattr(model, '_columns') and col_name in model._columns:
                    col_idx = model._columns.index(col_name)
                    idx = model.index(source_row, col_idx, source_parent)
                    val = str(model.data(idx) or '').lower().replace("ё", "е")
                    if self.search_text in val:
                        matched = True
                        break
            if not matched:
                return False

        return True



class VisionMainWindow(QtWidgets.QMainWindow):
    """
    Главное окно программы PhotoTree Vision: объединяет 3D просмотрщик облаков .las/.laz,
    быстрый просмотрщик фотографий дерева (по одному на экран с переключением),
    полную таблицу атрибутов и карточку мгновенного инспектора с поддержкой
    редактирования, смены классов, перенумерации и автосохранения.
    """
    def __init__(self, initial_project_dir: Optional[str] = None):
        super().__init__()
        self.setWindowTitle(f"{APP_DISPLAY_NAME} {APP_VERSION}")
        icon_path = get_bundle_dir() / "assets" / "vision.ico"
        if icon_path.exists():
            self.setWindowIcon(QtGui.QIcon(str(icon_path)))
        self._init_window_geometry()

        settings = QtCore.QSettings("VisionApp", "Vision")
        self.is_dark_theme = settings.value("theme", "dark") != "light"
        self.auto_save_enabled: bool = str(settings.value("auto_save", "false")).lower() in ("true", "1", "yes")
        self.auto_check_updates_enabled: bool = str(settings.value("auto_check_updates", "true")).lower() in ("true", "1", "yes")
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark_theme else LIGHT_STYLESHEET)

        self.project_manager: Optional[ProjectDataManager] = None
        self.table_model: Optional[TreeTableModel] = None
        self.proxy_model: Optional[TreeFilterProxyModel] = None
        self.current_project_dir: Optional[Path] = None

        self._current_row_idx = -1
        self._syncing_inspector = False
        self._handling_lifeform_table_edit = False
        self._saving_in_progress = False
        self._pending_auto_save = False
        self._search_from_user_typing = False
        self._splitters_configured = False
        self._ui_state_restored = False
        self._saved_col_widths: Dict[str, int] = {}
        self.minimap_window: Optional[MiniMapWindow] = None
        self.custom_bindings: List[Dict[str, str]] = []
        self._custom_binding_shortcuts: List[QtGui.QShortcut] = []
        self._update_worker: Optional[UpdateCheckWorker] = None
        self._update_check_timer = QtCore.QTimer(self)
        self._update_check_timer.setSingleShot(True)
        self._update_check_timer.timeout.connect(lambda: self.check_for_updates(manual=False))
        self._auto_save_timer = QtCore.QTimer(self)
        self._auto_save_timer.setSingleShot(True)
        self._auto_save_timer.setInterval(800)
        self._auto_save_timer.timeout.connect(self.flush_auto_save)
        self._search_timer = QtCore.QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_search_filter)
        self._skip_close_prompt_on_restart = False

        self._init_ui()
        self._init_shortcuts()
        self._load_custom_bindings()
        app_inst = QtWidgets.QApplication.instance()
        if app_inst is not None:
            app_inst.installEventFilter(self)
        self.set_auto_save(self.auto_save_enabled, save_settings=False)
        self.set_theme(self.is_dark_theme, save_settings=False)
        if os.environ.get("VISION_DISABLE_UI_STATE") != "1":
            self.restore_ui_state()

        if initial_project_dir and Path(initial_project_dir).is_dir():
            self.load_project(Path(initial_project_dir))

        if self.auto_check_updates_enabled and os.environ.get("VISION_DISABLE_AUTO_UPDATE") != "1":
            self._update_check_timer.start(3000)

    def _init_window_geometry(self):
        """Адаптивное начальное позиционирование и размеры под текущий монитор и масштаб Windows."""
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            avail_w = avail.width()
            avail_h = avail.height()

            # Если экран компактный (ноутбуки 1366x768 или Full HD при масштабе 150%)
            if avail_w <= 1366 or avail_h <= 800:
                self.showMaximized()
            else:
                # На больших экранах (Full HD, 2K, 4K) задаем комфортный размер ~88% экрана
                w = min(1650, int(avail_w * 0.88))
                h = min(1000, int(avail_h * 0.88))
                self.resize(w, h)
                self.setGeometry(
                    avail.x() + (avail_w - w) // 2,
                    avail.y() + (avail_h - h) // 2,
                    w,
                    h
                )
        else:
            self.resize(1350, 850)

    def showEvent(self, event: QtGui.QShowEvent):
        super().showEvent(event)
        app_inst = QtWidgets.QApplication.instance()
        if app_inst is not None:
            try:
                app_inst.removeEventFilter(self)
                app_inst.installEventFilter(self)
            except Exception:
                pass
        if not getattr(self, "_splitters_configured", False):
            self._splitters_configured = True
            if not getattr(self, "_ui_state_restored", False):
                self._apply_initial_splitter_sizes()
                QtCore.QTimer.singleShot(50, self._apply_initial_splitter_sizes)

    def _apply_initial_splitter_sizes(self):
        cw = self.centralWidget()
        if not cw:
            return
        w = self.width()
        h = self.height()
        if w > 100 and h > 100:
            try:
                self.resizeDocks([self.dock_cloud, self.dock_photo], [w // 2, w // 2], QtCore.Qt.Orientation.Horizontal)
                self.resizeDocks(
                    [self.dock_cloud, self.dock_photo],
                    [int(h * 0.54), int(h * 0.54)],
                    QtCore.Qt.Orientation.Vertical,
                )
            except Exception:
                pass
            self.h_splitter_bottom.setSizes([int(w * 0.65), int(w * 0.35)])
            self.dock_cloud.setMinimumHeight(200)
            self.dock_photo.setMinimumHeight(200)
            self.table_view.setMinimumHeight(130)

    def toggle_dock_floating(self, dock: QtWidgets.QDockWidget):
        """Переключает панель между закрепленным и плавающим режимом."""
        if not dock.isVisible():
            dock.show()
        dock.setFloating(not dock.isFloating())
        if dock.isFloating():
            dock.activateWindow()

    def reset_dock_layout(self):
        """Сбрасывает положение всех панелей к исходному виду с фиксацией в интерфейсе."""
        self._ui_state_restored = False
        if os.environ.get("VISION_DISABLE_UI_STATE") != "1":
            settings = QtCore.QSettings("VisionApp", "Vision")
            settings.remove("main_window_state")
            settings.remove("bottom_splitter_state")
        if self.dock_cloud.isFloating():
            self.dock_cloud.setFloating(False)
        if self.dock_photo.isFloating():
            self.dock_photo.setFloating(False)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.TopDockWidgetArea, self.dock_cloud)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.TopDockWidgetArea, self.dock_photo)
        self.dock_cloud.show()
        self.dock_photo.show()
        try:
            self.splitDockWidget(self.dock_cloud, self.dock_photo, QtCore.Qt.Orientation.Horizontal)
        except Exception:
            pass
        self._apply_initial_splitter_sizes()
        self.statusBar().showMessage("Окна зафиксированы в стандартном расположении интерфейса.", 3000)

    def _init_ui(self):
        # 1. Меню
        menubar = self.menuBar()

        # Меню Файл
        menu_file = menubar.addMenu("Файл")
        act_open = menu_file.addAction("Открыть папку проекта...")
        act_open.setShortcut("Ctrl+O")
        act_open.setShortcutContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        act_open.triggered.connect(self.action_open_project)

        self.menu_recent_projects = menu_file.addMenu("Недавние проекты")
        self._rebuild_recent_projects_menu()

        act_save = menu_file.addAction("Сохранить изменения (CSV, Excel, GeoPackage)")
        act_save.setShortcut("Ctrl+S")
        act_save.setShortcutContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        act_save.triggered.connect(lambda _checked=False: self.action_save_changes(show_dialog=True))

        self.act_auto_save = menu_file.addAction("Автосохранение применённых изменений")
        self.act_auto_save.setCheckable(True)
        self.act_auto_save.setChecked(self.auto_save_enabled)
        self.act_auto_save.toggled.connect(self.set_auto_save)

        menu_file.addSeparator()
        self.act_validate_project = menu_file.addAction("Проверить целостность проекта...")
        self.act_validate_project.triggered.connect(self.action_validate_project)

        act_renumber = menu_file.addAction("Перенумеровать проект (без пропусков)...")
        act_renumber.triggered.connect(self.action_renumber_project)

        self.act_bindings = menu_file.addAction("Настройка назначения клавиш (породы и свойства)...")
        self.act_bindings.triggered.connect(self.action_open_bindings_dialog)

        menu_file.addSeparator()
        act_reload_dropdowns = menu_file.addAction("Обновить списки выбора из справочника")
        act_reload_dropdowns.triggered.connect(self.action_reload_dropdowns)

        act_open_dropdowns = menu_file.addAction("Открыть файл справочников выбора (dropdown_choices.json)...")
        act_open_dropdowns.triggered.connect(self.action_open_dropdown_file)

        menu_file.addSeparator()
        act_exit = menu_file.addAction("Выход")
        act_exit.setShortcut("Alt+F4")
        act_exit.triggered.connect(self.close)

        # Меню Вид (Управление окнами)
        menu_view = menubar.addMenu("Вид")

        # 2. Док-виджеты: трёхмерное облако точек и фотография (создаем до добавления в меню)
        self.setDockNestingEnabled(True)

        # 2.1 Окно облака точек
        self.dock_cloud = QtWidgets.QDockWidget("Трёхмерное облако точек", self)
        self.dock_cloud.setObjectName("DockPointCloud")
        self.dock_cloud.setFeatures(
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable |
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.point_cloud_view = PointCloudViewer(self)
        self.point_cloud_view.diameter_measured.connect(self._on_diameter_measured_from_viewer)
        self.point_cloud_view.cloud_saved.connect(self._on_cloud_saved_from_viewer)
        self.point_cloud_view.dock_toggle_requested.connect(lambda: self.toggle_dock_floating(self.dock_cloud))
        for _pc_combo in (
            self.point_cloud_view.combo_color,
            self.point_cloud_view.combo_grid_step,
            self.point_cloud_view.combo_slice_mode,
            self.point_cloud_view.combo_slice_thick,
        ):
            _pc_combo.activated.connect(lambda _i=0: QtCore.QTimer.singleShot(0, self._return_focus_to_navigation))
        self.dock_cloud.topLevelChanged.connect(self.point_cloud_view.set_floating_state)
        self.dock_cloud.setWidget(self.point_cloud_view)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.TopDockWidgetArea, self.dock_cloud)

        # 2.2 Окно фотографии
        self.dock_photo = QtWidgets.QDockWidget("Фотография объекта", self)
        self.dock_photo.setObjectName("DockPhoto")
        self.dock_photo.setFeatures(
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable |
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.photo_view = PhotoViewer(self)
        self.photo_view.dock_toggle_requested.connect(lambda: self.toggle_dock_floating(self.dock_photo))
        self.dock_photo.topLevelChanged.connect(self.photo_view.set_floating_state)
        self.dock_photo.setWidget(self.photo_view)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.TopDockWidgetArea, self.dock_photo)

        # Разделяем панели по горизонтали по умолчанию 50/50
        self.splitDockWidget(self.dock_cloud, self.dock_photo, QtCore.Qt.Orientation.Horizontal)

        # Наполнение меню Вид
        self.act_view_cloud = self.dock_cloud.toggleViewAction()
        self.act_view_cloud.setText("Трёхмерное облако точек")
        menu_view.addAction(self.act_view_cloud)

        self.act_view_photo = self.dock_photo.toggleViewAction()
        self.act_view_photo.setText("Фотография объекта")
        menu_view.addAction(self.act_view_photo)

        self.act_toggle_minimap = menu_view.addAction("Окно мини-карты (OSM / OTM)...")
        self.act_toggle_minimap.setShortcut("Ctrl+M")
        self.act_toggle_minimap.setShortcutContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        self.act_toggle_minimap.triggered.connect(self.action_toggle_minimap)

        menu_view.addSeparator()
        self.act_reset_layout = menu_view.addAction("Восстановить исходное расположение окон")
        self.act_reset_layout.triggered.connect(self.reset_dock_layout)

        menu_view.addSeparator()
        self.act_toggle_theme = menu_view.addAction("Светлая тема (F10)")
        self.act_toggle_theme.triggered.connect(self.toggle_theme)

        # Меню Справка
        menu_help = menubar.addMenu("Справка")
        self.act_user_guide = menu_help.addAction("Подробное руководство пользователя (F1)...")
        self.act_user_guide.triggered.connect(lambda _c=False: self.action_open_user_guide())
        menu_help.addSeparator()
        self.act_check_updates = menu_help.addAction("Проверить обновления...")
        self.act_check_updates.triggered.connect(lambda _c=False: self.check_for_updates(manual=True))
        self.act_auto_check_updates = menu_help.addAction("Проверять обновления при запуске")
        self.act_auto_check_updates.setCheckable(True)
        self.act_auto_check_updates.setChecked(self.auto_check_updates_enabled)
        self.act_auto_check_updates.toggled.connect(self.set_auto_check_updates)
        menu_help.addSeparator()
        act_about = menu_help.addAction("О программе...")
        act_about.triggered.connect(self._show_about_dialog)

        # Самая верхняя панель окна (справа в строке меню): Автосохранение, Назначение клавиш и Справка
        self.top_settings_bar = QtWidgets.QWidget(menubar)
        top_settings_layout = QtWidgets.QHBoxLayout(self.top_settings_bar)
        top_settings_layout.setContentsMargins(6, 1, 10, 1)
        top_settings_layout.setSpacing(10)

        self.chk_auto_save = QtWidgets.QCheckBox("Автосохранение")
        self.chk_auto_save.setChecked(self.auto_save_enabled)
        self.chk_auto_save.setToolTip(
            "Автоматически сохранять применённые правки таблиц и облаков точек на диск"
        )
        self.chk_auto_save.toggled.connect(self.set_auto_save)
        top_settings_layout.addWidget(self.chk_auto_save)

        self.btn_bindings = QtWidgets.QPushButton("Назначение клавиш")
        self.btn_bindings.setIcon(get_icon("keyboard", is_dark=True, size=15))
        self.btn_bindings.setToolTip("Настройка быстрых клавиш для заполнения пород, состояний и свойств")
        self.btn_bindings.clicked.connect(self.action_open_bindings_dialog)
        top_settings_layout.addWidget(self.btn_bindings)

        self.btn_user_guide = QtWidgets.QPushButton("Справка (F1)")
        self.btn_user_guide.setIcon(get_icon("help-circle", is_dark=True, size=15))
        self.btn_user_guide.setToolTip("Открыть подробное руководство по всем функциям программы (клавиша F1)")
        self.btn_user_guide.clicked.connect(lambda _c=False: self.action_open_user_guide())
        top_settings_layout.addWidget(self.btn_user_guide)

        menubar.setCornerWidget(self.top_settings_bar, QtCore.Qt.Corner.TopRightCorner)

        # 3. Тулбар (Панель быстрых действий)
        toolbar = self.addToolBar("Основная панель")
        toolbar.setObjectName("MainToolbar")
        toolbar.setMovable(False)

        self.btn_open_project = QtWidgets.QPushButton("Открыть папку")
        self.btn_open_project.setIcon(get_icon("folder-open", is_dark=True, size=16))
        self.btn_open_project.clicked.connect(self.action_open_project)
        toolbar.addWidget(self.btn_open_project)

        self.btn_save = QtWidgets.QPushButton("Сохранить (Ctrl+S)")
        self.btn_save.setIcon(get_icon("save", color="#ffffff", size=16))
        self.btn_save.setStyleSheet("background-color: #2b7a4b; color: #fff; font-weight: bold;")
        self.btn_save.clicked.connect(lambda _checked=False: self.action_save_changes(show_dialog=True))
        toolbar.addWidget(self.btn_save)

        toolbar.addSeparator()

        # Навигация между объектами
        self.btn_prev_tree = QtWidgets.QPushButton("Пред. (W)")
        self.btn_prev_tree.setIcon(get_icon("chevron-left", is_dark=True, size=16))
        self.btn_prev_tree.clicked.connect(self.select_prev_tree)
        toolbar.addWidget(self.btn_prev_tree)

        self.lbl_tree_counter = QtWidgets.QLabel("Объект: 0 / 0")
        self.lbl_tree_counter.setStyleSheet("font-weight: bold; padding: 0 8px; color: #edf2f4;")
        toolbar.addWidget(self.lbl_tree_counter)

        self.btn_next_tree = QtWidgets.QPushButton("След. (S)")
        self.btn_next_tree.setIcon(get_icon("chevron-right", is_dark=True, size=16))
        self.btn_next_tree.clicked.connect(self.select_next_tree)
        toolbar.addWidget(self.btn_next_tree)

        toolbar.addSeparator()

        # Поиск / Фильтр
        toolbar.addWidget(QtWidgets.QLabel("Поиск:"))
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Файл или порода (Ctrl+F)...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(80)
        self.search_edit.setMaximumWidth(160)
        self.search_edit.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)
        self.search_edit.textEdited.connect(self._on_search_text_edited)
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.search_edit.returnPressed.connect(self._commit_search_to_navigation)
        toolbar.addWidget(self.search_edit)

        toolbar.addWidget(QtWidgets.QLabel("Класс:"))
        self.combo_class_filter = QtWidgets.QComboBox()
        self.combo_class_filter.addItems([
            "Все",
            "Деревья (t)",
            "Кустарники (b)",
            "Антропоген (a)",
            "Прочее",
            "Газон (g)",
            "Цветник (f)",
            "Массив (m)",
            "Изгородь (h)",
            "Верт. озеленение (v)"
        ])
        self.combo_class_filter.currentIndexChanged.connect(self._on_class_filter_changed)
        self.combo_class_filter.activated.connect(self._return_focus_to_navigation)
        toolbar.addWidget(self.combo_class_filter)

        toolbar.addSeparator()

        # Кнопка полной перенумерации проекта
        self.btn_renumber = QtWidgets.QPushButton("Перенумеровать")
        self.btn_renumber.setIcon(get_icon("hash", is_dark=True, size=16))
        self.btn_renumber.setToolTip("Упорядочить и перенумеровать все файлы (.las, фото) и таблицы проекта по классам (t_0001.., b_0001.., a_0001..)")
        self.btn_renumber.clicked.connect(self.action_renumber_project)
        toolbar.addWidget(self.btn_renumber)

        # Кнопка проверки целостности проекта
        self.btn_validate_project = QtWidgets.QPushButton("Проверка")
        self.btn_validate_project.setIcon(get_icon("shield-check", is_dark=True, size=16))
        self.btn_validate_project.setToolTip("Проверить целостность проекта: пропуски свойств, диаметров, фото и файлов")
        self.btn_validate_project.clicked.connect(self.action_validate_project)
        toolbar.addWidget(self.btn_validate_project)

        # Кнопка открытия опционального окна мини-карты
        self.btn_minimap = QtWidgets.QPushButton("Карта")
        self.btn_minimap.setIcon(get_icon("map", is_dark=True, size=16))
        self.btn_minimap.setToolTip("Открыть или скрыть окно мини-карты объектов GeoPackage с подложками OSM / OTM (Ctrl+M)")
        self.btn_minimap.clicked.connect(self.action_toggle_minimap)
        toolbar.addWidget(self.btn_minimap)

        self.lbl_project_info = QtWidgets.QLabel("Проект не открыт")
        self.lbl_project_info.setStyleSheet("color: #8d99ae; font-size: 11px; padding-right: 8px;")
        self.statusBar().addPermanentWidget(self.lbl_project_info)

        # 4. Центральная область: Таблица атрибутов + Инспектор
        central_container = QtWidgets.QWidget()
        central_layout = QtWidgets.QVBoxLayout(central_container)
        central_layout.setContentsMargins(6, 6, 6, 6)

        self.h_splitter_bottom = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.h_splitter_bottom.setObjectName("BottomSplitter")

        # QTableView таблицы атрибутов
        self.table_view = QtWidgets.QTableView()
        self.table_view.horizontalHeader().setObjectName("MainTableHeader")
        self.table_view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table_view.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.DoubleClicked
            | QtWidgets.QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table_view.setSortingEnabled(True)
        self.table_view.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table_view.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table_view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_view.customContextMenuRequested.connect(self._show_table_context_menu)
        self.h_splitter_bottom.addWidget(self.table_view)

        # Карточка быстрого редактирования (Инспектор атрибутов)
        inspector_panel = self._create_inspector_panel()
        self.h_splitter_bottom.addWidget(inspector_panel)

        self.h_splitter_bottom.setStretchFactor(0, 7)
        self.h_splitter_bottom.setStretchFactor(1, 3)

        central_layout.addWidget(self.h_splitter_bottom)
        self.setCentralWidget(central_container)

        # Статусбар
        self.statusBar().showMessage("Готово к работе. Откройте папку проекта (Ctrl+O).")

    def _create_inspector_panel(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        panel = QtWidgets.QGroupBox("Карточка свойств объекта")
        layout = QtWidgets.QFormLayout(panel)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Имя файла
        self.insp_file = QtWidgets.QLabel("—")
        self.insp_file.setStyleSheet("font-weight: bold; color: #3a86ff; font-family: Consolas; font-size: 13px;")
        layout.addRow("Файл объекта:", self.insp_file)

        # Класс объекта (Папка и префикс) с кнопкой быстрой смены типа
        class_container = QtWidgets.QWidget()
        class_layout = QtWidgets.QHBoxLayout(class_container)
        class_layout.setContentsMargins(0, 0, 0, 0)
        class_layout.setSpacing(6)

        self.insp_class = QtWidgets.QComboBox()
        for c_code, c_info in CLASS_CONFIG.items():
            self.insp_class.addItem(c_info['label'], c_code)
        self.insp_class.currentIndexChanged.connect(self._on_insp_class_changed)
        self.insp_class.activated.connect(lambda _i=0: QtCore.QTimer.singleShot(0, self._return_focus_to_navigation))
        class_layout.addWidget(self.insp_class)

        self.btn_toggle_class = QtWidgets.QPushButton("В кусты (b)")
        self.btn_toggle_class.setIcon(get_icon("leaf", color="#52b788", size=16))
        self.btn_toggle_class.setToolTip("Быстро перенести объект в кустарники (папка b/) с перенумерацией")
        self.btn_toggle_class.setStyleSheet("background-color: #3d405b; color: #fff; font-weight: bold; padding: 4px 8px;")
        self.btn_toggle_class.clicked.connect(self._on_toggle_class_clicked)
        class_layout.addWidget(self.btn_toggle_class)

        layout.addRow("Раздел / тип:", class_container)

        # Порода (вид) с автодополнением
        self.insp_species = EditableDropdown(COMMON_SPECIES)
        self.insp_species.textChanged.connect(self._on_inspector_data_changed)
        self.insp_species.editingCommitted.connect(self._return_focus_to_navigation)
        self.insp_species.editingCancelled.connect(self._return_focus_to_navigation)
        layout.addRow("Порода (вид):", self.insp_species)

        # Диаметр ствола (на высоте 1.3 м)
        self.insp_diam = QtWidgets.QDoubleSpinBox()
        self.insp_diam.setRange(0.0, 500.0)
        self.insp_diam.setDecimals(1)
        self.insp_diam.setSuffix(" см")
        self.insp_diam.valueChanged.connect(self._on_inspector_data_changed)
        layout.addRow("Диаметр ствола (на 1.3 м):", self.insp_diam)

        # Высота растения
        self.insp_height = QtWidgets.QDoubleSpinBox()
        self.insp_height.setRange(0.0, 150.0)
        self.insp_height.setDecimals(1)
        self.insp_height.setSuffix(" м")
        self.insp_height.valueChanged.connect(self._on_inspector_data_changed)
        layout.addRow("Высота растения:", self.insp_height)

        # Площадь кроны (Crown_Area_m2)
        self.insp_crown = QtWidgets.QDoubleSpinBox()
        self.insp_crown.setRange(0.0, 5000.0)
        self.insp_crown.setDecimals(1)
        self.insp_crown.setSuffix(" м²")
        self.insp_crown.valueChanged.connect(self._on_inspector_data_changed)

        self.btn_recalc_geom = QtWidgets.QPushButton()
        self.btn_recalc_geom.setIcon(get_icon("refresh-cw", size=16))
        self.btn_recalc_geom.setToolTip("Пересчитать высоту и площадь кроны по облаку точек (.las)")
        self.btn_recalc_geom.setFixedWidth(28)
        self.btn_recalc_geom.clicked.connect(self._on_recalc_geom_clicked)

        layout_crown = QtWidgets.QHBoxLayout()
        layout_crown.addWidget(self.insp_crown)
        layout_crown.addWidget(self.btn_recalc_geom)
        layout.addRow("Площадь кроны:", layout_crown)

        # Состояние (Status)
        self.insp_status = QtWidgets.QComboBox()
        self.insp_status.addItems(STATUS_CHOICES)
        self.insp_status.currentTextChanged.connect(self._on_inspector_data_changed)
        self.insp_status.activated.connect(self._return_focus_to_navigation)
        layout.addRow("Состояние:", self.insp_status)

        # Габитус (выпадающий список с возможностью ввода своего)
        self.insp_habitus = EditableDropdown(HABITUS_CHOICES)
        self.insp_habitus.textChanged.connect(self._on_inspector_data_changed)
        self.insp_habitus.editingCommitted.connect(self._return_focus_to_navigation)
        self.insp_habitus.editingCancelled.connect(self._return_focus_to_navigation)
        layout.addRow("Габитус:", self.insp_habitus)

        # Дефекты кроны (выпадающий список с возможностью ввода своего)
        self.insp_crown_defects = EditableDropdown(CROWN_DEFECTS_CHOICES)
        self.insp_crown_defects.textChanged.connect(self._on_inspector_data_changed)
        self.insp_crown_defects.editingCommitted.connect(self._return_focus_to_navigation)
        self.insp_crown_defects.editingCancelled.connect(self._return_focus_to_navigation)
        self.insp_defects = self.insp_crown_defects  # Алиас для обратной совместимости
        layout.addRow("Дефекты кроны:", self.insp_crown_defects)

        # Дефекты ствола (выпадающий список с возможностью ввода своего)
        self.insp_stem_defects = EditableDropdown(STEM_DEFECTS_CHOICES)
        self.insp_stem_defects.textChanged.connect(self._on_inspector_data_changed)
        self.insp_stem_defects.editingCommitted.connect(self._return_focus_to_navigation)
        self.insp_stem_defects.editingCancelled.connect(self._return_focus_to_navigation)
        layout.addRow("Дефекты ствола:", self.insp_stem_defects)

        # Комментарий
        self.insp_comment = QtWidgets.QTextEdit()
        self.insp_comment.setTabChangesFocus(True)
        self.insp_comment.setMinimumHeight(45)
        self.insp_comment.setMaximumHeight(75)
        self.insp_comment.textChanged.connect(self._on_inspector_data_changed)
        layout.addRow("Примечание:", self.insp_comment)

        # Логичный порядок перехода клавишей Tab по карточке свойств
        QtWidgets.QWidget.setTabOrder(self.insp_class, self.insp_species)
        QtWidgets.QWidget.setTabOrder(self.insp_species, self.insp_diam)
        QtWidgets.QWidget.setTabOrder(self.insp_diam, self.insp_height)
        QtWidgets.QWidget.setTabOrder(self.insp_height, self.insp_crown)
        QtWidgets.QWidget.setTabOrder(self.insp_crown, self.insp_status)
        QtWidgets.QWidget.setTabOrder(self.insp_status, self.insp_habitus)
        QtWidgets.QWidget.setTabOrder(self.insp_habitus, self.insp_crown_defects)
        QtWidgets.QWidget.setTabOrder(self.insp_crown_defects, self.insp_stem_defects)
        QtWidgets.QWidget.setTabOrder(self.insp_stem_defects, self.insp_comment)

        scroll.setWidget(panel)
        return scroll

    def _is_text_input_focused(self) -> bool:
        """
        Проверяет, находится ли фокус ввода внутри текстового поля (QLineEdit, QTextEdit,
        QPlainTextEdit, QComboBox, QAbstractSpinBox) или в режиме редактирования ячейки таблицы.
        Используется для предотвращения перехвата ввода клавишами W, A, S, D и пользовательскими назначениями.
        """
        if QtWidgets.QApplication.activePopupWidget() is not None:
            return True

        fw = QtWidgets.QApplication.focusWidget()
        if fw is None:
            return False

        if isinstance(fw, (
            QtWidgets.QLineEdit,
            QtWidgets.QTextEdit,
            QtWidgets.QPlainTextEdit,
            QtWidgets.QComboBox,
            QtWidgets.QAbstractSpinBox,
        )):
            return True

        if hasattr(self, 'table_view') and self.table_view is not None:
            if self.table_view.state() == QtWidgets.QAbstractItemView.State.EditingState:
                return True

        return False

    @staticmethod
    def _is_slider_focused() -> bool:
        fw = QtWidgets.QApplication.focusWidget()
        return isinstance(fw, QtWidgets.QSlider)

    def _init_shortcuts(self):
        def _safe_call(action):
            if not self._is_text_input_focused():
                action()

        # Глобальные горячие клавиши (работают и при откреплённых окнах облака/фото/карты)
        sh_undo = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Undo, self)
        sh_undo.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        sh_undo.activated.connect(lambda: _safe_call(self.point_cloud_view.undo_eraser))

        # Ctrl+Y / Ctrl+Shift+Z - безопасный повтор отмененного мазка ластика (без дублирования Ctrl+Y)
        redo_keys = list(QtGui.QKeySequence.keyBindings(QtGui.QKeySequence.StandardKey.Redo))
        existing_redo = {k.toString() for k in redo_keys}
        for extra_seq in ("Ctrl+Y", "Ctrl+Shift+Z"):
            ks = QtGui.QKeySequence(extra_seq)
            if ks.toString() not in existing_redo:
                redo_keys.append(ks)
                existing_redo.add(ks.toString())
        sh_redo = QtGui.QShortcut(self)
        sh_redo.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        sh_redo.setKeys(redo_keys)
        sh_redo.activated.connect(lambda: _safe_call(self.point_cloud_view.redo_eraser))

        # Ctrl+F - быстрый переход к строке поиска
        sh_find = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+F"), self)
        sh_find.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        sh_find.activated.connect(self._focus_search_input)

        # F1 - подробное руководство пользователя
        sh_help = QtGui.QShortcut(QtGui.QKeySequence("F1"), self)
        sh_help.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        sh_help.activated.connect(lambda: self.action_open_user_guide())

        # F10 - переключение темы оформления (глобальная клавиша)
        sh_theme = QtGui.QShortcut(QtGui.QKeySequence("F10"), self)
        sh_theme.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        sh_theme.activated.connect(self.toggle_theme)

    def _commit_active_table_editor(self):
        """Фиксирует незавершённое редактирование ячейки таблицы перед сохранением или проверкой изменений."""
        if hasattr(self, "table_view") and self.table_view is not None:
            if self.table_view.state() == QtWidgets.QAbstractItemView.State.EditingState:
                fw = QtWidgets.QApplication.focusWidget()
                if fw is not None and fw != self.table_view:
                    try:
                        self.table_view.commitData(fw)
                        self.table_view.closeEditor(fw, QtWidgets.QAbstractItemDelegate.EndEditHint.NoHint)
                    except Exception:
                        pass

    def has_unsaved_project_changes(self) -> bool:
        """Проверяет наличие несохранённых правок в таблице атрибутов или 3D-ластике."""
        self._commit_active_table_editor()
        has_table = bool(self.table_model and self.table_model.is_dirty)
        has_pc = bool(getattr(self, "point_cloud_view", None) and self.point_cloud_view.has_unsaved_changes())
        return has_table or has_pc

    def _prompt_unsaved_changes(self, title: str, text: str) -> QtWidgets.QMessageBox.StandardButton:
        """Показывает диалог с выбором: Сохранить / Закрыть без сохранения / Отмена."""
        # Если в тестах подменён QMessageBox.question, используем его напрямую
        q_func = QtWidgets.QMessageBox.question
        if getattr(q_func, "__qualname__", "") != "QMessageBox.question":
            return q_func(
                self,
                title,
                text,
                QtWidgets.QMessageBox.StandardButton.Save
                | QtWidgets.QMessageBox.StandardButton.Discard
                | QtWidgets.QMessageBox.StandardButton.Cancel,
            )

        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, title, text, parent=self)
        btn_save = box.addButton("Сохранить", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        btn_discard = box.addButton("Закрыть без сохранения", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("Отмена", QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_save)
        box.setEscapeButton(btn_cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_save:
            return QtWidgets.QMessageBox.StandardButton.Save
        if clicked == btn_discard:
            return QtWidgets.QMessageBox.StandardButton.Discard
        return QtWidgets.QMessageBox.StandardButton.Cancel

    def set_auto_save(self, enabled: bool, save_settings: bool = True):
        """Включает или отключает режим автоматического сохранения применённых изменений."""
        self.auto_save_enabled = bool(enabled)
        if hasattr(self, "chk_auto_save"):
            self.chk_auto_save.blockSignals(True)
            self.chk_auto_save.setChecked(self.auto_save_enabled)
            self.chk_auto_save.blockSignals(False)
        if hasattr(self, "act_auto_save"):
            self.act_auto_save.blockSignals(True)
            self.act_auto_save.setChecked(self.auto_save_enabled)
            self.act_auto_save.blockSignals(False)

        if save_settings:
            settings = QtCore.QSettings("VisionApp", "Vision")
            settings.setValue("auto_save", "true" if self.auto_save_enabled else "false")

        if self.auto_save_enabled:
            self._trigger_auto_save()
            if hasattr(self, "statusBar") and self.statusBar():
                self.statusBar().showMessage("Автосохранение применённых изменений ВКЛЮЧЕНО.", 2500)
        else:
            if getattr(self, "_auto_save_timer", None) is not None:
                self._auto_save_timer.stop()
            self._pending_auto_save = False
            if hasattr(self, "statusBar") and self.statusBar():
                self.statusBar().showMessage("Автосохранение изменений ВЫКЛЮЧЕНО.", 2500)

    def _schedule_auto_save(self):
        """Планирует отложенное автосохранение при быстром вводе с клавиатуры."""
        if not getattr(self, "auto_save_enabled", False):
            return
        if not self.project_manager or not self.table_model:
            return
        self._pending_auto_save = True
        if getattr(self, "_auto_save_timer", None) is not None:
            self._auto_save_timer.start()
        else:
            self._trigger_auto_save()

    def flush_auto_save(self):
        """Немедленно выполняет ожидающее автосохранение (при Enter, смене строки или закрытии)."""
        if getattr(self, "_auto_save_timer", None) is not None:
            self._auto_save_timer.stop()
        if getattr(self, "_pending_auto_save", False) or self.has_unsaved_project_changes():
            self._pending_auto_save = False
            self._trigger_auto_save()

    def _trigger_auto_save(self):
        """Выполняет тихое автосохранение при включённой опции автосохранения."""
        if getattr(self, "_saving_in_progress", False):
            return
        if not getattr(self, "auto_save_enabled", False):
            return
        if not self.project_manager or not self.table_model:
            return
        if self.has_unsaved_project_changes():
            self._pending_auto_save = False
            self.action_save_changes(show_dialog=False)

    def find_custom_binding(self, key_seq: str) -> Optional[Dict[str, str]]:
        """Ищет пользовательский биндинг по нормализованной комбинации клавиш."""
        norm = normalize_key_sequence(key_seq)
        for b in self.custom_bindings:
            if b.get("key", "").upper() == norm.upper():
                return b
        return None

    def add_custom_binding(
        self,
        key_seq: str,
        field: str,
        value: str,
        show_warning: bool = True,
        save: bool = True,
    ) -> Tuple[bool, str]:
        """Добавляет пользовательский биндинг с проверкой конфликтов системных и существующих клавиш."""
        norm = normalize_key_sequence(key_seq)
        reserved, reason = is_key_sequence_reserved(norm)
        if reserved:
            msg = f"Клавиша '{key_seq or norm}' запрещена: {reason}."
            if show_warning:
                QtWidgets.QMessageBox.warning(self, "Конфликт клавиш", msg)
            return False, msg

        if field not in BINDABLE_FIELDS:
            msg = f"Неизвестная категория атрибута '{field}'."
            if show_warning:
                QtWidgets.QMessageBox.warning(self, "Ошибка категории", msg)
            return False, msg

        clean_val = str(value or "").strip()
        if not clean_val:
            msg = "Значение не может быть пустым."
            if show_warning:
                QtWidgets.QMessageBox.warning(self, "Пустое значение", msg)
            return False, msg

        if field == "Class":
            clean_val = clean_val.lower()
            if clean_val not in CLASS_CONFIG:
                msg = f"Неизвестный класс '{clean_val}'."
                if show_warning:
                    QtWidgets.QMessageBox.warning(self, "Ошибка класса", msg)
                return False, msg

        existing = self.find_custom_binding(norm)
        if existing:
            msg = (
                f"Клавиша '{norm}' уже назначена на "
                f"«{BINDABLE_FIELDS.get(existing['field'], existing['field'])}: {existing['value']}»."
            )
            if show_warning:
                QtWidgets.QMessageBox.warning(self, "Клавиша уже занята", msg)
            return False, msg

        self.custom_bindings.append({"key": norm, "field": field, "value": clean_val})
        self._rebuild_custom_binding_shortcuts()
        if save:
            self._save_custom_bindings()
        return True, f"Назначено: {norm} -> {BINDABLE_FIELDS[field]} = {clean_val}"

    def remove_custom_binding(self, key_seq: str, save: bool = True) -> bool:
        """Удаляет пользовательский биндинг по клавише."""
        norm = normalize_key_sequence(key_seq)
        before = len(self.custom_bindings)
        self.custom_bindings = [b for b in self.custom_bindings if b.get("key", "").upper() != norm.upper()]
        changed = len(self.custom_bindings) != before
        if changed:
            self._rebuild_custom_binding_shortcuts()
            if save:
                self._save_custom_bindings()
        return changed

    def clear_custom_bindings(self, save: bool = True):
        """Удаляет все пользовательские биндинги клавиш."""
        self.custom_bindings.clear()
        self._rebuild_custom_binding_shortcuts()
        if save:
            self._save_custom_bindings()

    def _save_custom_bindings(self):
        settings = QtCore.QSettings("VisionApp", "Vision")
        settings.setValue("custom_bindings", json.dumps(self.custom_bindings, ensure_ascii=False))

    def _load_custom_bindings(self):
        settings = QtCore.QSettings("VisionApp", "Vision")
        raw = settings.value("custom_bindings", "[]")
        self.custom_bindings = []
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        k = it.get("key", "")
                        fld = it.get("field", "")
                        val = it.get("value", "")
                        ok, _ = self.add_custom_binding(k, fld, val, show_warning=False, save=False)
                        if not ok:
                            continue
        except Exception as exc:
            print(f"[Warning] Ошибка загрузки custom_bindings: {exc}")
        self._rebuild_custom_binding_shortcuts()

    def _rebuild_custom_binding_shortcuts(self):
        """Обновляет список пользовательских назначений (обработка выполняется глобально с поддержкой RU/EN и всех окон)."""
        for sc in getattr(self, "_custom_binding_shortcuts", []):
            try:
                sc.setEnabled(False)
                sc.setParent(None)
                sc.deleteLater()
            except Exception:
                pass
        self._custom_binding_shortcuts = []

    def _on_custom_binding_triggered(self, binding: Dict[str, str]):
        if not self._is_text_input_focused():
            self._apply_custom_binding(binding)

    def _apply_custom_binding(self, binding: Dict[str, str]) -> bool:
        """Применяет биндинг к текущему выбранному объекту (порода, состояние, класс и др.)."""
        if not self.project_manager or not self.table_model or self._current_row_idx < 0:
            return False

        field = binding.get("field", "")
        value = binding.get("value", "")
        key_label = binding.get("key", "")

        if field == "Class":
            if value in CLASS_CONFIG:
                self.change_current_object_class(value)
                return True
            return False

        if field not in self.table_model._columns:
            return False

        if field == "LifeForm":
            target_c = detect_class_from_string(value)
            curr_c = self.project_manager.get_class_of_row(self._current_row_idx)
            if target_c and target_c != curr_c:
                self.change_current_object_class(target_c)
                return True

        self.table_model.update_row_dict(self._current_row_idx, {field: value})
        self._sync_inspector_from_row(self.table_model.get_row_dict(self._current_row_idx))
        self.btn_save.setEnabled(True)
        self._trigger_auto_save()
        if hasattr(self, "statusBar") and self.statusBar():
            f_label = BINDABLE_FIELDS.get(field, field)
            self.statusBar().showMessage(f"Назначение [{key_label}]: {f_label} → {value}", 3000)
        return True

    def action_open_bindings_dialog(self):
        """Открывает окно настройки назначения клавиш."""
        dlg = KeyBindingsDialog(self, self)
        dlg.exec()

    def action_open_user_guide(self, section_anchor: Optional[str] = None):
        """Открывает подробное руководство пользователя (при желании сразу на нужном разделе)."""
        dlg = UserGuideDialog(self, is_dark=getattr(self, "is_dark_theme", True))
        if isinstance(section_anchor, str) and section_anchor:
            dlg.show_section(section_anchor)
        dlg.exec()

    def _show_bindings_help(self):
        """Показывает подробную справку по механике пользовательского назначения клавиш."""
        bindings_rows = "".join(
            f"<li><code>{b['key']}</code> → <b>{BINDABLE_FIELDS.get(b['field'], b['field'])}</b>: {b['value']}</li>"
            for b in self.custom_bindings
        )
        active_html = f"<ul>{bindings_rows}</ul>" if bindings_rows else "<p><i>Пока не задано ни одного пользовательского назначения.</i></p>"
        msg = (
            "<h3>Назначение клавиш (быстрая разметка объектов):</h3>"
            "<p>Эта функция позволяет назначить любую свободную клавишу или сочетание (например, "
            "<code>1..9</code>, <code>Q, R, T</code>, <code>Ctrl+1</code>, <code>Alt+1</code>, <code>F2..F9</code>) "
            "для быстрого заполнения полей текущего объекта: <b>Породы</b>, <b>Состояния</b>, <b>Жизненной формы</b>, "
            "<b>Габитуса</b>, <b>Дефектов</b>, <b>Примечания</b> или мгновенного <b>переноса в другой раздел (папку)</b>.</p>"
            "<h4>Как использовать:</h4>"
            "<ol>"
            "<li>Нажмите кнопку <b>«Назначение клавиш»</b> в верхней правой части окна (или меню <i>Файл → Настройка назначения клавиш</i>).</li>"
            "<li>Выберите категорию (например, <i>Порода (вид)</i>) и значение (например, <i>Берёза</i>).</li>"
            "<li>Нажмите в поле «Клавиша», введите нужную клавишу/сочетание и нажмите «Добавить назначение».</li>"
            "<li>Для частых пород доступна кнопка <b>«Заранее заданные настройки (1–5)»</b>.</li>"
            "<li>Во время работы с проектом просто нажимайте заданную клавишу, когда курсор не находится внутри поля ввода текста. "
            "При включённом <b>Автосохранении</b> правки сразу сохраняются на диск.</li>"
            "</ol>"
            "<h4>Защита от конфликтов (запрещённые клавиши):</h4>"
            "<p>Служебные клавиши и клавиши навигации (<code>W, A, S, D</code>, стрелки, <code>E</code>, <code>[, ]</code>, "
            "<code>F1</code>, <code>F10</code>, <code>Ctrl+S</code>, <code>Ctrl+O</code>, <code>Ctrl+Z</code>, <code>Ctrl+Y</code>, "
            "<code>Enter</code>, <code>Esc</code>, <code>Tab</code>, <code>Пробел</code>), а также их аналоги в русской раскладке "
            "(<code>Ц, Ф, Ы, В, У, Х, Ъ</code>) защищены и не могут быть перезаписаны.</p>"
            f"<h4>Активные назначения:</h4>{active_html}"
        )
        QtWidgets.QMessageBox.information(self, "Справка по назначению клавиш", msg)

    def action_open_project(self):
        start_dir = ""
        if getattr(self, "current_project_dir", None) and Path(self.current_project_dir).parent.exists():
            start_dir = str(Path(self.current_project_dir).parent)
        elif os.environ.get("VISION_DISABLE_UI_STATE") != "1":
            last_p = str(QtCore.QSettings("VisionApp", "Vision").value("last_project_dir", "") or "")
            if last_p and Path(last_p).parent.exists():
                start_dir = str(Path(last_p).parent)

        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Выберите папку проекта", start_dir)
        if not folder:
            return

        self.flush_auto_save()
        if self.has_unsaved_project_changes():
            res = self._prompt_unsaved_changes(
                "Несохраненные изменения",
                "В проекте есть несохраненные изменения.\nСохранить их перед открытием другого проекта?"
            )
            if res == QtWidgets.QMessageBox.StandardButton.Save:
                if not self.action_save_changes(show_dialog=False, show_error_dialog=True):
                    return
            elif res == QtWidgets.QMessageBox.StandardButton.Discard:
                if getattr(self, "point_cloud_view", None):
                    self.point_cloud_view.discard_unsaved_changes()
            else:
                return

        self.load_project(Path(folder))

    def load_project(self, project_dir: Path):
        project_dir = Path(project_dir)
        self.current_project_dir = project_dir
        if getattr(self, "_auto_save_timer", None) is not None:
            self._auto_save_timer.stop()
        self._pending_auto_save = False
        if getattr(self, "_search_timer", None) is not None:
            self._search_timer.stop()

        if getattr(self, "point_cloud_view", None):
            if self.point_cloud_view.has_unsaved_changes():
                self.point_cloud_view.save_cleaned_las(show_dialog=False)
            self.point_cloud_view.load_las(None)

        if getattr(self, "photo_view", None):
            self.photo_view.clear_photo_cache()

        # Сбрасываем поиск и фильтр при открытии нового проекта
        if hasattr(self, "search_edit"):
            self.search_edit.blockSignals(True)
            self.search_edit.setText("")
            self.search_edit.blockSignals(False)
        if hasattr(self, "combo_class_filter"):
            self.combo_class_filter.blockSignals(True)
            self.combo_class_filter.setCurrentIndex(0)
            self.combo_class_filter.blockSignals(False)
        self.setWindowTitle(self.windowTitle().replace(" *", ""))

        self.statusBar().showMessage(f"Загрузка проекта {project_dir.name}...")
        empty_warning = False
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            self.project_manager = ProjectDataManager(project_dir)
            df = self.project_manager.df
            self.photo_view.set_project_manager(self.project_manager)

            old_model = self.table_model
            old_proxy = self.proxy_model
            old_sel = self.table_view.selectionModel()

            if df.empty:
                self.table_view.setModel(None)
                self.table_model = None
                self.proxy_model = None
                self._clear_current_selection_ui()
                self.lbl_project_info.setText(f"Проект: {project_dir.name} (0 объектов)")
                if old_sel is not None:
                    old_sel.deleteLater()
                if old_proxy is not None:
                    old_proxy.deleteLater()
                if old_model is not None:
                    old_model.deleteLater()
                empty_warning = True
                return

            self.table_model = TreeTableModel(df, self)
            self.table_model.set_dark_theme(self.is_dark_theme)
            self.table_model.data_changed_signal.connect(self._on_table_model_changed)
            if hasattr(self.table_model, "cell_edited"):
                self.table_model.cell_edited.connect(self._on_table_cell_edited)

            self.proxy_model = TreeFilterProxyModel(self)
            self.proxy_model.setDynamicSortFilter(False)
            self.proxy_model.setSourceModel(self.table_model)
            self.proxy_model.setSortRole(QtCore.Qt.ItemDataRole.EditRole)
            self.proxy_model.layoutChanged.connect(self._update_counter_after_filter)

            self.table_view.setModel(self.proxy_model)
            self.table_view.selectionModel().selectionChanged.connect(self._on_table_selection_changed)

            if old_sel is not None:
                old_sel.deleteLater()
            if old_proxy is not None:
                old_proxy.deleteLater()
            if old_model is not None:
                old_model.deleteLater()

            # Перезагружаем списки выбора из JSON (с поддержкой проектного файла dropdown_choices.json)
            self.reload_dropdown_choices(project_dir=project_dir)
            self._update_table_delegates()

            # Автоподгонка ширины столбцов с учетом DPI и метрик шрифта
            self.table_view.resizeColumnsToContents()
            fm = self.table_view.fontMetrics()
            col_fn_w = max(110, fm.horizontalAdvance("t_0001_extra.las") + 28)
            col_sp_w = max(170, fm.horizontalAdvance("Береза повислая (Betula pendula)") + 28)
            self.table_view.setColumnWidth(0, col_fn_w)
            self.table_view.setColumnWidth(2, col_sp_w)
            self.table_view.verticalHeader().setDefaultSectionSize(max(24, int(fm.height() * 1.5)))
            self._apply_saved_table_column_widths()

            if os.environ.get("VISION_DISABLE_UI_STATE") != "1":
                self._record_recent_project(project_dir)

            self.lbl_project_info.setText(f"Проект: {project_dir.name} ({len(df)} объектов)")
            self.statusBar().showMessage(f"Проект {project_dir.name} загружен успешно.")

            # Выбираем первую строку и передаём фокус таблице для мгновенной клавиатурной навигации
            if len(df) > 0:
                self.table_view.selectRow(0)
                self.table_view.setFocus()

            self._refresh_minimap_points(auto_fit=True)

        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            if empty_warning:
                QtWidgets.QMessageBox.warning(
                    self,
                    "Пустой проект",
                    f"В папке {project_dir.name} не найдено объектов или облаков точек .las/.laz.",
                )

    def action_save_changes(self, show_dialog: bool = True, show_error_dialog: bool = False) -> bool:
        if not isinstance(show_dialog, bool):
            show_dialog = True
        if not self.project_manager or not self.table_model:
            return False
        if getattr(self, "_saving_in_progress", False):
            return False

        self._saving_in_progress = True
        try:
            if getattr(self, "_auto_save_timer", None) is not None:
                self._auto_save_timer.stop()
            self._pending_auto_save = False

            # Также сохраняем текущие правки ластика в облаке точек, если они есть
            if getattr(self, "point_cloud_view", None) and self.point_cloud_view.has_unsaved_changes():
                if not self.point_cloud_view.save_cleaned_las(show_dialog=False):
                    err_pc = "Не удалось сохранить очищенное облако точек (.las/.laz)."
                    self.statusBar().showMessage(err_pc, 5000)
                    if show_dialog or show_error_dialog:
                        QtWidgets.QMessageBox.critical(self, "Ошибка сохранения", err_pc)
                    return False

            updated_df = self.table_model.get_dataframe()
            success, msg = self.project_manager.save_changes(updated_df)
            if success:
                self.table_model.is_dirty = False
                self.setWindowTitle(self.windowTitle().replace(" *", ""))
                self.statusBar().showMessage(msg, 5000)
                if show_dialog:
                    QtWidgets.QMessageBox.information(self, "Сохранено", msg)
                return True
            else:
                self.statusBar().showMessage(msg, 6000)
                if show_dialog or show_error_dialog:
                    QtWidgets.QMessageBox.critical(self, "Ошибка сохранения", msg)
                return False
        finally:
            self._saving_in_progress = False

    def _clear_current_selection_ui(self):
        """Очищает 3D сцену, фото и поля инспектора при отсутствии выбранного объекта."""
        self._current_row_idx = -1
        self.table_view.clearSelection()
        self.lbl_tree_counter.setText("Объект: 0 / 0")
        if getattr(self, "point_cloud_view", None):
            self.point_cloud_view.load_las(None)
        if getattr(self, "photo_view", None):
            self.photo_view.set_photos([])
        self._syncing_inspector = True
        try:
            self.insp_file.setText("—")
            self.insp_species.setText("")
            self.insp_class.setCurrentIndex(0)
            self.insp_diam.setValue(0.0)
            self.insp_height.setValue(0.0)
            self.insp_crown.setValue(0.0)
            self.insp_status.setCurrentIndex(0)
            self.insp_habitus.setText("")
            self.insp_crown_defects.setText("")
            self.insp_stem_defects.setText("")
            self.insp_comment.setPlainText("")
        finally:
            self._syncing_inspector = False

    def _on_cloud_saved_from_viewer(self, las_path: Path):
        """Синхронизирует метрики дерева и фотомаску после сохранения очищенного .las."""
        if not self.project_manager or not self.table_model:
            return

        target_row = -1
        if las_path:
            target_fn = las_path.name
            target_stem = las_path.stem
            if hasattr(self.table_model, '_columns') and 'FileName' in self.table_model._columns:
                fn_col = self.table_model._columns.index('FileName')
                for r in range(self.table_model.rowCount()):
                    fn_val = str(self.table_model.data(self.table_model.index(r, fn_col)))
                    if fn_val == target_fn or Path(fn_val).stem == target_stem:
                        target_row = r
                        break

        if target_row < 0 or target_row >= len(self.project_manager.df):
            return

        metrics = self.project_manager.recalculate_row_geometry_from_las(target_row)
        if metrics:
            row_dict = self.table_model.get_row_dict(target_row)
            changed = False
            for k in ['Height_m', 'Crown_Area_m2', 'X', 'Y']:
                if k in metrics:
                    old_v = _safe_float(row_dict.get(k, 0.0), 0.0)
                    new_v = _safe_float(metrics[k], 0.0)
                    if abs(old_v - new_v) > 1e-3:
                        changed = True
                        break

            if changed:
                prev_sync = self._syncing_inspector
                self._syncing_inspector = True
                try:
                    self.table_model.update_row_dict(target_row, metrics)
                    if target_row == self._current_row_idx:
                        if 'Height_m' in metrics:
                            self.insp_height.setValue(float(metrics['Height_m']))
                        if 'Crown_Area_m2' in metrics:
                            self.insp_crown.setValue(float(metrics['Crown_Area_m2']))
                finally:
                    self._syncing_inspector = prev_sync
                self.btn_save.setEnabled(True)

        if getattr(self.photo_view, "mask_enabled", False):
            self.photo_view._apply_mask()

        self._trigger_auto_save()

    def _on_table_selection_changed(self, selected, deselected):
        if not self.project_manager:
            return

        if getattr(self, "_pending_auto_save", False):
            self.flush_auto_save()

        # Сохраняем правки ластика на предыдущем объекте перед переходом к новому
        if getattr(self, "point_cloud_view", None) and self.point_cloud_view.has_unsaved_changes():
            prev_name = self.point_cloud_view.current_las_path.name if self.point_cloud_view.current_las_path else "облака"
            if self.point_cloud_view.save_cleaned_las(show_dialog=False):
                self.statusBar().showMessage(f"Правки ластика для {prev_name} сохранены.", 3500)
            else:
                self.statusBar().showMessage(f"Ошибка сохранения правок ластика для {prev_name}!", 5000)

        indexes = self.table_view.selectionModel().selectedRows()
        if not indexes:
            return

        proxy_idx = indexes[0]
        source_idx = self.proxy_model.mapToSource(proxy_idx)
        row = source_idx.row()

        self._current_row_idx = row

        row_dict = self.table_model.get_row_dict(row)
        total_rows = self.proxy_model.rowCount()
        curr_num = proxy_idx.row() + 1
        self.lbl_tree_counter.setText(f"Объект: {curr_num} / {total_rows}")

        # 1. Загрузка 3D облака точек
        las_path = self.project_manager.get_las_path_for_row(row_dict)
        self.point_cloud_view.load_las(las_path)

        # 2. Загрузка фотографий и связка с файлом .las для маски
        photos = self.project_manager.get_photos_for_row(row_dict)
        self.photo_view.set_photos(photos, las_path=las_path)

        # 3. Синхронизация полей инспектора и мини-карты
        self._sync_inspector_from_row(row_dict)
        if getattr(self, "minimap_window", None) is not None:
            self.minimap_window.set_selected_row(row)

    def _sync_inspector_from_row(self, row_dict_or_idx: Union[dict, int]):
        if isinstance(row_dict_or_idx, int):
            row_dict = self.table_model.get_row_dict(row_dict_or_idx) if self.table_model else {}
        else:
            row_dict = row_dict_or_idx or {}
        self._syncing_inspector = True
        try:
            self.insp_file.setText(_safe_str(row_dict.get('FileName'), '—') or '—')
            self.insp_species.setCurrentText(_safe_str(row_dict.get('Species'), ''))

            # Класс объекта
            curr_class = self.project_manager.get_class_of_row(self._current_row_idx)
            idx_class = self.insp_class.findData(curr_class)
            if idx_class >= 0:
                self.insp_class.setCurrentIndex(idx_class)

            # Кнопка быстрого переключения типа
            if curr_class == 't':
                self.btn_toggle_class.setText("В кусты (b)")
                self.btn_toggle_class.setIcon(get_icon("leaf", color="#52b788", size=16))
                self.btn_toggle_class.setToolTip("Перенести дерево в кустарники (папка b/) с перенумерацией")
            elif curr_class == 'b':
                self.btn_toggle_class.setText("В деревья (t)")
                self.btn_toggle_class.setIcon(get_icon("tree", color="#40916c", size=16))
                self.btn_toggle_class.setToolTip("Перенести кустарник в деревья (папка t/) с перенумерацией")
            elif curr_class == 'a':
                self.btn_toggle_class.setText("В деревья (t)")
                self.btn_toggle_class.setIcon(get_icon("tree", color="#40916c", size=16))
                self.btn_toggle_class.setToolTip("Перенести антропогенный объект в деревья (папка t/) с перенумерацией")
            else:
                self.btn_toggle_class.setText("В деревья (t)")
                self.btn_toggle_class.setIcon(get_icon("tree", color="#40916c", size=16))
                self.btn_toggle_class.setToolTip("Перенести объект в деревья (папка t/) с перенумерацией")

            self.insp_diam.setValue(_safe_float(row_dict.get('Diam_cm', 0.0)))
            self.insp_height.setValue(_safe_float(row_dict.get('Height_m', 0.0)))
            self.insp_crown.setValue(_safe_float(row_dict.get('Crown_Area_m2', 0.0)))

            st = _safe_str(row_dict.get('Status'), 'Хорошее').strip() or 'Хорошее'
            idx_st = self.insp_status.findText(st, QtCore.Qt.MatchFlag.MatchExactly)
            if idx_st < 0:
                idx_st = self.insp_status.findText(st, QtCore.Qt.MatchFlag.MatchStartsWith)
            if idx_st >= 0:
                self.insp_status.setCurrentIndex(idx_st)
            else:
                self.insp_status.setCurrentIndex(0)

            self.insp_habitus.setText(_safe_str(row_dict.get('Habitus'), ''))
            self.insp_crown_defects.setText(_safe_str(row_dict.get('Crown_Defects'), ''))
            self.insp_stem_defects.setText(_safe_str(row_dict.get('Stem_Defects'), ''))
            self.insp_comment.setPlainText(_safe_str(row_dict.get('Comment'), ''))
        finally:
            self._syncing_inspector = False

    def _on_inspector_data_changed(self):
        if self._syncing_inspector or self._current_row_idx < 0 or not self.table_model:
            return

        updated_fields = {
            'Species': self.insp_species.text().strip(),
            'Diam_cm': self.insp_diam.value(),
            'Height_m': self.insp_height.value(),
            'Crown_Area_m2': self.insp_crown.value(),
            'Status': self.insp_status.currentText().strip(),
            'Habitus': self.insp_habitus.text().strip(),
            'Crown_Defects': self.insp_crown_defects.text().strip(),
            'Stem_Defects': self.insp_stem_defects.text().strip(),
            'Comment': self.insp_comment.toPlainText().strip()
        }

        self._syncing_inspector = True
        try:
            self.table_model.update_row_dict(self._current_row_idx, updated_fields)
        finally:
            self._syncing_inspector = False
        self.btn_save.setEnabled(True)
        self._schedule_auto_save()

    def _on_diameter_measured_from_viewer(self, d_cm: float):
        """Обрабатывает измеренный диаметр из просмотрщика облака точек и записывает в карточку."""
        if self._current_row_idx < 0 or not self.table_model:
            return
        self.insp_diam.setValue(round(float(d_cm), 1))
        self._on_inspector_data_changed()
        self.statusBar().showMessage(f"Диаметр {d_cm:.1f} см записан в карточку объекта (нажмите Ctrl+S для сохранения).", 4000)

    def _on_recalc_geom_clicked(self):
        """Пересчитывает габариты растения (H и S кроны) из текущего .las облака."""
        if not self.project_manager or self._current_row_idx < 0:
            return
        metrics = self.project_manager.recalculate_row_geometry_from_las(self._current_row_idx)
        if metrics:
            if getattr(self, "table_model", None):
                self.table_model.update_row_dict(self._current_row_idx, metrics)
                self._sync_inspector_from_row(self.table_model.get_row_dict(self._current_row_idx))
            else:
                self._sync_inspector_from_row(self._current_row_idx)
            self._trigger_auto_save()
            self.statusBar().showMessage(
                f"Габариты пересчитаны: Высота = {metrics.get('Height_m', 0.0):.1f} м, "
                f"Площадь кроны = {metrics.get('Crown_Area_m2', 0.0):.1f} м²", 3500
            )

    def _on_insp_class_changed(self, idx: int):
        if self._syncing_inspector or not self.project_manager or self._current_row_idx < 0:
            return
        target_c = self.insp_class.itemData(idx)
        if target_c:
            curr_c = self.project_manager.get_class_of_row(self._current_row_idx)
            if target_c != curr_c:
                self.change_current_object_class(target_c)

    def _on_toggle_class_clicked(self):
        if not self.project_manager or self._current_row_idx < 0:
            return
        curr_c = self.project_manager.get_class_of_row(self._current_row_idx)
        target_c = 'b' if curr_c == 't' else 't'
        self.change_current_object_class(target_c)

    def _restore_row_view_after_cancel(self, row_idx: int):
        """Восстанавливает 3D облако, фото и поля инспектора после неудавшегося переноса класса/перенумерации."""
        if not self.project_manager or not self.table_model:
            return
        if 0 <= row_idx < self.table_model.rowCount():
            row_dict = self.table_model.get_row_dict(row_idx)
            las_path = self.project_manager.get_las_path_for_row(row_dict)
            self.point_cloud_view.load_las(las_path)
            photos = self.project_manager.get_photos_for_row(row_dict)
            self.photo_view.set_photos(photos, las_path=las_path)
            self._sync_inspector_from_row(row_dict)

    def change_current_object_class(self, new_class: str):
        """Изменяет класс текущего объекта, перемещает файлы и корректно перенумеровывает."""
        if not self.project_manager or self._current_row_idx < 0:
            return

        curr_row = self._current_row_idx
        prev_proxy_row = 0
        if self.table_view.selectionModel():
            sel_rows = self.table_view.selectionModel().selectedRows()
            if sel_rows:
                prev_proxy_row = sel_rows[0].row()
            elif self.proxy_model and self.table_model:
                mapped = self.proxy_model.mapFromSource(self.table_model.index(curr_row, 0))
                if mapped.isValid():
                    prev_proxy_row = mapped.row()
        prev_vscroll = self.table_view.verticalScrollBar().value()

        err_dialog_msg = None
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage("Перемещение файлов и перенумерация...")
        try:
            if getattr(self, "_auto_save_timer", None) is not None:
                self._auto_save_timer.stop()
            self._pending_auto_save = False

            # Сохраняем правки ластика перед перемещением файлов
            if getattr(self, "point_cloud_view", None) and self.point_cloud_view.has_unsaved_changes():
                self.point_cloud_view.save_cleaned_las(show_dialog=False)

            # Очищаем 3D и фото перед манипуляциями с файлами
            self.point_cloud_view.load_las(None)
            self.photo_view.set_photos([])
            # Синхронизируем изменения из модели таблицы перед сменой класса
            if self.table_model:
                self.project_manager.sync_from_dataframe(self.table_model.get_dataframe())

            ok, msg = self.project_manager.change_object_class(curr_row, new_class)
            if not ok:
                if msg.startswith("Файлы перемещены") and self.table_model:
                    self.table_model.reload_dataframe(self.project_manager.df)
                    self.table_model.is_dirty = True
                    self.setWindowTitle(self.windowTitle().replace(" *", "") + " *")
                self._restore_row_view_after_cancel(curr_row)
                err_dialog_msg = msg
                return

            # Сбрасываем LRU кэш фото после переименования файлов на диске
            if getattr(self, "photo_view", None):
                self.photo_view.clear_photo_cache()

            # Перезагружаем модель таблицы
            self.table_model.reload_dataframe(self.project_manager.df)
            self.table_model.is_dirty = False
            self.setWindowTitle(self.windowTitle().replace(" *", ""))

            # Остаемся на прежней позиции строки (не перескакиваем в конец таблицы или на первую строку при фильтре)
            total_visible = self.proxy_model.rowCount() if self.proxy_model else 0
            if total_visible > 0:
                target_proxy_row = max(0, min(prev_proxy_row, total_visible - 1))
                self.table_view.clearSelection()
                self.table_view.selectRow(target_proxy_row)
                sb = self.table_view.verticalScrollBar()
                sb.setValue(min(prev_vscroll, sb.maximum()))
                self.table_view.scrollTo(
                    self.proxy_model.index(target_proxy_row, 0),
                    QtWidgets.QAbstractItemView.ScrollHint.EnsureVisible,
                )
            else:
                self._clear_current_selection_ui()

            target_fn = getattr(self.project_manager, "last_renumber_row_names", {}).get(curr_row)
            status_prefix = f"Объект перенесён → {target_fn}. " if target_fn else ""
            self.statusBar().showMessage(f"{status_prefix}{msg}", 6000)
            self._refresh_minimap_points(auto_fit=False)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            if err_dialog_msg:
                QtWidgets.QMessageBox.critical(self, "Ошибка смены класса", err_dialog_msg)

    def action_renumber_project(self):
        """Перенумеровывает все объекты проекта без пропусков (t_0001.., b_0001..)."""
        if not self.project_manager or self.project_manager.df.empty:
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            "Перенумерация проекта",
            "Вы действительно хотите упорядочить и перенумеровать все файлы (.las/.laz, фото)\n"
            "и таблицы проекта по классам без пропусков (t_0001.., b_0001..)?\n\n"
            "Будут созданы резервные копии таблиц (.bak).",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
            QtWidgets.QMessageBox.StandardButton.Yes
        )
        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        curr_row = self._current_row_idx
        prev_proxy_row = 0
        if self.table_view.selectionModel():
            sel_rows = self.table_view.selectionModel().selectedRows()
            if sel_rows:
                prev_proxy_row = sel_rows[0].row()
        prev_vscroll = self.table_view.verticalScrollBar().value()

        ren_err_msg = None
        ren_ok_msg = None
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage("Перенумерация всех файлов проекта...")
        try:
            if getattr(self, "_auto_save_timer", None) is not None:
                self._auto_save_timer.stop()
            self._pending_auto_save = False

            # Сохраняем правки ластика перед перемещением файлов
            if getattr(self, "point_cloud_view", None) and self.point_cloud_view.has_unsaved_changes():
                self.point_cloud_view.save_cleaned_las(show_dialog=False)

            self.point_cloud_view.load_las(None)
            self.photo_view.set_photos([])

            # Синхронизируем последние изменения из таблицы перед перенумерацией
            if self.table_model:
                self.project_manager.sync_from_dataframe(self.table_model.get_dataframe())

            ok, msg = self.project_manager.renumber_all_objects()
            if not ok:
                if msg.startswith("Файлы перемещены") and self.table_model:
                    self.table_model.reload_dataframe(self.project_manager.df)
                    self.table_model.is_dirty = True
                    self.setWindowTitle(self.windowTitle().replace(" *", "") + " *")
                self._restore_row_view_after_cancel(curr_row)
                ren_err_msg = msg
                return

            if getattr(self, "photo_view", None):
                self.photo_view.clear_photo_cache()

            self.table_model.reload_dataframe(self.project_manager.df)
            self.table_model.is_dirty = False
            self.setWindowTitle(self.windowTitle().replace(" *", ""))
            total_visible = self.proxy_model.rowCount() if self.proxy_model else 0
            if total_visible > 0:
                target_proxy_row = max(0, min(prev_proxy_row, total_visible - 1))
                self.table_view.clearSelection()
                self.table_view.selectRow(target_proxy_row)
                sb = self.table_view.verticalScrollBar()
                sb.setValue(min(prev_vscroll, sb.maximum()))
                self.table_view.scrollTo(
                    self.proxy_model.index(target_proxy_row, 0),
                    QtWidgets.QAbstractItemView.ScrollHint.EnsureVisible,
                )
            else:
                self._clear_current_selection_ui()

            self.statusBar().showMessage(msg, 6000)
            self._refresh_minimap_points(auto_fit=False)
            ren_ok_msg = msg
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            if ren_err_msg:
                QtWidgets.QMessageBox.critical(self, "Ошибка перенумерации", ren_err_msg)
            elif ren_ok_msg:
                QtWidgets.QMessageBox.information(self, "Перенумерация завершена", ren_ok_msg)

    def _show_table_context_menu(self, pos: QtCore.QPoint):
        if not self.project_manager or self.project_manager.df.empty:
            return

        index = self.table_view.indexAt(pos)
        if not index.isValid():
            return

        source_idx = self.proxy_model.mapToSource(index)
        row = source_idx.row()
        self.table_view.selectRow(index.row())

        curr_class = self.project_manager.get_class_of_row(row)
        menu = QtWidgets.QMenu(self)

        icon_map = {
            't': 'tree',
            'b': 'leaf',
            'a': 'building',
            'g': 'sprout',
            'f': 'sprout',
            'm': 'tree',
            'h': 'leaf',
            'v': 'leaf',
        }
        actions_by_cls = {}
        is_dark = getattr(self, "is_dark_theme", True)
        for code in ['t', 'b', 'a', 'g', 'f', 'm', 'h', 'v']:
            cfg = CLASS_CONFIG.get(code, {})
            name = cfg.get('name', code)
            folder = cfg.get('folder', code)
            act = menu.addAction(
                get_icon(icon_map.get(code, 'leaf'), is_dark=is_dark),
                f"Сделать {name.lower()} (перенести в {folder}/)",
            )
            if code == curr_class:
                act.setEnabled(False)
            actions_by_cls[act] = code

        menu.addSeparator()
        act_renumber = menu.addAction(
            get_icon("hash", is_dark=is_dark),
            "Перенумеровать все файлы проекта (t_0001.., b_0001.., a_0001..)",
        )

        action = menu.exec(self.table_view.viewport().mapToGlobal(pos))
        if action in actions_by_cls:
            self.change_current_object_class(actions_by_cls[action])
        elif action == act_renumber:
            self.action_renumber_project()

    def _on_table_cell_edited(self, row: int, col_name: str, new_value):
        """Обрабатывает прямое редактирование Жизненной формы в ячейке таблицы с предложением переноса файлов."""
        if (
            col_name != 'LifeForm'
            or self._syncing_inspector
            or getattr(self, "_handling_lifeform_table_edit", False)
            or not self.project_manager
            or not self.table_model
            or row < 0
            or row >= self.table_model.rowCount()
        ):
            return
        new_lf = str(new_value or '').strip()
        target_c = detect_class_from_string(new_lf)
        curr_c = self.project_manager.get_class_of_row(row)
        if target_c and target_c != curr_c:
            self._handling_lifeform_table_edit = True
            try:
                reply = QtWidgets.QMessageBox.question(
                    self,
                    "Смена типа объекта",
                    f"Вы изменили жизненную форму на '{new_lf}'.\n\n"
                    f"Переместить файлы объекта в класс '{CLASS_CONFIG[target_c]['name']} (папка {target_c}/)' "
                    f"с автоматической перенумерацией всех файлов проекта?",
                    QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                    QtWidgets.QMessageBox.StandardButton.Yes,
                )
                if reply == QtWidgets.QMessageBox.StandardButton.Yes:
                    self._current_row_idx = row
                    self.change_current_object_class(target_c)
                else:
                    orig_lf = CLASS_CONFIG.get(curr_c, {}).get('name', 'Дерево')
                    self._syncing_inspector = True
                    try:
                        self.table_model.update_row_dict(row, {'LifeForm': orig_lf})
                        self._sync_inspector_from_row(self.table_model.get_row_dict(row))
                    finally:
                        self._syncing_inspector = False
            finally:
                self._handling_lifeform_table_edit = False

    def _on_table_model_changed(self):
        if self.table_model and self.table_model.is_dirty and not self.windowTitle().endswith(" *"):
            self.setWindowTitle(self.windowTitle() + " *")
        if (
            not self._syncing_inspector
            and self.table_model
            and 0 <= self._current_row_idx < self.table_model.rowCount()
        ):
            self._sync_inspector_from_row(self.table_model.get_row_dict(self._current_row_idx))
            self._schedule_auto_save()
            self._refresh_minimap_points(auto_fit=False)

    def reload_dropdown_choices(self, project_dir: Optional[Path] = None):
        """Перезагружает списки выбора из JSON (dropdown_choices.json) и обновляет виджеты."""
        p_dir = project_dir or getattr(self, "current_project_dir", None)
        choices = load_dropdown_choices(project_dir=p_dir)

        if hasattr(self, "insp_species") and isinstance(self.insp_species, EditableDropdown):
            self.insp_species.set_items(choices.get("species", COMMON_SPECIES))
        if hasattr(self, "insp_status"):
            curr_st = self.insp_status.currentText()
            self.insp_status.blockSignals(True)
            self.insp_status.clear()
            self.insp_status.addItems(choices.get("status", STATUS_CHOICES))
            idx = self.insp_status.findText(curr_st)
            if idx >= 0:
                self.insp_status.setCurrentIndex(idx)
            self.insp_status.blockSignals(False)
        if hasattr(self, "insp_habitus") and isinstance(self.insp_habitus, EditableDropdown):
            self.insp_habitus.set_items(choices.get("habitus", HABITUS_CHOICES))
        if hasattr(self, "insp_crown_defects") and isinstance(self.insp_crown_defects, EditableDropdown):
            self.insp_crown_defects.set_items(choices.get("crown_defects", CROWN_DEFECTS_CHOICES))
        if hasattr(self, "insp_stem_defects") and isinstance(self.insp_stem_defects, EditableDropdown):
            self.insp_stem_defects.set_items(choices.get("stem_defects", STEM_DEFECTS_CHOICES))

        self._update_table_delegates()

    def _update_table_delegates(self):
        """Устанавливает выпадающие списки (делегаты) для ячеек таблицы."""
        if not getattr(self, "table_model", None) or not getattr(self, "table_view", None):
            return
        cols = self.table_model._columns
        col_map = {
            'Species': COMMON_SPECIES,
            'Status': STATUS_CHOICES,
            'LifeForm': LIFE_FORMS,
            'Habitus': HABITUS_CHOICES,
            'Crown_Defects': CROWN_DEFECTS_CHOICES,
            'Stem_Defects': STEM_DEFECTS_CHOICES
        }
        for col_name, items in col_map.items():
            if col_name in cols:
                col_idx = cols.index(col_name)
                existing_del = self.table_view.itemDelegateForColumn(col_idx)
                if isinstance(existing_del, EditableComboBoxDelegate):
                    existing_del.set_items(items)
                else:
                    self.table_view.setItemDelegateForColumn(col_idx, EditableComboBoxDelegate(items, self.table_view))

    def action_reload_dropdowns(self):
        """Перезагружает списки выбора из файла справочников и обновляет поля."""
        self.reload_dropdown_choices()
        self.statusBar().showMessage("Списки выбора и справочники успешно обновлены из файла.", 3500)

    def action_open_dropdown_file(self):
        """Открывает файл справочников dropdown_choices.json в стандартном текстовом редакторе."""
        json_file = ensure_editable_dropdown_file(project_dir=getattr(self, "current_project_dir", None))
        if json_file and json_file.exists():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(json_file)))
            self.statusBar().showMessage(
                f"Открыт файл: {json_file.name}. После сохранения изменений выберите «Обновить списки выбора из справочника».",
                6000
            )
        else:
            QtWidgets.QMessageBox.warning(self, "Файл не найден", f"Файл списков {json_file} не найден на диске.")

    def _get_current_proxy_row(self) -> int:
        if self.table_view.selectionModel():
            sel = self.table_view.selectionModel().selectedRows()
            if sel:
                return sel[0].row()
        curr = self.table_view.currentIndex()
        return curr.row() if curr.isValid() else -1

    def _select_proxy_row(self, target_row: int):
        total = self.proxy_model.rowCount() if self.proxy_model else 0
        if total <= 0 or target_row < 0 or target_row >= total:
            return
        curr_col = self.table_view.currentIndex().column()
        if curr_col < 0 or curr_col >= (self.proxy_model.columnCount() if self.proxy_model else 1):
            curr_col = 0
        idx = self.proxy_model.index(target_row, curr_col)
        self.table_view.selectRow(target_row)
        if idx.isValid():
            if self.table_view.selectionModel():
                self.table_view.selectionModel().setCurrentIndex(
                    idx, QtCore.QItemSelectionModel.SelectionFlag.NoUpdate
                )
            self.table_view.scrollTo(idx, QtWidgets.QAbstractItemView.ScrollHint.EnsureVisible)

    def select_prev_tree(self):
        row = self._get_current_proxy_row()
        if row > 0:
            self._select_proxy_row(row - 1)

    def select_next_tree(self):
        row = self._get_current_proxy_row()
        total = self.proxy_model.rowCount() if self.proxy_model else 0
        if row >= 0 and row < total - 1:
            self._select_proxy_row(row + 1)
        elif row < 0 and total > 0:
            self._select_proxy_row(0)

    def select_tree_offset(self, delta: int):
        """Перемещает выбор в таблице на заданное смещение строк (PageUp / PageDown)."""
        total = self.proxy_model.rowCount() if self.proxy_model else 0
        if total <= 0:
            return
        row = self._get_current_proxy_row()
        if row < 0:
            row = 0
        target = max(0, min(total - 1, row + int(delta)))
        self._select_proxy_row(target)

    def select_first_tree(self):
        total = self.proxy_model.rowCount() if self.proxy_model else 0
        if total > 0:
            self._select_proxy_row(0)

    def select_last_tree(self):
        total = self.proxy_model.rowCount() if self.proxy_model else 0
        if total > 0:
            self._select_proxy_row(total - 1)

    def _update_counter_after_filter(self):
        if not self.proxy_model:
            return
        total = self.proxy_model.rowCount()
        curr_indexes = self.table_view.selectionModel().selectedRows() if self.table_view.selectionModel() else []

        if not curr_indexes and total > 0:
            self.table_view.selectRow(0)
            curr_indexes = self.table_view.selectionModel().selectedRows() if self.table_view.selectionModel() else []

        if curr_indexes:
            curr_num = curr_indexes[0].row() + 1
            self.lbl_tree_counter.setText(f"Объект: {curr_num} / {total}")
        elif total == 0:
            self._clear_current_selection_ui()
        else:
            self.lbl_tree_counter.setText(f"Объект: 0 / {total}")

    def _apply_search_filter(self):
        if getattr(self, "_search_timer", None) is not None:
            self._search_timer.stop()
        if self.proxy_model and hasattr(self, "search_edit"):
            self.proxy_model.set_search_text(self.search_edit.text())
            self._update_counter_after_filter()

    def _on_search_text_edited(self, _text: str):
        self._search_from_user_typing = True

    def _on_search_changed(self, text: str):
        from_user = getattr(self, "_search_from_user_typing", False)
        self._search_from_user_typing = False
        if not self.proxy_model:
            return
        if from_user and text and getattr(self, "_search_timer", None) is not None:
            self._search_timer.start()
        else:
            self._apply_search_filter()

    def _commit_search_to_navigation(self):
        self._apply_search_filter()
        self._return_focus_to_navigation()

    def _on_class_filter_changed(self, idx: int):
        if self.proxy_model:
            self.proxy_model.set_class_filter_mode(idx)
            self._update_counter_after_filter()

    def toggle_theme(self):
        """Переключает между тёмной и светлой темой оформления."""
        self.set_theme(not self.is_dark_theme)

    def set_theme(self, is_dark: bool, save_settings: bool = True):
        """Устанавливает светлую или тёмную тему для всего приложения."""
        self.is_dark_theme = is_dark
        if save_settings:
            settings = QtCore.QSettings("VisionApp", "Vision")
            settings.setValue("theme", "dark" if is_dark else "light")

        self.setStyleSheet(DARK_STYLESHEET if is_dark else LIGHT_STYLESHEET)

        if hasattr(self, "act_toggle_theme"):
            if is_dark:
                self.act_toggle_theme.setText("Светлая тема (F10)")
                self.act_toggle_theme.setIcon(get_icon("sun", is_dark=True, size=16))
            else:
                self.act_toggle_theme.setText("Тёмная тема (F10)")
                self.act_toggle_theme.setIcon(get_icon("moon", is_dark=False, size=16))

        if hasattr(self, "btn_open_project"):
            self.btn_open_project.setIcon(get_icon("folder-open", is_dark=is_dark, size=16))
        if hasattr(self, "btn_prev_tree"):
            self.btn_prev_tree.setIcon(get_icon("chevron-left", is_dark=is_dark, size=16))
        if hasattr(self, "btn_next_tree"):
            self.btn_next_tree.setIcon(get_icon("chevron-right", is_dark=is_dark, size=16))
        if hasattr(self, "btn_renumber"):
            self.btn_renumber.setIcon(get_icon("hash", is_dark=is_dark, size=16))
        if hasattr(self, "btn_validate_project"):
            self.btn_validate_project.setIcon(get_icon("shield-check", is_dark=is_dark, size=16))
        if hasattr(self, "btn_minimap"):
            self.btn_minimap.setIcon(get_icon("map", is_dark=is_dark, size=16))
        if hasattr(self, "minimap_window") and self.minimap_window is not None:
            self.minimap_window.set_dark_theme(is_dark)
        if hasattr(self, "btn_recalc_geom"):
            self.btn_recalc_geom.setIcon(get_icon("refresh-cw", is_dark=is_dark, size=16))
        if hasattr(self, "top_settings_bar"):
            self.top_settings_bar.setStyleSheet("background: transparent;")
        if hasattr(self, "btn_bindings"):
            self.btn_bindings.setIcon(get_icon("keyboard", is_dark=is_dark, size=15))
            self.btn_bindings.setStyleSheet(
                "padding: 2px 8px; font-weight: bold;"
                if is_dark
                else "padding: 2px 8px; font-weight: bold; color: #212529;"
            )
        if hasattr(self, "btn_user_guide"):
            self.btn_user_guide.setIcon(get_icon("help-circle", is_dark=is_dark, size=15))
            self.btn_user_guide.setStyleSheet(
                "padding: 2px 8px; font-weight: bold;"
                if is_dark
                else "padding: 2px 8px; font-weight: bold; color: #212529;"
            )

        if hasattr(self, "lbl_tree_counter"):
            self.lbl_tree_counter.setStyleSheet(
                f"font-weight: bold; padding: 0 8px; color: {'#edf2f4' if is_dark else '#212529'};"
            )

        if hasattr(self, "lbl_project_info"):
            self.lbl_project_info.setStyleSheet(
                f"color: {'#8d99ae' if is_dark else '#495057'}; font-size: 11px; padding-right: 8px;"
            )

        if hasattr(self, "insp_file"):
            self.insp_file.setStyleSheet(
                f"font-weight: bold; color: {'#3a86ff' if is_dark else '#1971c2'}; font-family: Consolas; font-size: 13px;"
            )

        if hasattr(self, "btn_save"):
            self.btn_save.setStyleSheet(
                "QPushButton { background-color: #2b7a4b; color: #ffffff; font-weight: bold; } "
                "QPushButton:disabled { background-color: #232634; color: #6c757d; border-color: #2b2d3c; }"
                if is_dark
                else "QPushButton { background-color: #2d6a4f; color: #ffffff; font-weight: bold; } "
                "QPushButton:disabled { background-color: #e9ecef; color: #adb5bd; border-color: #ced4da; }"
            )

        if hasattr(self, "btn_toggle_class"):
            self.btn_toggle_class.setStyleSheet(
                f"background-color: {'#3d405b' if is_dark else '#dee2e6'}; color: {'#ffffff' if is_dark else '#212529'}; font-weight: bold; padding: 4px 8px;"
            )

        if hasattr(self, "point_cloud_view"):
            self.point_cloud_view.set_dark_theme(is_dark)

        if hasattr(self, "photo_view"):
            self.photo_view.set_dark_theme(is_dark)

        if self.table_model:
            self.table_model.set_dark_theme(is_dark)

        theme_name = "Тёмная" if is_dark else "Светлая"
        self.statusBar().showMessage(f"Тема интерфейса: {theme_name}", 2000)

    def _show_shortcuts_help(self):
        custom_html = ""
        if self.custom_bindings:
            items_li = "".join(
                f"<li><b>{b['key']}</b>: {BINDABLE_FIELDS.get(b['field'], b['field'])} → {b['value']}</li>"
                for b in self.custom_bindings
            )
            custom_html = f"<h4>Пользовательские назначения клавиш:</h4><ul>{items_li}</ul>"
        msg = f"""
        <h3>Быстрые клавиши и управление:</h3>
        <ul>
            <li><b>W / Ц</b> или <b>Стрелка вверх</b>: Переход к предыдущему объекту</li>
            <li><b>S / Ы</b> или <b>Стрелка вниз</b>: Переход к следующему объекту</li>
            <li><b>PageUp / PageDown</b>: Быстрый переход на 10 объектов назад / вперёд</li>
            <li><b>Home / End</b>: Переход к первому / последнему объекту</li>
            <li><b>A / Ф</b> или <b>Стрелка влево</b>: Предыдущее фото текущего объекта</li>
            <li><b>D / В</b> или <b>Стрелка вправо</b>: Следующее фото текущего объекта</li>
            <li><b>Enter</b> (в режиме просмотра): Перейти к вводу породы (повторный <b>Enter</b> возвращает к навигации)</li>
            <li><b>Shift + Enter</b> / <b>Ctrl + Enter</b>: Перейти к вводу диаметра / выбору состояния</li>
            <li><b>Tab / Shift + Tab</b>: Переход между полями карточки свойств</li>
            <li><b>Esc</b>: Закрыть подсказки / отменить инструмент и вернуться к навигации по таблице</li>
            <li><b>Ctrl + F</b> (или <b>Ctrl + А</b>): Перейти к строке поиска</li>
            <li><b>E / У</b>: Включить / выключить ластик облака точек</li>
            <li><b>[ / Х</b> и <b>] / Ъ</b>: Изменить радиус кисти ластика или размер точек</li>
            <li><b>Ctrl + Z</b> (или <b>Ctrl + Я</b>) / <b>Ctrl + Y</b> (или <b>Ctrl + Н</b>): Отменить / Повторить мазок ластика</li>
            <li><b>F1</b>: Открыть подробное руководство пользователя</li>
            <li><b>F2</b>: Редактировать текущую ячейку таблицы</li>
            <li><b>F10</b>: Переключение темы оформления (Светлая / Тёмная)</li>
            <li><b>Ctrl + S</b>: Сохранить изменения во все таблицы (CSV, Excel, GeoPackage) и облака</li>
            <li><b>Ctrl + O</b>: Открыть другую папку проекта</li>
            <li><b>Ctrl + M</b>: Открыть / скрыть окно мини-карты (OSM / OTM)</li>
            <li><b>Колесо мыши на облаке и фото</b>: Плавное приближение и отдаление без задержек</li>
            <li><b>Левая кнопка на облаке</b>: Свободное вращение облака точек</li>
            <li><b>Правая кнопка на облаке / левая на фото</b>: Перемещение (перетаскивание)</li>
            <li><b>Двойное нажатие на фото</b>: Вписать изображение в окно</li>
            <li><b>Кнопка «Открепить / Закрепить»</b>: Вынос окон облака и фото на отдельный экран</li>
            <li><b>Кнопка «Назначение клавиш»</b>: Быстрые клавиши для заполнения пород, состояний и других свойств</li>
        </ul>
        {custom_html}
        """
        QtWidgets.QMessageBox.information(self, "Горячие клавиши", msg)

    def _show_about_dialog(self):
        QtWidgets.QMessageBox.about(
            self,
            "О программе",
            f"<h3>Просмотрщик и редактор проектов деревьев</h3>"
            f"<p><b>Версия:</b> {APP_VERSION}</p>"
            "<p>Интерактивная программа для проверки, правки и очистки материалов лазерного сканирования и фотосъёмки растительности и объектов среды.</p>"
            "<p>Поддерживает трёхмерные облака точек (.las/.laz), фотографии высокого разрешения с наложением масок, "
            "перенос объектов между разделами с полной перенумерацией, быстрое назначение клавиш, автосохранение, "
            "автоматическое обновление через GitHub и синхронное сохранение таблиц в форматах CSV, Excel и GeoPackage.</p>"
            f'<p>Страница проекта: <a href="{GITHUB_REPO_URL}">{GITHUB_REPO_URL}</a></p>'
        )

    def set_auto_check_updates(self, checked: bool, save_settings: bool = True):
        """Включает или отключает проверку обновлений при запуске программы."""
        self.auto_check_updates_enabled = bool(checked)
        if save_settings:
            settings = QtCore.QSettings("VisionApp", "Vision")
            settings.setValue("auto_check_updates", self.auto_check_updates_enabled)

    def _clear_update_worker(self, worker):
        if getattr(self, "_update_worker", None) is worker:
            self._update_worker = None

    def check_for_updates(self, manual: bool = False):
        """Запускает фоновую проверку обновлений на сервере выпусков GitHub."""
        worker_curr = getattr(self, "_update_worker", None)
        if worker_curr is not None:
            try:
                if worker_curr.isRunning():
                    if manual:
                        self.statusBar().showMessage("Проверка обновлений уже выполняется...", 3000)
                    return
            except RuntimeError:
                self._update_worker = None

        if manual:
            self.statusBar().showMessage("Проверка наличия обновлений...", 4000)

        worker = UpdateCheckWorker(manual=manual, parent=self)
        worker.update_available.connect(lambda info, m=manual: self._on_update_available(info, m))
        worker.up_to_date.connect(lambda ver, m=manual: self._on_up_to_date(ver, m))
        worker.check_failed.connect(lambda msg, m=manual: self._on_update_check_failed(msg, m))
        worker.finished.connect(lambda w=worker: self._clear_update_worker(w))
        worker.finished.connect(worker.deleteLater)
        self._update_worker = worker
        worker.start()

    def _on_update_available(self, release_info, manual: bool):
        settings = QtCore.QSettings("VisionApp", "Vision")
        skipped_ver = str(settings.value("skipped_update_version", "") or "").strip()
        if not manual and skipped_ver == release_info.version:
            return

        dlg = UpdateDialog(release_info, parent=self, is_dark=self.is_dark_theme)
        dlg.ready_to_restart.connect(self._on_update_ready_to_restart)
        dlg.exec()
        if dlg.skipped_requested:
            settings.setValue("skipped_update_version", release_info.version)

    def _on_up_to_date(self, current_ver: str, manual: bool):
        if manual:
            QtWidgets.QMessageBox.information(
                self,
                "Обновления не требуются",
                f"У вас установлена актуальная версия программы ({current_ver}).",
            )

    def _on_update_check_failed(self, msg: str, manual: bool):
        if manual:
            QtWidgets.QMessageBox.warning(self, "Проверка обновлений", msg)

    def prepare_for_update_restart(self) -> bool:
        """Сохраняет или сбрасывает несохранённые изменения перед перезапуском в новую версию."""
        self._commit_active_table_editor()
        self.flush_auto_save()
        has_table_changes = bool(self.table_model and self.table_model.is_dirty)
        has_pc_changes = bool(
            getattr(self, "point_cloud_view", None)
            and self.point_cloud_view.has_unsaved_changes()
        )
        if not (has_table_changes or has_pc_changes):
            self._skip_close_prompt_on_restart = True
            return True

        if getattr(self, "auto_save_enabled", False):
            if self.action_save_changes(show_dialog=False):
                self._skip_close_prompt_on_restart = True
                return True
            return False

        res = self._prompt_unsaved_changes(
            "Несохранённые изменения",
            "Перед установкой обновления обнаружены несохранённые изменения.\nСохранить их перед перезапуском?",
        )
        if res == QtWidgets.QMessageBox.StandardButton.Save:
            if not self.action_save_changes(show_dialog=False):
                return False
            self._skip_close_prompt_on_restart = True
            return True
        if res == QtWidgets.QMessageBox.StandardButton.Discard:
            if getattr(self, "point_cloud_view", None):
                self.point_cloud_view.discard_unsaved_changes()
            if self.table_model:
                self.table_model.is_dirty = False
            self._skip_close_prompt_on_restart = True
            return True
        return False

    def select_source_row(self, source_row: int):
        """Выбирает объект в таблице по индексу строки модели, при необходимости сбрасывая фильтр."""
        if not self.table_model or not self.proxy_model:
            return
        if source_row < 0 or source_row >= self.table_model.rowCount():
            return
        src_idx = self.table_model.index(source_row, 0)
        proxy_idx = self.proxy_model.mapFromSource(src_idx)
        if not proxy_idx.isValid():
            if hasattr(self, "search_edit"):
                self.search_edit.setText("")
            if hasattr(self, "combo_class_filter"):
                self.combo_class_filter.setCurrentIndex(0)
            self._apply_search_filter()
            proxy_idx = self.proxy_model.mapFromSource(src_idx)
        if proxy_idx.isValid():
            self.table_view.selectRow(proxy_idx.row())
            self.table_view.scrollTo(proxy_idx, QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)

    def action_validate_project(self):
        """Запускает проверку целостности открытого проекта и показывает отчёт."""
        if not self.project_manager or not self.table_model:
            QtWidgets.QMessageBox.information(
                self, "Проверка проекта", "Сначала откройте папку проекта."
            )
            return

        self._commit_active_table_editor()
        self.flush_auto_save()

        def _run_validation():
            return validate_project(self.project_manager, df=self.table_model.get_dataframe())

        report = _run_validation()
        dlg = ProjectValidationDialog(
            report,
            refresh_callback=_run_validation,
            parent=self,
            is_dark=self.is_dark_theme,
        )
        dlg.jump_to_row.connect(self.select_source_row)
        dlg.exec()

    def _ensure_minimap_window(self) -> MiniMapWindow:
        if self.minimap_window is None:
            self.minimap_window = MiniMapWindow(parent=self, is_dark=self.is_dark_theme)
            self.minimap_window.object_selected.connect(self._on_minimap_object_selected)
            if os.environ.get("VISION_DISABLE_UI_STATE") != "1":
                self.minimap_window.restore_settings(QtCore.QSettings("VisionApp", "Vision"))
        return self.minimap_window

    def action_toggle_minimap(self):
        """Открывает или скрывает отдельное окно мини-карты (OSM / OTM + GeoPackage)."""
        mm = self._ensure_minimap_window()
        if mm.isVisible():
            mm.hide()
            return
        self._refresh_minimap_points(auto_fit=not bool(mm.canvas.points))
        mm.show()
        mm.raise_()
        mm.activateWindow()

    def _on_minimap_object_selected(self, source_row: int):
        self.select_source_row(source_row)

    def _refresh_minimap_points(self, auto_fit: bool = False):
        if getattr(self, "minimap_window", None) is None:
            return
        if not self.project_manager or not self.table_model:
            self.minimap_window.set_points([], "Проект не открыт", auto_fit=False)
            return
        df_now = self.table_model.get_dataframe()
        pts, source_label = self.project_manager.get_map_points(df_now)
        self.minimap_window.set_points(pts, source_label, auto_fit=auto_fit)
        if 0 <= self._current_row_idx < self.table_model.rowCount():
            self.minimap_window.set_selected_row(self._current_row_idx)

    def _apply_saved_table_column_widths(self):
        if not self.table_model or not getattr(self, "_saved_col_widths", None):
            return
        for col_idx, col_name in enumerate(self.table_model._columns):
            w = self._saved_col_widths.get(col_name)
            if isinstance(w, int) and w >= 35:
                self.table_view.setColumnWidth(col_idx, w)

    def _record_recent_project(
        self, project_dir: Path, settings: Optional[QtCore.QSettings] = None
    ):
        if settings is None:
            settings = QtCore.QSettings("VisionApp", "Vision")
        p_str = str(Path(project_dir).resolve())
        settings.setValue("last_project_dir", p_str)
        raw = settings.value("recent_projects", "[]")
        try:
            items = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        except Exception:
            items = []
        cleaned = [p_str]
        for it in items:
            s_it = str(it).strip()
            if s_it and s_it not in cleaned and Path(s_it).is_dir():
                cleaned.append(s_it)
            if len(cleaned) >= 8:
                break
        settings.setValue("recent_projects", json.dumps(cleaned, ensure_ascii=False))
        self._rebuild_recent_projects_menu(settings)

    def _rebuild_recent_projects_menu(self, settings: Optional[QtCore.QSettings] = None):
        if not hasattr(self, "menu_recent_projects"):
            return
        self.menu_recent_projects.clear()
        if settings is None:
            if os.environ.get("VISION_DISABLE_UI_STATE") == "1":
                act_empty = self.menu_recent_projects.addAction("Список отключён")
                act_empty.setEnabled(False)
                return
            settings = QtCore.QSettings("VisionApp", "Vision")

        raw = settings.value("recent_projects", "[]")
        try:
            items = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        except Exception:
            items = []

        valid_items = [str(p) for p in items if str(p).strip() and Path(str(p)).is_dir()]
        if not valid_items:
            act_empty = self.menu_recent_projects.addAction("Список пуст")
            act_empty.setEnabled(False)
            return

        for p_str in valid_items[:8]:
            p_obj = Path(p_str)
            act = self.menu_recent_projects.addAction(f"{p_obj.name}  ({p_str})")
            act.triggered.connect(lambda _checked=False, target=p_obj: self.load_project(target))

        self.menu_recent_projects.addSeparator()
        act_clear = self.menu_recent_projects.addAction("Очистить список недавних проектов")
        act_clear.triggered.connect(lambda: self._clear_recent_projects(settings))

    def _clear_recent_projects(self, settings: Optional[QtCore.QSettings] = None):
        if settings is None:
            settings = QtCore.QSettings("VisionApp", "Vision")
        settings.setValue("recent_projects", "[]")
        self._rebuild_recent_projects_menu(settings)

    def save_ui_state(self, settings: Optional[QtCore.QSettings] = None):
        """Сохраняет геометрию главного окна, панелей, ширины столбцов и настройки 3D-просмотра."""
        if settings is None:
            settings = QtCore.QSettings("VisionApp", "Vision")
        settings.setValue("main_window_geometry", self.saveGeometry())
        settings.setValue("main_window_state", self.saveState())
        if hasattr(self, "h_splitter_bottom"):
            settings.setValue("bottom_splitter_state", self.h_splitter_bottom.saveState())

        col_widths = dict(getattr(self, "_saved_col_widths", {}))
        if self.table_model is not None:
            for idx, col_name in enumerate(self.table_model._columns):
                w = self.table_view.columnWidth(idx)
                if w >= 35:
                    col_widths[col_name] = int(w)
        self._saved_col_widths = col_widths
        settings.setValue("table_column_widths", json.dumps(col_widths, ensure_ascii=False))

        if getattr(self, "point_cloud_view", None) is not None:
            pcv = self.point_cloud_view
            settings.setValue("pc_color_mode", pcv.combo_color.currentIndex())
            settings.setValue("pc_point_size", int(pcv.point_size))
            settings.setValue("pc_grid_enabled", bool(pcv.chk_grid.isChecked()))
            settings.setValue("pc_grid_step_idx", pcv.combo_grid_step.currentIndex())

        if getattr(self, "current_project_dir", None) is not None:
            settings.setValue("last_project_dir", str(self.current_project_dir))

        if getattr(self, "minimap_window", None) is not None:
            self.minimap_window.save_settings(settings)

    def restore_ui_state(self, settings: Optional[QtCore.QSettings] = None) -> bool:
        """Восстанавливает сохранённое состояние интерфейса и проверяет видимость на экране."""
        if settings is None:
            settings = QtCore.QSettings("VisionApp", "Vision")

        restored_any = False
        geom = settings.value("main_window_geometry")
        if isinstance(geom, QtCore.QByteArray) and not geom.isEmpty():
            if self.restoreGeometry(geom):
                screens = QtGui.QGuiApplication.screens()
                win_rect = self.frameGeometry()
                visible_on_any = any(s.availableGeometry().intersects(win_rect) for s in screens) if screens else True
                if not visible_on_any:
                    self._init_window_geometry()
                else:
                    restored_any = True

        state = settings.value("main_window_state")
        if isinstance(state, QtCore.QByteArray) and not state.isEmpty():
            if self.restoreState(state):
                restored_any = True

        split_state = settings.value("bottom_splitter_state")
        if hasattr(self, "h_splitter_bottom") and isinstance(split_state, QtCore.QByteArray) and not split_state.isEmpty():
            self.h_splitter_bottom.restoreState(split_state)

        raw_widths = settings.value("table_column_widths", "")
        if isinstance(raw_widths, str) and raw_widths.strip():
            try:
                parsed = json.loads(raw_widths)
                if isinstance(parsed, dict):
                    self._saved_col_widths = {str(k): int(v) for k, v in parsed.items() if isinstance(v, (int, float))}
                    self._apply_saved_table_column_widths()
            except Exception:
                pass

        if getattr(self, "point_cloud_view", None) is not None:
            pcv = self.point_cloud_view
            try:
                c_idx = settings.value("pc_color_mode")
                if c_idx is not None:
                    ci = int(c_idx)
                    if 0 <= ci < pcv.combo_color.count():
                        pcv.combo_color.setCurrentIndex(ci)
            except Exception:
                pass
            try:
                pt_sz = settings.value("pc_point_size")
                if pt_sz is not None:
                    pcv.set_point_size(int(pt_sz))
            except Exception:
                pass
            try:
                g_step = settings.value("pc_grid_step_idx")
                if g_step is not None:
                    gi = int(g_step)
                    if 0 <= gi < pcv.combo_grid_step.count():
                        pcv.combo_grid_step.setCurrentIndex(gi)
            except Exception:
                pass
            try:
                g_en = settings.value("pc_grid_enabled")
                if g_en is not None:
                    pcv.chk_grid.setChecked(str(g_en).lower() in ("true", "1", "yes"))
            except Exception:
                pass

        if restored_any:
            self._ui_state_restored = True
        return restored_any

    def _on_update_ready_to_restart(self):
        QtCore.QTimer.singleShot(0, self.close)
        QtCore.QTimer.singleShot(150, QtWidgets.QApplication.quit)

    def _return_focus_to_navigation(self, _text: str = ""):
        """После подтверждения или отмены ввода возвращает фокус в таблицу для навигации стрелками и WASD."""
        for attr in ("insp_species", "insp_habitus", "insp_crown_defects", "insp_stem_defects"):
            dd = getattr(self, attr, None)
            if isinstance(dd, EditableDropdown):
                dd._hide_completer_popup()
                if dd.view() is not None and dd.view().isVisible():
                    dd.hidePopup()
        self.flush_auto_save()
        if hasattr(self, "table_view") and self.table_view is not None:
            self.table_view.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)
        else:
            self.setFocus()

    def _focus_species_input(self):
        """Быстрый переход фокуса к полю Порода (вид) с выделением текста для мгновенной замены."""
        if not hasattr(self, "insp_species") or self._current_row_idx < 0:
            return
        le = self.insp_species.lineEdit()
        self.insp_species.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)
        if le is not None:
            le.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)
            le.selectAll()

    def _focus_diam_input(self):
        """Быстрый переход фокуса к полю Диаметр ствола (на 1.3 м)."""
        if not hasattr(self, "insp_diam") or self._current_row_idx < 0:
            return
        self.insp_diam.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)
        self.insp_diam.selectAll()

    def _focus_status_input(self):
        """Быстрый переход фокуса к списку Состояние с открытием вариантов."""
        if not hasattr(self, "insp_status") or self._current_row_idx < 0:
            return
        self.insp_status.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)
        self.insp_status.showPopup()

    def _focus_search_input(self):
        """Быстрый переход фокуса к строке поиска (Ctrl+F)."""
        if not hasattr(self, "search_edit"):
            return
        self.search_edit.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)
        self.search_edit.selectAll()

    def _event_to_canonical_key(self, event: QtGui.QKeyEvent) -> str:
        """Преобразует событие клавиши в каноническое сочетание (учитывает EN/RU раскладки и nativeVirtualKey)."""
        key = event.key()
        mods = event.modifiers() & (
            QtCore.Qt.KeyboardModifier.ControlModifier
            | QtCore.Qt.KeyboardModifier.AltModifier
            | QtCore.Qt.KeyboardModifier.ShiftModifier
            | QtCore.Qt.KeyboardModifier.MetaModifier
        )
        base = None
        txt = (event.text() or "").strip()
        if len(txt) == 1 and txt.upper() in RU_TO_EN_KEY_MAP:
            base = RU_TO_EN_KEY_MAP[txt.upper()]
        elif not mods and len(txt) == 1 and txt in ("[", "]", ";", "'", ",", ".", "/", "=", "-"):
            base = txt
        if base is None:
            nv = event.nativeVirtualKey() if hasattr(event, "nativeVirtualKey") else 0
            if nv in _VK_TO_EN_KEY:
                base = _VK_TO_EN_KEY[nv]

        if base is not None:
            parts: List[str] = []
            if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
                parts.append("Ctrl")
            if mods & QtCore.Qt.KeyboardModifier.AltModifier:
                parts.append("Alt")
            if mods & QtCore.Qt.KeyboardModifier.ShiftModifier and base.isalpha():
                parts.append("Shift")
            return normalize_key_sequence("+".join(parts + [base]))

        if key in (
            QtCore.Qt.Key.Key_Control,
            QtCore.Qt.Key.Key_Shift,
            QtCore.Qt.Key.Key_Alt,
            QtCore.Qt.Key.Key_Meta,
            QtCore.Qt.Key.Key_unknown,
        ):
            return ""
        comb = QtCore.QKeyCombination(mods, QtCore.Qt.Key(key))
        raw = QtGui.QKeySequence(comb).toString(QtGui.QKeySequence.SequenceFormat.PortableText)
        return normalize_key_sequence(raw)

    def _handle_russian_wasd(self, event: QtGui.QKeyEvent) -> bool:
        """Обрабатывает навигацию клавишами Ц/Ы/Ф/В (физические W/S/A/D) в русской раскладке."""
        if self._is_text_input_focused():
            return False
        mods = event.modifiers()
        if mods & (
            QtCore.Qt.KeyboardModifier.ControlModifier
            | QtCore.Qt.KeyboardModifier.AltModifier
            | QtCore.Qt.KeyboardModifier.MetaModifier
        ):
            return False
        key = event.key()
        txt = (event.text() or "").lower()
        nv = event.nativeVirtualKey() if hasattr(event, "nativeVirtualKey") else 0
        if key in (0x0426, 0x0446) or txt == "ц" or nv == ord("W"):
            self.select_prev_tree()
            return True
        if key in (0x042B, 0x044B) or txt == "ы" or nv == ord("S"):
            self.select_next_tree()
            return True
        if key in (0x0424, 0x0444) or txt == "ф" or nv == ord("A"):
            if getattr(self, "photo_view", None):
                self.photo_view.prev_photo()
            return True
        if key in (0x0412, 0x0432) or txt == "в" or nv == ord("D"):
            if getattr(self, "photo_view", None):
                self.photo_view.next_photo()
            return True
        return False

    def _widget_belongs_to_app(self, obj: QtCore.QObject) -> bool:
        if not isinstance(obj, QtWidgets.QWidget):
            return False
        top = obj.window()
        allowed = [self]
        if getattr(self, "dock_cloud", None) is not None:
            allowed.append(self.dock_cloud)
        if getattr(self, "dock_photo", None) is not None:
            allowed.append(self.dock_photo)
        if getattr(self, "minimap_window", None) is not None:
            allowed.append(self.minimap_window)
        return top in allowed

    def _handle_app_key_press(self, watched: QtCore.QObject, event: QtGui.QKeyEvent) -> bool:
        if QtWidgets.QApplication.activeModalWidget() is not None:
            return False
        if not self._widget_belongs_to_app(watched):
            return False

        key = event.key()
        mods = event.modifiers()
        has_ctrl = bool(mods & QtCore.Qt.KeyboardModifier.ControlModifier)
        has_alt = bool(mods & QtCore.Qt.KeyboardModifier.AltModifier)
        has_shift = bool(mods & QtCore.Qt.KeyboardModifier.ShiftModifier)
        has_meta = bool(mods & QtCore.Qt.KeyboardModifier.MetaModifier)
        fw = QtWidgets.QApplication.focusWidget()

        if QtWidgets.QApplication.activePopupWidget() is not None:
            return False
        if hasattr(self, "table_view") and self.table_view.state() == QtWidgets.QAbstractItemView.State.EditingState:
            return False

        canon = self._event_to_canonical_key(event)
        if canon == "Ctrl+F" and not has_alt and not has_meta:
            self._focus_search_input()
            return True

        # Обработка Enter / Esc в обычных полях инспектора и поиска (EditableDropdown обрабатывает сам)
        if fw is not None and isinstance(fw, QtWidgets.QAbstractSpinBox):
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                try:
                    fw.interpretText()
                except Exception:
                    pass
                self._return_focus_to_navigation()
                return True
            if key == QtCore.Qt.Key.Key_Escape:
                self._return_focus_to_navigation()
                return True
            return False

        if fw is not None and isinstance(fw, QtWidgets.QComboBox) and not isinstance(fw, EditableDropdown):
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                self._return_focus_to_navigation()
                return True
            if key == QtCore.Qt.Key.Key_Escape:
                if fw.view() is not None and fw.view().isVisible():
                    fw.hidePopup()
                else:
                    self._return_focus_to_navigation()
                return True
            return False

        if fw is getattr(self, "insp_comment", None):
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                if has_shift or has_ctrl:
                    return False
                self._return_focus_to_navigation()
                return True
            if key == QtCore.Qt.Key.Key_Escape:
                self._return_focus_to_navigation()
                return True
            return False

        if fw is getattr(self, "search_edit", None):
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                self._commit_search_to_navigation()
                return True
            if key == QtCore.Qt.Key.Key_Escape:
                if self.search_edit.text():
                    self.search_edit.setText("")
                    self._apply_search_filter()
                self._return_focus_to_navigation()
                return True
            return False

        if self._is_text_input_focused():
            return False

        if isinstance(fw, QtWidgets.QSlider):
            if key == QtCore.Qt.Key.Key_Escape:
                self._return_focus_to_navigation()
                return True
            if key in (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down, QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_Right):
                return False

        if has_ctrl and not has_alt and not has_meta:
            if canon == "Ctrl+Z":
                self.point_cloud_view.undo_eraser()
                return True
            if canon in ("Ctrl+Y", "Ctrl+Shift+Z"):
                self.point_cloud_view.redo_eraser()
                return True
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                self._focus_status_input()
                return True

        if not has_ctrl and not has_alt and not has_meta:
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                if isinstance(fw, QtWidgets.QAbstractButton):
                    return False
                if has_shift:
                    self._focus_diam_input()
                    return True
                self._focus_species_input()
                return True

            if key == QtCore.Qt.Key.Key_Escape:
                if getattr(self.point_cloud_view, "eraser_active", False):
                    self.point_cloud_view.btn_eraser.setChecked(False)
                elif getattr(self.point_cloud_view, "ruler_active", False):
                    self.point_cloud_view.btn_measure_ruler.setChecked(False)
                self._return_focus_to_navigation()
                return True

            if key == QtCore.Qt.Key.Key_Up or canon == "W":
                self.select_prev_tree()
                return True
            if key == QtCore.Qt.Key.Key_Down or canon == "S":
                self.select_next_tree()
                return True
            if key == QtCore.Qt.Key.Key_Left or canon == "A":
                if getattr(self, "photo_view", None):
                    self.photo_view.prev_photo()
                return True
            if key == QtCore.Qt.Key.Key_Right or canon == "D":
                if getattr(self, "photo_view", None):
                    self.photo_view.next_photo()
                return True
            if key == QtCore.Qt.Key.Key_PageUp:
                self.select_tree_offset(-10)
                return True
            if key == QtCore.Qt.Key.Key_PageDown:
                self.select_tree_offset(10)
                return True
            if key == QtCore.Qt.Key.Key_Home:
                self.select_first_tree()
                return True
            if key == QtCore.Qt.Key.Key_End:
                self.select_last_tree()
                return True

            if canon == "E":
                self.point_cloud_view.btn_eraser.toggle()
                return True
            if canon == "[":
                if getattr(self.point_cloud_view, "eraser_active", False):
                    val = max(0.02, round(self.point_cloud_view.eraser_radius - 0.02, 2))
                    self.point_cloud_view.spin_eraser_radius.setValue(val)
                else:
                    self.point_cloud_view.set_point_size(self.point_cloud_view.point_size - 1)
                return True
            if canon == "]":
                if getattr(self.point_cloud_view, "eraser_active", False):
                    val = min(2.00, round(self.point_cloud_view.eraser_radius + 0.02, 2))
                    self.point_cloud_view.spin_eraser_radius.setValue(val)
                else:
                    self.point_cloud_view.set_point_size(self.point_cloud_view.point_size + 1)
                return True

        if canon:
            binding = self.find_custom_binding(canon)
            if binding is not None:
                self._apply_custom_binding(binding)
                return True

        return False

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.KeyPress:
            if self._handle_app_key_press(watched, event):
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if self._handle_russian_wasd(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QtGui.QCloseEvent):
        if getattr(self, "_update_check_timer", None) is not None:
            self._update_check_timer.stop()
        if getattr(self, "_auto_save_timer", None) is not None:
            self._auto_save_timer.stop()
        if getattr(self, "_search_timer", None) is not None:
            self._search_timer.stop()

        if getattr(self, "_skip_close_prompt_on_restart", False):
            self._skip_close_prompt_on_restart = False
        else:
            self._commit_active_table_editor()
            has_table_changes = bool(self.table_model and self.table_model.is_dirty)
            has_pc_changes = bool(
                getattr(self, "point_cloud_view", None)
                and self.point_cloud_view.has_unsaved_changes()
            )

            if has_table_changes or has_pc_changes:
                if getattr(self, "auto_save_enabled", False):
                    if not self.action_save_changes(show_dialog=False, show_error_dialog=True):
                        event.ignore()
                        return
                else:
                    res = self._prompt_unsaved_changes(
                        "Несохраненные изменения",
                        "В проекте есть несохраненные изменения.\nСохранить их перед выходом из программы?",
                    )
                    if res == QtWidgets.QMessageBox.StandardButton.Save:
                        if not self.action_save_changes(show_dialog=False, show_error_dialog=True):
                            event.ignore()
                            return
                    elif res == QtWidgets.QMessageBox.StandardButton.Discard:
                        if getattr(self, "point_cloud_view", None):
                            self.point_cloud_view.discard_unsaved_changes()
                        if self.table_model:
                            self.table_model.is_dirty = False
                    else:
                        event.ignore()
                        return

        if os.environ.get("VISION_DISABLE_UI_STATE") != "1":
            try:
                self.save_ui_state()
            except Exception:
                pass

        if getattr(self, "minimap_window", None) is not None:
            try:
                self.minimap_window.shutdown()
                self.minimap_window.close()
            except Exception:
                pass

        if getattr(self, "_update_worker", None) is not None:
            try:
                if self._update_worker.isRunning():
                    self._update_worker.wait(1500)
            except (RuntimeError, Exception):
                pass
            self._update_worker = None

        if getattr(self, "point_cloud_view", None) and hasattr(self.point_cloud_view, "plotter"):
            try:
                self.point_cloud_view.plotter.close()
            except Exception:
                pass

        event.accept()


def main():
    # Настройка масштабирования High-DPI для Windows
    if hasattr(QtCore.Qt, "HighDpiScaleFactorRoundingPolicy"):
        QtWidgets.QApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("PhotoTree Vision")

    initial_dir = sys.argv[1] if len(sys.argv) > 1 else None
    window = VisionMainWindow(initial_dir)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
