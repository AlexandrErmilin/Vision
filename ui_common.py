"""
Общие компоненты пользовательского интерфейса и стили оформления для PhotoTree Vision.
Содержит стили тем оформления (тёмная и светлая) и общие виджеты интерфейса.
"""

from typing import Optional
from PyQt6 import QtWidgets, QtCore, QtGui

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #16171d;
    color: #e0e1dd;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 9.5pt;
}

QMenuBar {
    background-color: #1f2029;
    color: #e0e1dd;
    border-bottom: 1px solid #2d2f3d;
}
QMenuBar::item:selected {
    background-color: #3a86ff;
    color: #ffffff;
}
QMenu {
    background-color: #1f2029;
    color: #e0e1dd;
    border: 1px solid #2d2f3d;
}
QMenu::item:selected {
    background-color: #3a86ff;
    color: #ffffff;
}

QToolBar {
    background-color: #1f2029;
    border-bottom: 1px solid #2d2f3d;
    spacing: 6px;
    padding: 4px;
}

QSplitter::handle {
    background-color: #2b2d3c;
}
QSplitter::handle:hover {
    background-color: #3a86ff;
}

QTableView {
    background-color: #1a1b23;
    alternate-background-color: #1e1f29;
    gridline-color: #2b2d3c;
    border: 1px solid #2b2d3c;
    selection-background-color: #3a86ff;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #232533;
    color: #edf2f4;
    padding: 5px;
    border: 1px solid #2b2d3c;
    font-weight: bold;
}

QPushButton {
    background-color: #272936;
    color: #edf2f4;
    border: 1px solid #3d405b;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #3a86ff;
    color: #ffffff;
    border-color: #3a86ff;
}
QPushButton:pressed {
    background-color: #2660c4;
}
QPushButton:disabled {
    background-color: #1a1b23;
    color: #555870;
    border-color: #2b2d3c;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    background-color: #1e1f29;
    color: #edf2f4;
    border: 1px solid #3d405b;
    border-radius: 3px;
    padding: 3px 6px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {
    border: 1px solid #3a86ff;
}

QSpinBox, QDoubleSpinBox {
    padding-right: 22px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid #3d405b;
    border-bottom: 1px solid #3d405b;
    background: #252736;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid #3d405b;
    background: #252736;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: #3a86ff;
}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background: #2660c4;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid #edf2f4;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #edf2f4;
}

QScrollBar:vertical {
    background: #16171d;
    width: 12px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #3d405b;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #3a86ff;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #16171d;
    height: 12px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #3d405b;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background: #3a86ff;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QStatusBar {
    background-color: #131418;
    color: #8d99ae;
    border-top: 1px solid #2b2d3c;
}

QGroupBox {
    border: 1px solid #2b2d3c;
    border-radius: 6px;
    margin-top: 12px;
    font-weight: bold;
    color: #3a86ff;
    padding-top: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 6px;
}

QDockWidget {
    background-color: #16171d;
    color: #edf2f4;
    border: 1px solid #2b2d3c;
}
QDockWidget::title {
    background-color: #1f2029;
    color: #edf2f4;
    text-align: left;
    padding: 6px 10px;
    border-bottom: 1px solid #2b2d3c;
    font-weight: bold;
    font-size: 10pt;
}
QDockWidget::close-button, QDockWidget::float-button {
    background-color: transparent;
    border: none;
    border-radius: 3px;
    padding: 2px;
}
QDockWidget::close-button:hover, QDockWidget::float-button:hover {
    background-color: #3a86ff;
}
QMainWindow::separator {
    background-color: #2b2d3c;
    width: 6px;
    height: 6px;
}
QMainWindow::separator:hover {
    background-color: #3a86ff;
}
QListView {
    background-color: #1e1f29;
    color: #edf2f4;
    border: 1px solid #3a86ff;
    outline: 0;
}
QListView::item {
    padding: 4px 8px;
}
QListView::item:selected {
    background-color: #3a86ff;
    color: #ffffff;
}
QListView::item:hover {
    background-color: #2b2d3c;
}
QTabWidget::pane {
    border: 1px solid #2b2d3c;
    background-color: #16171d;
}
QTabBar::tab {
    background-color: #1f2029;
    color: #adb5bd;
    border: 1px solid #2b2d3c;
    padding: 5px 12px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #272936;
    color: #ffffff;
    border-bottom-color: #272936;
    font-weight: bold;
}
QTableWidget {
    background-color: #1a1b23;
    alternate-background-color: #1e1f29;
    gridline-color: #2b2d3c;
    border: 1px solid #2b2d3c;
    color: #e0e1dd;
    selection-background-color: #3a86ff;
    selection-color: #ffffff;
}
QCheckBox {
    spacing: 6px;
}
"""

LIGHT_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #f4f6f9;
    color: #212529;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 9.5pt;
}

QMenuBar {
    background-color: #ffffff;
    color: #212529;
    border-bottom: 1px solid #dee2e6;
}
QMenuBar::item:selected {
    background-color: #1971c2;
    color: #ffffff;
}
QMenu {
    background-color: #ffffff;
    color: #212529;
    border: 1px solid #dee2e6;
}
QMenu::item:selected {
    background-color: #1971c2;
    color: #ffffff;
}

QToolBar {
    background-color: #ffffff;
    border-bottom: 1px solid #dee2e6;
    spacing: 6px;
    padding: 4px;
}

QSplitter::handle {
    background-color: #dee2e6;
}
QSplitter::handle:hover {
    background-color: #1971c2;
}

QTableView {
    background-color: #ffffff;
    alternate-background-color: #f8f9fa;
    gridline-color: #e9ecef;
    border: 1px solid #dee2e6;
    selection-background-color: #1971c2;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #e9ecef;
    color: #212529;
    padding: 5px;
    border: 1px solid #dee2e6;
    font-weight: bold;
}

QPushButton {
    background-color: #f8f9fa;
    color: #212529;
    border: 1px solid #ced4da;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #1971c2;
    color: #ffffff;
    border-color: #1971c2;
}
QPushButton:pressed {
    background-color: #1864ab;
    color: #ffffff;
}
QPushButton:disabled {
    background-color: #f1f3f5;
    color: #adb5bd;
    border-color: #dee2e6;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    background-color: #ffffff;
    color: #212529;
    border: 1px solid #ced4da;
    border-radius: 3px;
    padding: 3px 6px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {
    border: 1px solid #1971c2;
}

QSpinBox, QDoubleSpinBox {
    padding-right: 22px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid #ced4da;
    border-bottom: 1px solid #ced4da;
    background: #f1f3f5;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid #ced4da;
    background: #f1f3f5;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: #1971c2;
}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background: #1864ab;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid #212529;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #212529;
}
QSpinBox::up-button:hover QSpinBox::up-arrow, QDoubleSpinBox::up-button:hover QDoubleSpinBox::up-arrow {
    border-bottom-color: #ffffff;
}
QSpinBox::down-button:hover QSpinBox::down-arrow, QDoubleSpinBox::down-button:hover QDoubleSpinBox::down-arrow {
    border-top-color: #ffffff;
}

QScrollBar:vertical {
    background: #f1f3f5;
    width: 12px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #ced4da;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #1971c2;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #f1f3f5;
    height: 12px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #ced4da;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background: #1971c2;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QStatusBar {
    background-color: #e9ecef;
    color: #495057;
    border-top: 1px solid #dee2e6;
}

QGroupBox {
    border: 1px solid #ced4da;
    border-radius: 6px;
    margin-top: 12px;
    font-weight: bold;
    color: #1971c2;
    padding-top: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 6px;
}

QDockWidget {
    background-color: #f4f6f9;
    color: #212529;
    border: 1px solid #dee2e6;
}
QDockWidget::title {
    background-color: #e9ecef;
    color: #212529;
    text-align: left;
    padding: 6px 10px;
    border-bottom: 1px solid #dee2e6;
    font-weight: bold;
    font-size: 10pt;
}
QDockWidget::close-button, QDockWidget::float-button {
    background-color: transparent;
    border: none;
    border-radius: 3px;
    padding: 2px;
}
QDockWidget::close-button:hover, QDockWidget::float-button:hover {
    background-color: #1971c2;
}
QMainWindow::separator {
    background-color: #dee2e6;
    width: 6px;
    height: 6px;
}
QMainWindow::separator:hover {
    background-color: #1971c2;
}
QListView {
    background-color: #ffffff;
    color: #212529;
    border: 1px solid #1971c2;
    outline: 0;
}
QListView::item {
    padding: 4px 8px;
}
QListView::item:selected {
    background-color: #1971c2;
    color: #ffffff;
}
QListView::item:hover {
    background-color: #e9ecef;
}
QTabWidget::pane {
    border: 1px solid #dee2e6;
    background-color: #f4f6f9;
}
QTabBar::tab {
    background-color: #e9ecef;
    color: #495057;
    border: 1px solid #dee2e6;
    padding: 5px 12px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #212529;
    border-bottom-color: #ffffff;
    font-weight: bold;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8f9fa;
    gridline-color: #e9ecef;
    border: 1px solid #dee2e6;
    color: #212529;
    selection-background-color: #1971c2;
    selection-color: #ffffff;
}
QCheckBox {
    spacing: 6px;
}
"""


class HorizontalScrollArea(QtWidgets.QScrollArea):
    """
    Горизонтально прокручиваемая панель инструментов без рамок и без вертикального скролла.
    Обеспечивает плавное масштабирование на экранах любого разрешения (от 1366x768 до 4K),
    позволяя прокручивать кнопки колесом мыши, тачпадом или перетаскиванием при уменьшении ширины.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.set_dark_theme(True)

    def set_dark_theme(self, is_dark: bool):
        """Централизованное переключение QSS-стиля горизонтального скроллбара."""
        if is_dark:
            self.setStyleSheet("""
                QScrollArea { border: none; background: transparent; }
                QScrollBar:horizontal { height: 8px; background: #16171d; margin: 0px; border-radius: 4px; }
                QScrollBar::handle:horizontal { background: #3d405b; border-radius: 4px; min-width: 44px; }
                QScrollBar::handle:horizontal:hover { background: #3a86ff; }
                QScrollBar::handle:horizontal:pressed { background: #4895ef; }
                QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; height: 0px; }
                QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
            """)
        else:
            self.setStyleSheet("""
                QScrollArea { border: none; background: transparent; }
                QScrollBar:horizontal { height: 8px; background: #e9ecef; margin: 0px; border-radius: 4px; }
                QScrollBar::handle:horizontal { background: #adb5bd; border-radius: 4px; min-width: 44px; }
                QScrollBar::handle:horizontal:hover { background: #228be6; }
                QScrollBar::handle:horizontal:pressed { background: #1c7ed6; }
                QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; height: 0px; }
                QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }
            """)

    def setWidget(self, widget: QtWidgets.QWidget):
        super().setWidget(widget)
        if widget is not None:
            self._install_wheel_filter_recursive(widget)

    def _install_wheel_filter_recursive(self, w: QtCore.QObject):
        """Рекурсивно устанавливает фильтр колеса мыши на виджет и все его дочерние элементы."""
        try:
            w.installEventFilter(self)
        except Exception:
            pass
        for child in w.children():
            if isinstance(child, QtWidgets.QWidget):
                self._install_wheel_filter_recursive(child)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Перехватывает колесо мыши над дочерними виджетами панели, не мешая активным спинбоксам/слайдерам."""
        if event.type() == QtCore.QEvent.Type.Wheel:
            w = watched if isinstance(watched, QtWidgets.QWidget) else None
            while w is not None and w is not self:
                if isinstance(w, (QtWidgets.QAbstractSpinBox, QtWidgets.QSlider)) and w.hasFocus():
                    return False
                if isinstance(w, QtWidgets.QComboBox) and w.view() is not None and w.view().isVisible():
                    return False
                w = w.parentWidget()

            delta_y = event.angleDelta().y() or event.pixelDelta().y()
            delta_x = event.angleDelta().x() or event.pixelDelta().x()
            if abs(delta_x) > abs(delta_y):
                delta = -delta_x
            else:
                delta = -delta_y

            if delta != 0:
                sb = self.horizontalScrollBar()
                if sb.maximum() > 0:
                    step = delta if abs(delta) < 60 else (delta // 2)
                    sb.setValue(sb.value() + step)
                    return True
        return super().eventFilter(watched, event)

    def wheelEvent(self, event: QtGui.QWheelEvent):
        delta_y = event.angleDelta().y() or event.pixelDelta().y()
        delta_x = event.angleDelta().x() or event.pixelDelta().x()
        if abs(delta_x) > abs(delta_y):
            delta = -delta_x
        else:
            delta = -delta_y

        if delta != 0:
            sb = self.horizontalScrollBar()
            step = delta if abs(delta) < 60 else (delta // 2)
            sb.setValue(sb.value() + step)
            event.accept()
        else:
            super().wheelEvent(event)


class RussianPrefixCompleter(QtWidgets.QCompleter):
    """
    Автодополнение строго по началу строки (MatchStartsWith) без учета регистра
    и с эквивалентностью русских букв 'е' и 'ё'.
    Фильтрация модели выполняется напрямую в setCompletionPrefix, чтобы показывать
    всех равноправных кандидатов (например, и 'Берёза', и 'Бересклет' для 'бере').
    """
    def __init__(self, items=None, parent=None):
        clean_items = [str(it).strip() for it in (items or []) if str(it).strip()]
        self._raw_items = clean_items
        self._last_prefix = ""
        self._model = QtCore.QStringListModel(clean_items, parent)
        super().__init__(self._model, parent)
        self.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterMode(QtCore.Qt.MatchFlag.MatchStartsWith)
        self.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)

    @staticmethod
    def _norm(text: str) -> str:
        return str(text or "").strip().lower().replace("ё", "е")

    def find_matches(self, prefix: str):
        """Возвращает все элементы списка, начинающиеся с prefix (с учётом е/ё)."""
        norm_p = self._norm(prefix)
        if not norm_p:
            return []
        return [it for it in self._raw_items if self._norm(it).startswith(norm_p)]

    def best_match(self, prefix: str) -> Optional[str]:
        """Возвращает первое точное или префиксное совпадение для мгновенного подставления."""
        matches = self.find_matches(prefix)
        return matches[0] if matches else None

    def set_items(self, items):
        clean_items = [str(it).strip() for it in (items or []) if str(it).strip()]
        self._raw_items = clean_items
        if self._last_prefix:
            self._model.setStringList(self.find_matches(self._last_prefix))
        else:
            self._model.setStringList(clean_items)

    def setCompletionPrefix(self, prefix: str):
        self._last_prefix = str(prefix or "")
        if self._last_prefix:
            self._model.setStringList(self.find_matches(self._last_prefix))
        else:
            self._model.setStringList(list(self._raw_items))
        super().setCompletionPrefix("")

    def completionPrefix(self) -> str:
        return self._last_prefix

    def splitPath(self, path: str):
        return [""]


class EditableDropdown(QtWidgets.QComboBox):
    """
    Выпадающий список с возможностью как выбора предустановленных значений из справочника,
    так и свободного ввода произвольного пользовательского текста.
    Работает как в стандартных Windows-комбобоксах:
    - мгновенное подставление первого совпадения с выделением суффикса;
    - перехват клавиатуры открытого попапа (Backspace, Delete, Вверх/Вниз, Enter, Esc, допечатка);
    - навигация стрелками Вверх/Вниз по списку подсказок и фиксация по Enter.
    """
    textChanged = QtCore.pyqtSignal(str)
    editingCommitted = QtCore.pyqtSignal(str)
    editingCancelled = QtCore.pyqtSignal()

    def __init__(self, items=None, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)
        super().setCompleter(None)

        self._items = []
        self._has_inline_selection: bool = False
        self._applying_edit: bool = False

        self._completer = RussianPrefixCompleter([], self)
        self._completer.setWidget(self)
        self._completer.activated.connect(self._on_completer_activated)

        if items is not None:
            self.set_items(items)
        self.currentTextChanged.connect(self._on_current_text_changed)
        self.activated.connect(self._on_combo_activated)

        le = self.lineEdit()
        if le is not None:
            le.setCompleter(None)
            le.setClearButtonEnabled(True)
            le.installEventFilter(self)
            le.textEdited.connect(self._on_line_edit_text_edited)
        if self.view() is not None:
            self.view().installEventFilter(self)
        popup = self._completer.popup()
        if popup is not None:
            popup.installEventFilter(self)

    def completer(self):
        return self._completer

    def _hide_completer_popup(self):
        popup = self._completer.popup() if getattr(self, "_completer", None) else None
        if popup is not None and popup.isVisible():
            popup.hide()

    def _show_popup_for_prefix(self, prefix: str, highlight_first: bool = True):
        le = self.lineEdit()
        if not prefix or not self._completer or le is None:
            self._hide_completer_popup()
            return
        self._completer.setCompletionPrefix(prefix)
        if self._completer.completionCount() <= 0:
            self._hide_completer_popup()
            return

        had_sel = le.hasSelectedText()
        sel_start = le.selectionStart()
        sel_len = len(le.selectedText())
        expected_text = le.text()

        self._completer.complete()
        popup = self._completer.popup()
        if popup is not None and popup.model() and popup.model().rowCount() > 0:
            sm = popup.selectionModel()
            if sm is not None:
                sm.blockSignals(True)
                if highlight_first:
                    popup.setCurrentIndex(popup.model().index(0, 0))
                else:
                    popup.clearSelection()
                    popup.setCurrentIndex(QtCore.QModelIndex())
                sm.blockSignals(False)

        if had_sel and sel_start >= 0 and sel_len > 0:
            if le.text() != expected_text:
                le.blockSignals(True)
                le.setText(expected_text)
                le.blockSignals(False)
            le.setSelection(sel_start, sel_len)
            self._has_inline_selection = True

    def _on_completer_activated(self, text: str):
        self._has_inline_selection = False
        chosen = str(text or "")
        le = self.lineEdit()
        if le is not None:
            self._applying_edit = True
            try:
                le.blockSignals(True)
                le.setText(chosen)
                le.setCursorPosition(len(chosen))
                le.blockSignals(False)
            finally:
                self._applying_edit = False
        self._hide_completer_popup()
        self.textChanged.emit(chosen)
        self.editingCommitted.emit(chosen)

    def _on_combo_activated(self, _index: int):
        """Завершает выбор значения из раскрывающегося списка и возвращает фокус навигации."""
        self._has_inline_selection = False
        self._hide_completer_popup()
        le = self.lineEdit()
        if le is not None:
            le.setCursorPosition(len(le.text()))
        self.editingCommitted.emit(self.text())

    def _move_popup_selection(self, delta: int):
        popup = self._completer.popup() if self._completer else None
        le = self.lineEdit()
        if popup is None or not popup.isVisible() or not popup.model() or le is None:
            return
        rows = popup.model().rowCount()
        if rows <= 0:
            return
        cur = popup.currentIndex()
        if not cur.isValid():
            next_row = 0 if delta > 0 else rows - 1
        else:
            next_row = (cur.row() + delta) % rows
        idx = popup.model().index(next_row, 0)
        sm = popup.selectionModel()
        if sm is not None:
            sm.blockSignals(True)
            popup.setCurrentIndex(idx)
            popup.scrollTo(idx)
            sm.blockSignals(False)
        chosen = str(idx.data() or "").strip()
        if chosen:
            self._has_inline_selection = False
            self._applying_edit = True
            try:
                le.blockSignals(True)
                le.setText(chosen)
                le.setCursorPosition(len(chosen))
                le.blockSignals(False)
            finally:
                self._applying_edit = False
            self.textChanged.emit(chosen)

    def _do_backspace(self, mods) -> bool:
        le = self.lineEdit()
        if le is None:
            return False
        if self._has_inline_selection and le.hasSelectedText() and le.selectionStart() > 0:
            prefix = le.text()[:le.selectionStart()]
            if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
                trimmed = prefix.rstrip()
                space_idx = trimmed.rfind(" ")
                new_text = trimmed[:space_idx + 1] if space_idx >= 0 else ""
            else:
                new_text = prefix[:-1]
            self._has_inline_selection = False
            self._applying_edit = True
            try:
                le.blockSignals(True)
                le.setText(new_text)
                le.setCursorPosition(len(new_text))
                le.blockSignals(False)
            finally:
                self._applying_edit = False
            self._show_popup_for_prefix(new_text, highlight_first=False)
            self.textChanged.emit(new_text)
            return True

        self._has_inline_selection = False
        self._applying_edit = True
        try:
            le.blockSignals(True)
            try:
                if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
                    le.cursorWordBackward(True)
                le.backspace()
            finally:
                le.blockSignals(False)
        finally:
            self._applying_edit = False
        new_text = le.text()
        self._show_popup_for_prefix(new_text, highlight_first=False)
        self.textChanged.emit(new_text)
        return True

    def _do_delete(self) -> bool:
        le = self.lineEdit()
        if le is None:
            return False
        self._has_inline_selection = False
        self._applying_edit = True
        try:
            le.blockSignals(True)
            try:
                le.del_()
            finally:
                le.blockSignals(False)
        finally:
            self._applying_edit = False
        new_text = le.text()
        self._show_popup_for_prefix(new_text, highlight_first=False)
        self.textChanged.emit(new_text)
        return True

    def _commit_enter(self) -> bool:
        le = self.lineEdit()
        if le is None:
            return False
        popup = self._completer.popup() if self._completer else None
        if popup is not None and popup.isVisible():
            idx = popup.currentIndex()
            if idx.isValid():
                chosen = str(idx.data() or "").strip()
                if chosen:
                    self._applying_edit = True
                    try:
                        le.blockSignals(True)
                        le.setText(chosen)
                        le.setCursorPosition(len(chosen))
                        le.blockSignals(False)
                    finally:
                        self._applying_edit = False
            popup.hide()
        if self.view() is not None and self.view().isVisible():
            self.hidePopup()
        self._has_inline_selection = False
        le.setCursorPosition(len(le.text()))
        self.textChanged.emit(le.text())
        self.editingCommitted.emit(le.text())
        return True

    def _handle_key_event(self, event, from_popup: bool) -> bool:
        le = self.lineEdit()
        if le is None:
            return False
        key = event.key()
        mods = event.modifiers()
        popup = self._completer.popup() if self._completer else None

        if key == QtCore.Qt.Key.Key_Backspace:
            return self._do_backspace(mods)
        if key == QtCore.Qt.Key.Key_Delete:
            return self._do_delete()
        if key in (QtCore.Qt.Key.Key_Down, QtCore.Qt.Key.Key_PageDown):
            step = 1 if key == QtCore.Qt.Key.Key_Down else 5
            if popup is not None and popup.isVisible():
                self._move_popup_selection(step)
                return True
            if key == QtCore.Qt.Key.Key_Down:
                prefix = (
                    le.text()[:le.selectionStart()]
                    if (self._has_inline_selection and le.hasSelectedText())
                    else le.text()
                )
                if prefix.strip() and self._completer and self._completer.find_matches(prefix):
                    self._show_popup_for_prefix(prefix, highlight_first=True)
                else:
                    self.showPopup()
                return True
            return False
        if key in (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_PageUp):
            step = -1 if key == QtCore.Qt.Key.Key_Up else -5
            if popup is not None and popup.isVisible():
                self._move_popup_selection(step)
                return True
            return False
        if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            return self._commit_enter()
        if key == QtCore.Qt.Key.Key_Tab:
            if popup is not None and popup.isVisible():
                idx = popup.currentIndex()
                if idx.isValid():
                    chosen = str(idx.data() or "").strip()
                    if chosen:
                        self._applying_edit = True
                        try:
                            le.blockSignals(True)
                            le.setText(chosen)
                            le.setCursorPosition(len(chosen))
                            le.blockSignals(False)
                        finally:
                            self._applying_edit = False
                        self._has_inline_selection = False
                        self.textChanged.emit(chosen)
                popup.hide()
            elif self._has_inline_selection:
                self._has_inline_selection = False
                le.setCursorPosition(len(le.text()))
                self.textChanged.emit(le.text())
            return False
        if key == QtCore.Qt.Key.Key_Escape:
            if popup is not None and popup.isVisible():
                popup.hide()
                if self._has_inline_selection and le.hasSelectedText() and le.selectionStart() >= 0:
                    prefix = le.text()[:le.selectionStart()]
                    self._has_inline_selection = False
                    self._applying_edit = True
                    try:
                        le.blockSignals(True)
                        le.setText(prefix)
                        le.setCursorPosition(len(prefix))
                        le.blockSignals(False)
                    finally:
                        self._applying_edit = False
                    self.textChanged.emit(prefix)
                return True
            if self.view() is not None and self.view().isVisible():
                self.hidePopup()
                return True
            self._has_inline_selection = False
            self.editingCancelled.emit()
            return True

        ru_clip_map = {
            0x0424: QtCore.Qt.Key.Key_A, 0x0444: QtCore.Qt.Key.Key_A,
            0x0421: QtCore.Qt.Key.Key_C, 0x0441: QtCore.Qt.Key.Key_C,
            0x041C: QtCore.Qt.Key.Key_V, 0x043C: QtCore.Qt.Key.Key_V,
            0x0427: QtCore.Qt.Key.Key_X, 0x0447: QtCore.Qt.Key.Key_X,
        }
        nv_key = event.nativeVirtualKey() if hasattr(event, "nativeVirtualKey") else 0
        vk_clip_map = {
            ord("A"): QtCore.Qt.Key.Key_A,
            ord("C"): QtCore.Qt.Key.Key_C,
            ord("V"): QtCore.Qt.Key.Key_V,
            ord("X"): QtCore.Qt.Key.Key_X,
        }
        mapped_clip_key = None
        if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
            if key in (QtCore.Qt.Key.Key_A, QtCore.Qt.Key.Key_C, QtCore.Qt.Key.Key_V, QtCore.Qt.Key.Key_X):
                mapped_clip_key = key
            elif key in ru_clip_map:
                mapped_clip_key = ru_clip_map[key]
            elif nv_key in vk_clip_map:
                mapped_clip_key = vk_clip_map[nv_key]

        is_nav = key in (
            QtCore.Qt.Key.Key_Left,
            QtCore.Qt.Key.Key_Right,
            QtCore.Qt.Key.Key_Home,
            QtCore.Qt.Key.Key_End,
        )
        if is_nav or mapped_clip_key is not None:
            self._has_inline_selection = False
            if from_popup:
                self._hide_completer_popup()
                send_key = mapped_clip_key if mapped_clip_key is not None else key
                QtWidgets.QApplication.sendEvent(
                    le,
                    QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, send_key, mods, "" if mapped_clip_key is not None else event.text()),
                )
                return True
            if mapped_clip_key is not None and mapped_clip_key != key:
                QtWidgets.QApplication.sendEvent(
                    le,
                    QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, mapped_clip_key, mods, ""),
                )
                return True
            return False

        if from_popup:
            has_cmd = bool(
                mods
                & (
                    QtCore.Qt.KeyboardModifier.ControlModifier
                    | QtCore.Qt.KeyboardModifier.AltModifier
                    | QtCore.Qt.KeyboardModifier.MetaModifier
                )
            )
            txt = event.text()
            if txt and not has_cmd and txt.isprintable():
                QtWidgets.QApplication.sendEvent(
                    le,
                    QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, mods, txt),
                )
                return True
        return False

    @staticmethod
    def _should_accept_shortcut_override(event) -> bool:
        key = event.key()
        mods = event.modifiers()
        has_cmd = bool(
            mods
            & (
                QtCore.Qt.KeyboardModifier.ControlModifier
                | QtCore.Qt.KeyboardModifier.AltModifier
                | QtCore.Qt.KeyboardModifier.MetaModifier
            )
        )
        nav_keys = (
            QtCore.Qt.Key.Key_Up,
            QtCore.Qt.Key.Key_Down,
            QtCore.Qt.Key.Key_PageUp,
            QtCore.Qt.Key.Key_PageDown,
            QtCore.Qt.Key.Key_Left,
            QtCore.Qt.Key.Key_Right,
            QtCore.Qt.Key.Key_Home,
            QtCore.Qt.Key.Key_End,
            QtCore.Qt.Key.Key_Backspace,
            QtCore.Qt.Key.Key_Delete,
            QtCore.Qt.Key.Key_Return,
            QtCore.Qt.Key.Key_Enter,
            QtCore.Qt.Key.Key_Escape,
            QtCore.Qt.Key.Key_Tab,
        )
        return key in nav_keys or bool(event.text() and event.text().isprintable() and not has_cmd)

    def event(self, event):
        if event.type() == QtCore.QEvent.Type.ShortcutOverride:
            if self._should_accept_shortcut_override(event):
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if self._handle_key_event(event, from_popup=False):
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event):
        le = self.lineEdit()
        popup = self._completer.popup() if getattr(self, "_completer", None) else None

        if watched in (le, popup) and event.type() == QtCore.QEvent.Type.ShortcutOverride:
            if self._should_accept_shortcut_override(event):
                event.accept()
                return True

        if popup is not None and watched == popup and event.type() == QtCore.QEvent.Type.KeyPress:
            if self._handle_key_event(event, from_popup=True):
                return True

        if le is not None and watched == le:
            if event.type() in (
                QtCore.QEvent.Type.MouseButtonPress,
                QtCore.QEvent.Type.MouseButtonRelease,
                QtCore.QEvent.Type.MouseButtonDblClick,
            ):
                self._has_inline_selection = False
            elif event.type() == QtCore.QEvent.Type.KeyPress:
                if self._handle_key_event(event, from_popup=False):
                    return True

        if self.view() is not None and watched == self.view() and event.type() == QtCore.QEvent.Type.KeyPress:
            key = event.key()
            mods = event.modifiers()
            if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                return False
            if key == QtCore.Qt.Key.Key_Escape:
                self.hidePopup()
                return True
            has_cmd = bool(
                mods
                & (
                    QtCore.Qt.KeyboardModifier.ControlModifier
                    | QtCore.Qt.KeyboardModifier.AltModifier
                    | QtCore.Qt.KeyboardModifier.MetaModifier
                )
            )
            txt = event.text()
            if txt and not has_cmd and txt.isprintable() and le is not None:
                self.hidePopup()
                le.setFocus()
                QtWidgets.QApplication.sendEvent(
                    le,
                    QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, event.key(), mods, txt),
                )
                return True

        return super().eventFilter(watched, event)

    def _on_line_edit_text_edited(self, typed_text: str):
        if self._applying_edit:
            return
        le = self.lineEdit()
        if le is None or not self._completer:
            return
        if not typed_text:
            self._has_inline_selection = False
            self._hide_completer_popup()
            return
        if le.cursorPosition() != len(typed_text):
            self._has_inline_selection = False
            self._show_popup_for_prefix(typed_text, highlight_first=False)
            return

        best = self._completer.best_match(typed_text)
        if best:
            self._applying_edit = True
            try:
                le.blockSignals(True)
                le.setText(best)
                if len(best) > len(typed_text):
                    le.setSelection(len(typed_text), len(best) - len(typed_text))
                    self._has_inline_selection = True
                else:
                    le.setCursorPosition(len(best))
                    self._has_inline_selection = False
                le.blockSignals(False)
            finally:
                self._applying_edit = False
            self._show_popup_for_prefix(typed_text, highlight_first=True)
            self.textChanged.emit(best)
        else:
            self._has_inline_selection = False
            self._hide_completer_popup()

    def set_items(self, items):
        """Обновляет список элементов выпадающего меню, сохраняя текущий введенный текст."""
        self._items = [str(it).strip() for it in items if str(it).strip()]
        self._has_inline_selection = False
        curr = self.currentText()
        self.blockSignals(True)
        self.clear()
        self.addItems([""] + self._items)
        self._completer.set_items(self._items)
        self.setEditText(curr)
        self.blockSignals(False)

    def _on_current_text_changed(self, text: str):
        if not self._applying_edit and not text:
            self._has_inline_selection = False
            self._hide_completer_popup()
        self.textChanged.emit(text)

    def setEditText(self, text: str):
        self._has_inline_selection = False
        super().setEditText(text)

    def text(self) -> str:
        le = self.lineEdit()
        return le.text() if le is not None else self.currentText()

    def canonical_text(self) -> str:
        """Возвращает каноническое написание из справочника при совпадении без учёта регистра/ё."""
        raw = self.text().strip()
        if not raw:
            return ""
        norm_raw = RussianPrefixCompleter._norm(raw)
        for it in self._items:
            if RussianPrefixCompleter._norm(it) == norm_raw:
                return it
        return raw

    def setText(self, val: str):
        self.setEditText(str(val or ''))


class EditableComboBoxDelegate(QtWidgets.QStyledItemDelegate):
    """
    Делегат для столбцов QTableView, отображающий выпадающий список с автодополнением
    по началу слова и возможностью свободного ввода пользовательского текста.
    """
    def __init__(self, items=None, parent=None):
        super().__init__(parent)
        self.items = [str(it).strip() for it in items if str(it).strip()] if items else []

    def set_items(self, items):
        self.items = [str(it).strip() for it in items if str(it).strip()]

    def createEditor(self, parent: QtWidgets.QWidget, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex):
        editor = EditableDropdown(self.items, parent)
        editor.editingCommitted.connect(
            lambda _t="", ed=editor: (
                self.commitData.emit(ed),
                self.closeEditor.emit(ed, QtWidgets.QAbstractItemDelegate.EndEditHint.NoHint),
            )
        )
        editor.editingCancelled.connect(
            lambda ed=editor: self.closeEditor.emit(
                ed, QtWidgets.QAbstractItemDelegate.EndEditHint.RevertModelCache
            )
        )
        return editor

    def setEditorData(self, editor: QtWidgets.QWidget, index: QtCore.QModelIndex):
        val = str(index.data(QtCore.Qt.ItemDataRole.EditRole) or '')
        if isinstance(editor, QtWidgets.QComboBox):
            editor.setEditText(val)

    def setModelData(self, editor: QtWidgets.QWidget, model: QtCore.QAbstractItemModel, index: QtCore.QModelIndex):
        if isinstance(editor, QtWidgets.QComboBox):
            val = editor.text().strip() if hasattr(editor, "text") else editor.currentText().strip()
            model.setData(index, val, QtCore.Qt.ItemDataRole.EditRole)

