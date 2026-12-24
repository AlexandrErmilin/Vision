from pathlib import Path
from typing import List, Optional, Union, Any, Tuple
from collections import OrderedDict
from PyQt6 import QtWidgets, QtCore, QtGui
from ui_common import HorizontalScrollArea
from icons import get_icon, get_pixmap

_UNSET = object()

MAX_PHOTO_CACHE = 24
MAX_PHOTO_CACHE_BYTES = 256 * 1024 * 1024
_PHOTO_CACHE: "OrderedDict[Tuple[str, int, int], Tuple[QtGui.QPixmap, int]]" = OrderedDict()
_PHOTO_CACHE_BYTES = 0


def _get_photo_cache_key(path: Union[str, Path]) -> Tuple[str, int, int]:
    try:
        p = Path(path)
        stat = p.stat()
        return (str(p.resolve()), int(stat.st_mtime_ns), int(stat.st_size))
    except Exception:
        return (str(path), 0, 0)


def _load_pixmap_exif_safe(path: Union[str, Path]) -> QtGui.QPixmap:
    """
    Загружает QPixmap с автоматическим учетом EXIF-ориентации фотографии
    и LRU-кэшированием декодированных растров (с ограничением по количеству и памяти).
    """
    global _PHOTO_CACHE_BYTES
    cache_key = _get_photo_cache_key(path)
    if cache_key in _PHOTO_CACHE:
        _PHOTO_CACHE.move_to_end(cache_key)
        return _PHOTO_CACHE[cache_key][0]

    pix = QtGui.QPixmap()
    try:
        reader = QtGui.QImageReader(str(path))
        reader.setAutoTransform(True)
        sz = reader.size()
        if sz.isValid() and sz.width() > 0 and sz.height() > 0:
            max_side = 8192
            alloc_limit_mb = QtGui.QImageReader.allocationLimit() if hasattr(QtGui.QImageReader, "allocationLimit") else 256
            est_raw_bytes = sz.width() * sz.height() * 4
            limit_bytes = (alloc_limit_mb * 1024 * 1024) if alloc_limit_mb and alloc_limit_mb > 0 else (256 * 1024 * 1024)
            if sz.width() > max_side or sz.height() > max_side or est_raw_bytes > int(limit_bytes * 0.9):
                scale = min(
                    max_side / max(sz.width(), sz.height()),
                    (limit_bytes * 0.85 / max(1, est_raw_bytes)) ** 0.5,
                )
                tw = max(1, int(round(sz.width() * scale)))
                th = max(1, int(round(sz.height() * scale)))
                reader.setScaledSize(QtCore.QSize(tw, th))
        img = reader.read()
        if not img.isNull():
            pix = QtGui.QPixmap.fromImage(img)
    except Exception:
        pass

    if pix.isNull():
        pix = QtGui.QPixmap(str(path))

    if not pix.isNull():
        est_bytes = max(1, pix.width() * pix.height() * 4)
        _PHOTO_CACHE[cache_key] = (pix, est_bytes)
        _PHOTO_CACHE_BYTES += est_bytes
        _PHOTO_CACHE.move_to_end(cache_key)
        while len(_PHOTO_CACHE) > 1 and (
            len(_PHOTO_CACHE) > MAX_PHOTO_CACHE or _PHOTO_CACHE_BYTES > MAX_PHOTO_CACHE_BYTES
        ):
            _k, (_ev_pix, ev_bytes) = _PHOTO_CACHE.popitem(last=False)
            _PHOTO_CACHE_BYTES = max(0, _PHOTO_CACHE_BYTES - ev_bytes)

    return pix


def clear_photo_cache():
    """Очищает глобальный LRU-кэш декодированных фотографий."""
    global _PHOTO_CACHE_BYTES
    _PHOTO_CACHE.clear()
    _PHOTO_CACHE_BYTES = 0


class PhotoGraphicsView(QtWidgets.QGraphicsView):
    """
    Высокопроизводительный интерактивный холст просмотра фотографии с плавным
    панорамированием (перетаскиванием), мгновенным масштабированием колесом мыши
    вокруг курсора без задержек, автоподгонкой и наложением маски.
    """
    @staticmethod
    def _load_pixmap_exif_safe(path: Union[str, Path]) -> QtGui.QPixmap:
        return _load_pixmap_exif_safe(path)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Используем стандартный высокопроизводительный QGraphicsView viewport со сглаживанием,
        # что гарантирует отсутствие конфликтов контекстов OpenGL с 3D VTK сценой на Windows.

        self.setViewportUpdateMode(QtWidgets.QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setBackgroundBrush(QtGui.QBrush(QtGui.QColor("#131418")))
        self.setStyleSheet("background-color: #131418; border: none;")
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)

        self._scene = QtWidgets.QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item: Optional[QtWidgets.QGraphicsPixmapItem] = None
        self._mask_item: Optional[QtWidgets.QGraphicsPixmapItem] = None
        self._mask_visible: bool = False
        self._is_fit_to_view: bool = True

    def set_dark_theme(self, is_dark: bool):
        # Фон под фотографией всегда остаётся чёрным в любой из тем
        self.setBackgroundBrush(QtGui.QBrush(QtGui.QColor("#131418")))
        self.setStyleSheet("background-color: #131418; border: none;")

    def set_pixmap(self, pixmap: Optional[Union[QtGui.QPixmap, str, Path]], mask_pixmap: Optional[Union[QtGui.QPixmap, str, Path]] = None):
        """Устанавливает основную фотографию и опциональную маску облака точек."""
        self._scene.clear()
        self._pixmap_item = None
        self._mask_item = None
        self.resetTransform()
        self._is_fit_to_view = True

        if isinstance(pixmap, (str, Path)):
            pixmap = _load_pixmap_exif_safe(pixmap)
        if isinstance(mask_pixmap, (str, Path)):
            mask_pixmap = _load_pixmap_exif_safe(mask_pixmap)

        if pixmap and not pixmap.isNull():
            self._pixmap_item = self._scene.addPixmap(pixmap)
            self._scene.setSceneRect(QtCore.QRectF(pixmap.rect()))

            if mask_pixmap and not mask_pixmap.isNull():
                self._mask_item = self._scene.addPixmap(mask_pixmap)
                self._mask_item.setZValue(1.0)
                self._mask_item.setVisible(self._mask_visible)
                self._align_mask_item()

            self.fit_to_view()
        else:
            self._scene.setSceneRect(QtCore.QRectF(0, 0, 10, 10))

    def _align_mask_item(self):
        """Автоматически подгоняет масштаб маски под геометрические размеры фото."""
        if self._pixmap_item and self._mask_item:
            p_pix = self._pixmap_item.pixmap()
            m_pix = self._mask_item.pixmap()
            if not p_pix.isNull() and not m_pix.isNull():
                pw, ph = float(p_pix.width()), float(p_pix.height())
                mw, mh = float(m_pix.width()), float(m_pix.height())
                if pw > 0 and ph > 0 and mw > 0 and mh > 0 and (pw != mw or ph != mh):
                    self._mask_item.setTransform(QtGui.QTransform.fromScale(pw / mw, ph / mh))
                else:
                    self._mask_item.setTransform(QtGui.QTransform())

    def set_mask_pixmap(self, mask_pixmap: Optional[Union[QtGui.QPixmap, str, Path]]):
        """Обновляет pixmap маски поверх существующей фотографии."""
        if self._mask_item:
            self._scene.removeItem(self._mask_item)
            self._mask_item = None

        if isinstance(mask_pixmap, (str, Path)):
            mask_pixmap = _load_pixmap_exif_safe(mask_pixmap)

        if mask_pixmap and not mask_pixmap.isNull():
            self._mask_item = self._scene.addPixmap(mask_pixmap)
            self._mask_item.setZValue(1.0)
            self._mask_item.setVisible(self._mask_visible)
            self._align_mask_item()

    def set_mask_visible(self, visible: bool):
        """Управляет видимостью маски облака точек."""
        self._mask_visible = bool(visible)
        if self._mask_item:
            self._mask_item.setVisible(bool(visible))

    def fit_to_view(self):
        if self._pixmap_item and not self._pixmap_item.pixmap().isNull():
            self._is_fit_to_view = True
            vp = self.viewport()
            if vp is not None and vp.width() > 10 and vp.height() > 10:
                self.fitInView(self._pixmap_item, QtCore.Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_100(self):
        self.resetTransform()
        self._is_fit_to_view = False

    def wheelEvent(self, event: QtGui.QWheelEvent):
        if self._pixmap_item is None or self._pixmap_item.pixmap().isNull():
            return

        delta = event.angleDelta().y()
        if delta == 0:
            return

        # Плавный экспоненциальный коэффициент масштабирования с учетом чувствительности мыши
        factor = 1.15 ** (delta / 120.0)
        current_scale = self.transform().m11()
        if current_scale <= 0:
            return
        new_scale = max(0.02, min(50.0, current_scale * factor))
        eff_factor = new_scale / current_scale
        if abs(eff_factor - 1.0) > 1e-6:
            self.scale(eff_factor, eff_factor)
            self._is_fit_to_view = False

        event.accept()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent):
        self.fit_to_view()
        event.accept()

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if getattr(self, "_is_fit_to_view", True):
            self.fit_to_view()

    def showEvent(self, event: QtGui.QShowEvent):
        super().showEvent(event)
        if getattr(self, "_is_fit_to_view", True):
            QtCore.QTimer.singleShot(0, self.fit_to_view)


class PhotoViewer(QtWidgets.QWidget):
    """
    Виджет отображения фотографий дерева с переключением между ракурсами
    и функцией наложения маски облака точек по кнопке 'Наложить маску'.
    """
    photo_changed = QtCore.pyqtSignal(int, str)  # index, path
    dock_toggle_requested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.photos: List[Path] = []
        self.current_index = 0
        self.mask_enabled: bool = False
        self.project_manager = None
        self.current_las_path: Optional[Path] = None
        self.current_mask_pixmap: Optional[QtGui.QPixmap] = None

        self._init_ui()

    def set_project_manager(self, pm):
        self.project_manager = pm

    def set_current_las(self, las_path: Optional[Path]):
        self.current_las_path = las_path

    def _init_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # Верхняя панель управления фото
        self.toolbar = QtWidgets.QFrame()
        self.toolbar.setStyleSheet("background-color: #2b2d42; border-bottom: 1px solid #3d405b; padding: 2px;")
        tb_layout = QtWidgets.QHBoxLayout(self.toolbar)
        tb_layout.setContentsMargins(6, 4, 6, 4)
        tb_layout.setSpacing(6)
        tb_layout.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        # Кнопки переключения ракурсов
        self.btn_prev = QtWidgets.QPushButton()
        self.btn_prev.setToolTip("Предыдущее фото (клавиша A / Ф или стрелка влево)")
        self.btn_prev.setMinimumWidth(28)
        self.btn_prev.clicked.connect(self.prev_photo)
        tb_layout.addWidget(self.btn_prev)

        self.lbl_counter = QtWidgets.QLabel("0 / 0")
        self.lbl_counter.setStyleSheet("color: #edf2f4; font-weight: bold; padding: 0 4px;")
        tb_layout.addWidget(self.lbl_counter)

        self.btn_next = QtWidgets.QPushButton()
        self.btn_next.setToolTip("Следующее фото (клавиша D / В или стрелка вправо)")
        self.btn_next.setMinimumWidth(28)
        self.btn_next.clicked.connect(self.next_photo)
        tb_layout.addWidget(self.btn_next)

        # Имя файла текущего фото
        self.lbl_photo_name = QtWidgets.QLabel("")
        self.lbl_photo_name.setStyleSheet("color: #8d99ae; font-size: 10px; font-family: Consolas;")
        tb_layout.addWidget(self.lbl_photo_name)

        tb_layout.addStretch()

        # Кнопка 'Наложить маску' — накладывает маску из облака точек
        self.btn_fit = QtWidgets.QPushButton("Наложить маску")
        self.btn_fit.setToolTip("Наложить маску облака точек на фотографию (ВКЛ / ВЫКЛ)")
        self.btn_fit.clicked.connect(self.toggle_mask)
        tb_layout.addWidget(self.btn_fit)

        self.btn_fit_view = QtWidgets.QPushButton("В окно")
        self.btn_fit_view.setToolTip("Вписать фотографию в размер окна (двойное нажатие по фото)")
        self.btn_fit_view.clicked.connect(self.fit_photo)
        tb_layout.addWidget(self.btn_fit_view)

        self.btn_orig = QtWidgets.QPushButton("1:1")
        self.btn_orig.setToolTip("Исходный масштаб (100%)")
        self.btn_orig.setMinimumWidth(34)
        self.btn_orig.clicked.connect(self.zoom_100)
        tb_layout.addWidget(self.btn_orig)

        # Кнопка открепления/закрепления окна
        self.btn_dock_toggle = QtWidgets.QPushButton("Открепить")
        self.btn_dock_toggle.setToolTip("Сделать окно фотографии плавающим (для переноса на второй экран)")
        self.btn_dock_toggle.clicked.connect(lambda: self.dock_toggle_requested.emit())
        tb_layout.addWidget(self.btn_dock_toggle)

        self.scroll_tb = HorizontalScrollArea(self)
        self.scroll_tb.setWidget(self.toolbar)
        self.scroll_tb.setFixedHeight(max(46, self.toolbar.sizeHint().height() + 10))
        layout.addWidget(self.scroll_tb)

        # Контейнер: стек переключения между изображением и сообщением об отсутствии фото
        self.stack = QtWidgets.QStackedWidget()

        # 1. Холст просмотра
        self.view = PhotoGraphicsView(self)
        self.stack.addWidget(self.view)

        # 2. Заглушка (когда фото нет)
        self.placeholder = QtWidgets.QFrame()
        self.placeholder.setStyleSheet("background-color: #131418;")
        ph_layout = QtWidgets.QVBoxLayout(self.placeholder)
        ph_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        self.icon_lbl = QtWidgets.QLabel()
        self.icon_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        ph_layout.addWidget(self.icon_lbl)

        self.lbl_placeholder_text = QtWidgets.QLabel("В проекте отсутствуют фотографии для этого объекта\n(Проект загружен без фото)")
        self.lbl_placeholder_text.setStyleSheet("color: #8d99ae; font-size: 12px; line-height: 1.4;")
        self.lbl_placeholder_text.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        ph_layout.addWidget(self.lbl_placeholder_text)

        self.stack.addWidget(self.placeholder)

        layout.addWidget(self.stack)

        self.is_dark_theme = True
        self._refresh_icons()
        self._update_controls()
        self._update_mask_button_state()

    def _refresh_icons(self):
        """Обновляет векторные иконки панели фото под текущую тему оформления."""
        is_dark = getattr(self, "is_dark_theme", True)
        if hasattr(self, "btn_prev"):
            self.btn_prev.setIcon(get_icon("chevron-left", is_dark=is_dark, size=16))
        if hasattr(self, "btn_next"):
            self.btn_next.setIcon(get_icon("chevron-right", is_dark=is_dark, size=16))
        if hasattr(self, "btn_fit"):
            if getattr(self, "mask_enabled", False):
                self.btn_fit.setIcon(get_icon("cloud", color="#ffffff", size=16))
            else:
                self.btn_fit.setIcon(get_icon("cloud", is_dark=is_dark, size=16))
        if hasattr(self, "btn_fit_view"):
            self.btn_fit_view.setIcon(get_icon("expand", is_dark=is_dark, size=16))
        if hasattr(self, "btn_orig"):
            self.btn_orig.setIcon(get_icon("target", is_dark=is_dark, size=16))
        if hasattr(self, "btn_dock_toggle"):
            icon_name = "minimize-2" if "Закрепить" in self.btn_dock_toggle.text() else "external-link"
            self.btn_dock_toggle.setIcon(get_icon(icon_name, is_dark=is_dark, size=16))
        if hasattr(self, "icon_lbl"):
            self.icon_lbl.setPixmap(get_pixmap("camera", color="#4a4e69" if is_dark else "#adb5bd", size=64))

    def set_dark_theme(self, is_dark: bool):
        """Адаптирует панель фото и холст под светлую/тёмную тему."""
        self.is_dark_theme = is_dark
        self.view.set_dark_theme(is_dark)
        self.scroll_tb.set_dark_theme(is_dark)
        if is_dark:
            self.toolbar.setStyleSheet("background-color: #2b2d42; border-bottom: 1px solid #3d405b; padding: 2px;")
            self.lbl_counter.setStyleSheet("color: #edf2f4; font-weight: bold; padding: 0 4px;")
            self.lbl_photo_name.setStyleSheet("color: #8d99ae; font-size: 10px; font-family: Consolas;")
            self.placeholder.setStyleSheet("background-color: #131418;")
            self.lbl_placeholder_text.setStyleSheet("color: #8d99ae; font-size: 12px; line-height: 1.4;")
        else:
            self.toolbar.setStyleSheet("background-color: #f1f3f5; border-bottom: 1px solid #ced4da; padding: 2px;")
            self.lbl_counter.setStyleSheet("color: #212529; font-weight: bold; padding: 0 4px;")
            self.lbl_photo_name.setStyleSheet("color: #495057; font-size: 10px; font-family: Consolas;")
            self.placeholder.setStyleSheet("background-color: #131418;")
            self.lbl_placeholder_text.setStyleSheet("color: #8d99ae; font-size: 12px; line-height: 1.4;")
        self._refresh_icons()
        self._update_mask_button_state()

    def toggle_mask(self):
        """Переключает режим наложения маски облака точек на фото."""
        self.mask_enabled = not self.mask_enabled
        self._update_mask_button_state()
        self._apply_mask(user_clicked=True)

    def _update_mask_button_state(self):
        is_dark = getattr(self, "is_dark_theme", True)
        if self.mask_enabled:
            self.btn_fit.setText("Маска: ВКЛ")
            self.btn_fit.setStyleSheet(
                "background-color: #2b7a4b; color: #ffffff; font-weight: bold; border-radius: 3px; padding: 2px 8px;"
            )
            self.btn_fit.setIcon(get_icon("cloud", color="#ffffff", size=16))
            self.btn_fit.setToolTip("Маска из облака точек включена. Нажмите для скрытия.")
        else:
            self.btn_fit.setText("Наложить маску")
            self.btn_fit.setStyleSheet("")
            self.btn_fit.setIcon(get_icon("cloud", is_dark=is_dark, size=16))
            self.btn_fit.setToolTip("Наложить маску облака точек на фотографию (вкл. / выкл.)")

    def _apply_mask(self, user_clicked: bool = False):
        """Загружает или генерирует маску для текущего фото и применяет видимость."""
        if not self.photos or self.current_index >= len(self.photos):
            return

        curr_p = self.photos[self.current_index]
        if self.mask_enabled:
            mask_pix = None
            if self.project_manager:
                mask_pix = self.project_manager.get_mask_pixmap_for_photo(curr_p, self.current_las_path)

            if mask_pix and not mask_pix.isNull():
                self.current_mask_pixmap = mask_pix
                self.view.set_mask_pixmap(mask_pix)
                self.view.set_mask_visible(True)
            else:
                self.current_mask_pixmap = None
                self.view.set_mask_visible(False)
                if user_clicked:
                    QtWidgets.QToolTip.showText(
                        QtGui.QCursor.pos(),
                        "Маска недоступна (в проекте нет готовой маски или данных привязки камеры)",
                        self.btn_fit,
                        QtCore.QRect(),
                        3000
                    )
        else:
            self.view.set_mask_visible(False)

    def set_photos(self, photo_paths: List[Path], las_path: Any = _UNSET):
        """Задает список доступных фотографий для текущего выбранного объекта."""
        self.photos = [Path(p) for p in (photo_paths or []) if p and Path(p).is_file()]
        if las_path is not _UNSET:
            self.current_las_path = las_path
        elif not self.photos:
            self.current_las_path = None

        if not self.photos:
            self.current_mask_pixmap = None
            self.view.set_pixmap(None)
        self.current_index = 0
        self._display_current_photo()

    def prev_photo(self):
        if self.photos and self.current_index > 0:
            self.current_index -= 1
            self._display_current_photo()

    def next_photo(self):
        if self.photos and self.current_index < len(self.photos) - 1:
            self.current_index += 1
            self._display_current_photo()

    def fit_photo(self):
        self.view.fit_to_view()

    def zoom_100(self):
        self.view.zoom_100()

    @staticmethod
    def _load_pixmap_exif_safe(path: Union[str, Path]) -> QtGui.QPixmap:
        return _load_pixmap_exif_safe(path)

    def _display_current_photo(self):
        if not self.photos:
            self.lbl_placeholder_text.setText(
                "В проекте отсутствуют фотографии для этого объекта\n(Проект загружен без фото)"
            )
            self.stack.setCurrentWidget(self.placeholder)
            self.lbl_counter.setText("0 / 0")
            self.lbl_photo_name.setText("")
            self._update_controls()
            return

        curr_p = self.photos[self.current_index]
        pixmap = self._load_pixmap_exif_safe(curr_p)
        if pixmap is None or pixmap.isNull():
            self.view.set_pixmap(None)
            self.lbl_placeholder_text.setText(
                f"Не удалось открыть фотографию:\n{curr_p.name}\n"
                "(Файл повреждён или формат не поддерживается)"
            )
            self.stack.setCurrentWidget(self.placeholder)
            self.lbl_counter.setText(f"{self.current_index + 1} / {len(self.photos)}")
            self.lbl_photo_name.setText(curr_p.name)
            self._update_controls()
            return

        self.stack.setCurrentWidget(self.view)
        self.view.set_pixmap(pixmap)
        self._apply_mask()

        self.lbl_counter.setText(f"{self.current_index + 1} / {len(self.photos)}")
        self.lbl_photo_name.setText(curr_p.name)

        self._update_controls()

        self.photo_changed.emit(self.current_index, str(curr_p))

    def _update_controls(self):
        has_multiple = len(self.photos) > 1
        self.btn_prev.setEnabled(has_multiple and self.current_index > 0)
        self.btn_next.setEnabled(has_multiple and self.current_index < len(self.photos) - 1)

    def set_floating_state(self, is_floating: bool):
        """Обновляет надпись и иконку кнопки открепления/закрепления окна."""
        is_dark = getattr(self, "is_dark_theme", True)
        if is_floating:
            self.btn_dock_toggle.setText("Закрепить")
            self.btn_dock_toggle.setIcon(get_icon("minimize-2", is_dark=is_dark, size=16))
            self.btn_dock_toggle.setToolTip("Закрепить окно фотографии обратно в главное окно")
        else:
            self.btn_dock_toggle.setText("Открепить")
            self.btn_dock_toggle.setIcon(get_icon("external-link", is_dark=is_dark, size=16))
            self.btn_dock_toggle.setToolTip("Сделать окно фотографии плавающим (для переноса на второй экран)")

    @staticmethod
    def clear_photo_cache():
        clear_photo_cache()

    @staticmethod
    def get_photo_cache_size() -> int:
        return len(_PHOTO_CACHE)

