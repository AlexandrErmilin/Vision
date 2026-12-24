"""
Модуль 3D-просмотрщика облаков точек деревьев (.las / .laz) на базе PyVistaQt и VTK.
Включает:
- Интерактивные срезы облака точек (горизонтальные по высоте Z и вертикальные профили XZ / YZ)
- Координатную сетку-подложку с настраиваемым сечением (5 см, 10 см, 20 см, 50 см, 1 м)
- Инструменты замера диаметров: автоматический фитинг окружности ствола и интерактивная линейка
- Мгновенную передачу измеренного диаметра в карточку и таблицу атрибутов проекта
"""

import os
import math
import time
import uuid
import shutil
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Any
import numpy as np
import laspy

from PyQt6 import QtWidgets, QtCore, QtGui
import pyvista as pv
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D

from ui_common import HorizontalScrollArea
from icons import get_icon
from attribute_model import SERVICE_RING_SPECS
from scene_cloud_index import (
    SceneCloudIndex,
    SceneIndexBuildWorker,
    get_scene_index_dir,
    is_index_ready,
)


class PointCloudViewer(QtWidgets.QWidget):
    """
    3D-просмотрщик облаков точек отдельных деревьев (.las / .laz).
    Поддерживает:
    - Инструмент срезов (горизонтальный XY на высоте Z, вертикальные XZ / YZ)
    - Подложку с разным сечением (сетка 5 см, 10 см, 20 см, 50 см, 1 м)
    - Инструмент замера диаметров (автоматический фитинг окружности ствола и интерактивная линейка)
    """

    diameter_measured = QtCore.pyqtSignal(float)
    dock_toggle_requested = QtCore.pyqtSignal()
    cloud_saved = QtCore.pyqtSignal(Path)
    scene_index_status = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_las_path: Optional[Path] = None
        self.current_mesh: Optional[pv.PolyData] = None

        # Сырые данные текущего облака
        self.raw_points: Optional[np.ndarray] = None
        self.raw_height: Optional[np.ndarray] = None
        self.raw_intensity: Optional[np.ndarray] = None
        self.raw_rgb: Optional[np.ndarray] = None
        self.tree_height: float = 0.0
        self.tree_width: float = 0.0
        self.tree_bounds: Tuple[float, float, float, float, float, float] = (-1, 1, -1, 1, 0, 1)

        # Параметры отображения
        self.point_size: int = 4
        self.current_cmap: str = "turbo"
        self.color_mode: str = "height"  # 'height', 'intensity', 'rgb', 'solid'

        # Параметры среза
        self.slice_mode: str = "none"  # 'none', 'horizontal', 'vertical_xz', 'vertical_yz'
        self.slice_pos: float = 1.30  # Z в метрах для горизонтального, смещение для вертикального
        self.slice_thickness: float = 0.10  # 10 см по умолчанию
        self.current_slice_points: Optional[np.ndarray] = None

        # Параметры подложки (сетки)
        self.grid_enabled: bool = False
        self.grid_step: float = 0.10  # 10 см по умолчанию

        # Параметры замера
        self.last_measured_diam: Optional[float] = None
        self.ruler_active: bool = False
        self.ruler_p1: Optional[np.ndarray] = None
        self.ruler_p2: Optional[np.ndarray] = None
        self.ruler_billboard: Optional[vtkBillboardTextActor3D] = None

        # Состояние и инструменты Ластика (Eraser)
        self._orig_points: Optional[np.ndarray] = None
        self._orig_points_f32: Optional[np.ndarray] = None
        self._orig_height: Optional[np.ndarray] = None
        self._orig_intensity: Optional[np.ndarray] = None
        self._orig_rgb: Optional[np.ndarray] = None
        self._orig_las = None
        self.active_mask: Optional[np.ndarray] = None
        self._saved_mask: Optional[np.ndarray] = None
        self.eraser_active: bool = False
        self.eraser_radius: float = 0.20  # в метрах (по умолчанию 20 см)
        self.eraser_through: bool = True  # сквозное удаление в 3D
        self._is_erasing: bool = False
        self._current_stroke_indices: List[int] = []
        self.eraser_undo_stack: List[np.ndarray] = []
        self.eraser_redo_stack: List[np.ndarray] = []
        self._brush_mesh: Optional[pv.PolyData] = None
        self._last_eraser_sync_ts: float = 0.0
        self._last_brush_render_ts: float = 0.0
        self._last_brush_disp: Optional[Tuple[int, int]] = None
        self._eraser_dirty_render: bool = False

        # Наложение полного исходного облака сцены вокруг текущего объекта
        self.scene_cloud_path: Optional[Path] = None
        self._scene_index: Optional[SceneCloudIndex] = None
        self._scene_worker: Optional[SceneIndexBuildWorker] = None
        self._scene_cache_root: Optional[Path] = None
        self.scene_overlay_enabled: bool = False
        self.scene_overlay_radius: float = 3.0
        self.scene_overlay_color_mode: str = "contrast"  # 'contrast', 'rgb', 'height', 'intensity'
        self._scene_raw_points: Optional[np.ndarray] = None
        self._scene_raw_rgb: Optional[np.ndarray] = None
        self._scene_raw_intensity: Optional[np.ndarray] = None
        self._tree_world_center_x: Optional[float] = None
        self._tree_world_center_y: Optional[float] = None
        self._tree_world_z_min: Optional[float] = None
        self._scene_radius_timer = QtCore.QTimer(self)
        self._scene_radius_timer.setSingleShot(True)
        self._scene_radius_timer.setInterval(65)
        self._scene_radius_timer.timeout.connect(self._apply_scene_radius_query)

        # Наложение наилучших окружностей ствола из папки Services/ (Auto_Pipeline_Lite)
        self._project_has_service_rings: bool = False
        self.service_rings_enabled: bool = True
        self.service_ring_layers: Dict[str, bool] = {
            "best": True,
            "plus2cm": False,
            "plus4cm": False,
        }
        self._current_service_ring_paths: Dict[str, Path] = {}
        self._current_service_ring_counts: Dict[str, Any] = {}
        self._service_ring_data: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        self._best_ring_z_rel: Optional[float] = None
        self._best_ring_diam_cm: Optional[float] = None

        self._init_ui()

    def _init_ui(self):
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(1)

        # -----------------------------------------------------------------
        # Верхняя панель 1: Основные режимы, цвет, ракурсы и подложка
        # -----------------------------------------------------------------
        self.bar_top = QtWidgets.QFrame()
        self.bar_top.setStyleSheet(
            "background-color: #20222e; border-bottom: 1px solid #2d2f3d; padding: 2px;"
        )
        layout_top = QtWidgets.QHBoxLayout(self.bar_top)
        layout_top.setContentsMargins(6, 3, 6, 3)
        layout_top.setSpacing(6)
        layout_top.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        # Селектор цвета
        layout_top.addWidget(QtWidgets.QLabel("Цвет:"))
        self.combo_color = QtWidgets.QComboBox()
        self.combo_color.addItems(["По высоте (Z)", "По интенсивности", "Естественные цвета", "Однотонный"])
        self.combo_color.currentIndexChanged.connect(self._on_color_mode_changed)
        layout_top.addWidget(self.combo_color)

        # Размер точек
        layout_top.addWidget(QtWidgets.QLabel("Точки:"))
        scale = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        self.point_size = int(max(2, min(15, round(3.5 * scale))))

        self.spin_point_size = QtWidgets.QSpinBox()
        self.spin_point_size.setRange(1, 25)
        self.spin_point_size.setValue(self.point_size)
        self.spin_point_size.setSuffix(" пикс.")
        self.spin_point_size.setMinimumWidth(84)
        self.spin_point_size.setMaximumWidth(100)
        self.spin_point_size.setToolTip("Точный размер точек в пикселях (клавиши [ и ])")
        self.spin_point_size.valueChanged.connect(self.set_point_size)
        layout_top.addWidget(self.spin_point_size)

        # Быстрые ракурсы
        self.btn_reset_cam = QtWidgets.QPushButton("Объём")
        self.btn_reset_cam.setToolTip("Изометрический (объёмный) ракурс")
        self.btn_reset_cam.clicked.connect(self.view_isometric)
        layout_top.addWidget(self.btn_reset_cam)

        self.btn_top = QtWidgets.QPushButton("Сверху")
        self.btn_top.setToolTip("Вид сверху (проекция XY)")
        self.btn_top.clicked.connect(self.view_top)
        layout_top.addWidget(self.btn_top)

        self.btn_front = QtWidgets.QPushButton("Спереди")
        self.btn_front.setToolTip("Вид спереди (профиль XZ)")
        self.btn_front.clicked.connect(self.view_front)
        layout_top.addWidget(self.btn_front)

        self.btn_side = QtWidgets.QPushButton("Сбоку")
        self.btn_side.setToolTip("Вид сбоку (профиль YZ)")
        self.btn_side.clicked.connect(self.view_side)
        layout_top.addWidget(self.btn_side)

        layout_top.addWidget(self._create_separator())

        # Подложка (Сетка с сечением)
        self.chk_grid = QtWidgets.QCheckBox("Подложка")
        self.chk_grid.setToolTip("Включить/выключить координатную сетку-подложку")
        self.chk_grid.setChecked(False)
        self.chk_grid.toggled.connect(self._on_grid_toggled)
        layout_top.addWidget(self.chk_grid)

        self.lbl_grid_step = QtWidgets.QLabel("Сечение:")
        self.lbl_grid_step.setVisible(False)
        layout_top.addWidget(self.lbl_grid_step)
        self.combo_grid_step = QtWidgets.QComboBox()
        self.combo_grid_step.addItem("5 см", 0.05)
        self.combo_grid_step.addItem("10 см", 0.10)
        self.combo_grid_step.addItem("20 см", 0.20)
        self.combo_grid_step.addItem("50 см", 0.50)
        self.combo_grid_step.addItem("1 м", 1.00)
        self.combo_grid_step.setCurrentIndex(1)  # 10 см по умолчанию
        self.combo_grid_step.setToolTip("Шаг делений координатной подложки")
        self.combo_grid_step.currentIndexChanged.connect(self._on_grid_step_changed)
        self.combo_grid_step.setVisible(False)
        layout_top.addWidget(self.combo_grid_step)

        layout_top.addStretch()

        # Информационная плашка
        self.lbl_info = QtWidgets.QLabel("Нет данных")
        self.lbl_info.setStyleSheet("color: #8d99ae; font-size: 10px;")
        layout_top.addWidget(self.lbl_info)

        # Кнопка открепления/закрепления окна
        self.btn_dock_toggle = QtWidgets.QPushButton("Открепить")
        self.btn_dock_toggle.setToolTip("Сделать окно облака точек плавающим (для переноса на второй экран)")
        self.btn_dock_toggle.clicked.connect(lambda: self.dock_toggle_requested.emit())
        layout_top.addWidget(self.btn_dock_toggle)

        self.scroll_top = HorizontalScrollArea(self)
        self.scroll_top.setWidget(self.bar_top)
        self.scroll_top.setFixedHeight(max(46, self.bar_top.sizeHint().height() + 10))
        main_layout.addWidget(self.scroll_top)

        # -----------------------------------------------------------------
        # Верхняя панель 2: Срезы и замер диаметров
        # -----------------------------------------------------------------
        self.bar_slice = QtWidgets.QFrame()
        self.bar_slice.setStyleSheet(
            "background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;"
        )
        layout_slice = QtWidgets.QHBoxLayout(self.bar_slice)
        layout_slice.setContentsMargins(6, 3, 6, 3)
        layout_slice.setSpacing(6)
        layout_slice.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        # Выбор типа среза
        layout_slice.addWidget(QtWidgets.QLabel("Срез:"))
        self.combo_slice_mode = QtWidgets.QComboBox()
        self.combo_slice_mode.addItem("Всё облако", "none")
        self.combo_slice_mode.addItem("Горизонт. (Z)", "horizontal")
        self.combo_slice_mode.addItem("Профиль (XZ)", "vertical_xz")
        self.combo_slice_mode.addItem("Профиль (YZ)", "vertical_yz")
        self.combo_slice_mode.currentIndexChanged.connect(self._on_slice_mode_changed)
        layout_slice.addWidget(self.combo_slice_mode)

        # Позиция среза (Слайдер + SpinBox)
        self.lbl_slice_pos = QtWidgets.QLabel("Позиция:")
        layout_slice.addWidget(self.lbl_slice_pos)
        self.slider_slice_pos = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider_slice_pos.setRange(0, 3000)
        self.slider_slice_pos.setValue(130)
        self.slider_slice_pos.setMinimumWidth(50)
        self.slider_slice_pos.setMaximumWidth(90)
        self.slider_slice_pos.setEnabled(False)
        self.slider_slice_pos.valueChanged.connect(self._on_slice_pos_slider_changed)
        layout_slice.addWidget(self.slider_slice_pos)

        self.spin_slice_pos = QtWidgets.QDoubleSpinBox()
        self.spin_slice_pos.setRange(-20.0, 50.0)
        self.spin_slice_pos.setValue(1.30)
        self.spin_slice_pos.setSingleStep(0.05)
        self.spin_slice_pos.setDecimals(2)
        self.spin_slice_pos.setSuffix(" м")
        self.spin_slice_pos.setMinimumWidth(88)
        self.spin_slice_pos.setMaximumWidth(115)
        self.spin_slice_pos.setEnabled(False)
        self.spin_slice_pos.valueChanged.connect(self._on_slice_pos_spin_changed)
        layout_slice.addWidget(self.spin_slice_pos)

        self.btn_slice_dbh = QtWidgets.QPushButton("1.3 м (ствол)")
        self.btn_slice_dbh.setToolTip("Установить срез на стандартную высоту замера диаметра ствола — 1.30 м")
        self.btn_slice_dbh.setStyleSheet(
            "background-color: #3d405b; color: #fff; font-weight: bold; padding: 2px 6px;"
        )
        self.btn_slice_dbh.clicked.connect(self._on_slice_dbh_clicked)
        layout_slice.addWidget(self.btn_slice_dbh)

        # Толщина среза
        self.lbl_slice_thick = QtWidgets.QLabel("Толщина:")
        layout_slice.addWidget(self.lbl_slice_thick)
        self.combo_slice_thick = QtWidgets.QComboBox()
        self.combo_slice_thick.addItem("5 см", 0.05)
        self.combo_slice_thick.addItem("10 см", 0.10)
        self.combo_slice_thick.addItem("15 см", 0.15)
        self.combo_slice_thick.addItem("20 см", 0.20)
        self.combo_slice_thick.addItem("30 см", 0.30)
        self.combo_slice_thick.addItem("50 см", 0.50)
        self.combo_slice_thick.setCurrentIndex(1)  # 10 см
        self.combo_slice_thick.setToolTip("Толщина слоя среза точек (± половина толщины)")
        self.combo_slice_thick.currentIndexChanged.connect(self._on_slice_thick_changed)
        layout_slice.addWidget(self.combo_slice_thick)

        # Кнопка ориентации камеры перпендикулярно срезу
        self.btn_slice_view = QtWidgets.QPushButton("На срез")
        self.btn_slice_view.setToolTip("Переместить камеру строго перпендикулярно текущему срезу")
        self.btn_slice_view.clicked.connect(self._on_slice_view_clicked)
        layout_slice.addWidget(self.btn_slice_view)

        layout_slice.addWidget(self._create_separator())

        # Замер диаметров
        layout_slice.addWidget(QtWidgets.QLabel("Замер:"))

        # Автоматический подбор окружности
        self.btn_auto_fit = QtWidgets.QPushButton("Подобрать D")
        self.btn_auto_fit.setToolTip(
            "Автоматически вписать окружность ствола в текущий срез с отсевом шума и ветвей"
        )
        self.btn_auto_fit.setStyleSheet(
            "background-color: #1b4332; color: #74c69d; font-weight: bold; border: 1px solid #2d6a4f; padding: 2px 7px;"
        )
        self.btn_auto_fit.clicked.connect(self._on_auto_fit_clicked)
        layout_slice.addWidget(self.btn_auto_fit)

        # Интерактивная линейка (2 точки)
        self.btn_measure_ruler = QtWidgets.QPushButton("Линейка")
        self.btn_measure_ruler.setCheckable(True)
        self.btn_measure_ruler.setToolTip(
            "Ручная линейка: укажите на облаке или срезе две противоположные точки ствола для замера"
        )
        self.btn_measure_ruler.setStyleSheet(
            "QPushButton:checked { background-color: #d4a373; color: #1a1a1a; font-weight: bold; }"
        )
        self.btn_measure_ruler.toggled.connect(self._on_ruler_toggled)
        layout_slice.addWidget(self.btn_measure_ruler)

        # Результат замера
        self.lbl_measure_result = QtWidgets.QLabel("Диам.: —")
        self.lbl_measure_result.setStyleSheet(
            "font-weight: bold; color: #ffd166; font-family: Consolas, monospace; font-size: 11px; padding: 0 4px;"
        )
        layout_slice.addWidget(self.lbl_measure_result)

        # Применить диаметр в таблицу
        self.btn_apply_diam = QtWidgets.QPushButton("В таблицу")
        self.btn_apply_diam.setEnabled(False)
        self.btn_apply_diam.setToolTip("Записать измеренный диаметр в карточку и строку атрибутов дерева")
        self.btn_apply_diam.setStyleSheet(
            "background-color: #2b7a4b; color: #ffffff; font-weight: bold; padding: 2px 8px;"
        )
        self.btn_apply_diam.clicked.connect(self._on_apply_diameter_clicked)
        layout_slice.addWidget(self.btn_apply_diam)

        # Сброс замера
        self.btn_clear_measure = QtWidgets.QPushButton()
        self.btn_clear_measure.setToolTip("Сбросить замер, окружность и линейку")
        self.btn_clear_measure.setMinimumWidth(28)
        self.btn_clear_measure.clicked.connect(self._on_clear_measurements_clicked)
        layout_slice.addWidget(self.btn_clear_measure)

        layout_slice.addWidget(self._create_separator())

        # -----------------------------------------------------------------
        # Инструмент "Ластик" (Очистка лишних точек и шума)
        # -----------------------------------------------------------------
        self.btn_eraser = QtWidgets.QPushButton("Ластик")
        self.btn_eraser.setCheckable(True)
        self.btn_eraser.setToolTip(
            "Режим ластика: зажмите левую кнопку мыши и стирайте лишние точки и шум, как кистью (клавиша E)"
        )
        self.btn_eraser.setStyleSheet(
            "QPushButton:checked { background-color: #d90429; color: #ffffff; font-weight: bold; border: 1px solid #ff4d6d; }"
        )
        self.btn_eraser.toggled.connect(self._on_eraser_toggled)
        layout_slice.addWidget(self.btn_eraser)

        layout_slice.addStretch()

        self.scroll_slice = HorizontalScrollArea(self)
        self.scroll_slice.setWidget(self.bar_slice)
        self.scroll_slice.setFixedHeight(max(46, self.bar_slice.sizeHint().height() + 10))
        main_layout.addWidget(self.scroll_slice)

        # -----------------------------------------------------------------
        # Верхняя панель 3: Откат и параметры ластика (видна при работе с ластиком / наличии правок)
        # -----------------------------------------------------------------
        self.bar_eraser = QtWidgets.QFrame()
        self.bar_eraser.setStyleSheet(
            "background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;"
        )
        layout_eraser = QtWidgets.QHBoxLayout(self.bar_eraser)
        layout_eraser.setContentsMargins(6, 3, 6, 3)
        layout_eraser.setSpacing(6)
        layout_eraser.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        self.btn_eraser_undo = QtWidgets.QPushButton("Отменить")
        self.btn_eraser_undo.setToolTip("Откатить последнее стирание точек ластиком (Ctrl+Z)")
        self.btn_eraser_undo.setEnabled(False)
        self.btn_eraser_undo.clicked.connect(self.undo_eraser)
        layout_eraser.addWidget(self.btn_eraser_undo)

        self.btn_eraser_redo = QtWidgets.QPushButton("Повторить")
        self.btn_eraser_redo.setToolTip("Повторить отменённое стирание точек ластиком (Ctrl+Y / Ctrl+Shift+Z)")
        self.btn_eraser_redo.setEnabled(False)
        self.btn_eraser_redo.clicked.connect(self.redo_eraser)
        layout_eraser.addWidget(self.btn_eraser_redo)

        self.btn_eraser_reset = QtWidgets.QPushButton("Сбросить правки")
        self.btn_eraser_reset.setToolTip("Отменить все текущие удаления ластиком (до сохранения на диск)")
        self.btn_eraser_reset.setEnabled(False)
        self.btn_eraser_reset.clicked.connect(self.reset_erased_points)
        layout_eraser.addWidget(self.btn_eraser_reset)

        self.btn_eraser_restore_bak = QtWidgets.QPushButton("Вернуть исходное")
        self.btn_eraser_restore_bak.setToolTip("Восстановить исходное облако точек из резервной копии на диске (.las.bak)")
        self.btn_eraser_restore_bak.setEnabled(False)
        self.btn_eraser_restore_bak.clicked.connect(lambda _checked=False: self.restore_from_backup_las(show_dialog=True))
        layout_eraser.addWidget(self.btn_eraser_restore_bak)

        self.btn_save_las = QtWidgets.QPushButton("Сохранить облако")
        self.btn_save_las.setToolTip("Сохранить очищенное облако точек в файл (.las) с резервной копией (.bak)")
        self.btn_save_las.setEnabled(False)
        self.btn_save_las.setStyleSheet(
            "background-color: #2b7a4b; color: #ffffff; font-weight: bold; padding: 2px 8px;"
        )
        self.btn_save_las.clicked.connect(lambda _checked=False: self.save_cleaned_las(show_dialog=True))
        layout_eraser.addWidget(self.btn_save_las)

        layout_eraser.addWidget(self._create_separator())

        self.lbl_eraser_radius = QtWidgets.QLabel("Кисть:")
        layout_eraser.addWidget(self.lbl_eraser_radius)

        self.spin_eraser_radius = QtWidgets.QDoubleSpinBox()
        self.spin_eraser_radius.setRange(0.02, 2.00)
        self.spin_eraser_radius.setValue(self.eraser_radius)
        self.spin_eraser_radius.setSingleStep(0.02)
        self.spin_eraser_radius.setDecimals(2)
        self.spin_eraser_radius.setSuffix(" м")
        self.spin_eraser_radius.setMinimumWidth(80)
        self.spin_eraser_radius.setMaximumWidth(100)
        self.spin_eraser_radius.setToolTip("Точный радиус кисти ластика в метрах (клавиши [ и ])")
        self.spin_eraser_radius.valueChanged.connect(self._on_eraser_radius_spin_changed)
        layout_eraser.addWidget(self.spin_eraser_radius)

        self.chk_eraser_through = QtWidgets.QCheckBox("Насквозь")
        self.chk_eraser_through.setChecked(True)
        self.chk_eraser_through.setToolTip(
            "Удалять все точки под кистью насквозь. "
            "Если выключено — удаляются точки только на ближайшей видимой поверхности."
        )
        self.chk_eraser_through.toggled.connect(self._on_eraser_through_toggled)
        layout_eraser.addWidget(self.chk_eraser_through)

        layout_eraser.addStretch()

        self.scroll_eraser = HorizontalScrollArea(self)
        self.scroll_eraser.setWidget(self.bar_eraser)
        self.scroll_eraser.setFixedHeight(max(44, self.bar_eraser.sizeHint().height() + 8))
        main_layout.addWidget(self.scroll_eraser)

        # -----------------------------------------------------------------
        # Панель 4: Наложение полного исходного облака сцены (видна при наличии .laz/.las в корне)
        # -----------------------------------------------------------------
        self.bar_scene = QtWidgets.QFrame()
        self.bar_scene.setStyleSheet(
            "background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;"
        )
        layout_scene = QtWidgets.QHBoxLayout(self.bar_scene)
        layout_scene.setContentsMargins(6, 3, 6, 3)
        layout_scene.setSpacing(6)
        layout_scene.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        self.btn_scene_overlay = QtWidgets.QPushButton("Наложить исходное облако")
        self.btn_scene_overlay.setCheckable(True)
        self.btn_scene_overlay.setChecked(False)
        self.btn_scene_overlay.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.btn_scene_overlay.setMinimumWidth(
            self.btn_scene_overlay.fontMetrics().horizontalAdvance("Наложить исходное облако") + 74
        )
        self.btn_scene_overlay.setToolTip(
            "Проецировать точки полного исходного облака проекта контрастным цветом вокруг текущего объекта"
        )
        self.btn_scene_overlay.toggled.connect(self._on_scene_overlay_toggled)
        layout_scene.addWidget(self.btn_scene_overlay)

        self.lbl_scene_radius = QtWidgets.QLabel("Радиус:")
        self.lbl_scene_radius.setVisible(False)
        layout_scene.addWidget(self.lbl_scene_radius)

        self.spin_scene_radius = QtWidgets.QDoubleSpinBox()
        self.spin_scene_radius.setRange(0.1, 20.0)
        self.spin_scene_radius.setDecimals(1)
        self.spin_scene_radius.setSingleStep(0.5)
        self.spin_scene_radius.setValue(self.scene_overlay_radius)
        self.spin_scene_radius.setSuffix(" м")
        self.spin_scene_radius.setMinimumWidth(74)
        self.spin_scene_radius.setMaximumWidth(88)
        self.spin_scene_radius.setToolTip("Радиус захвата точек исходного облака вокруг дерева (0.1–20.0 м)")
        self.spin_scene_radius.valueChanged.connect(self._on_scene_radius_changed)
        self.spin_scene_radius.setVisible(False)
        layout_scene.addWidget(self.spin_scene_radius)

        self.lbl_scene_color = QtWidgets.QLabel("Цвет:")
        self.lbl_scene_color.setVisible(False)
        layout_scene.addWidget(self.lbl_scene_color)

        self.combo_scene_color = QtWidgets.QComboBox()
        self.combo_scene_color.addItem("Контрастный", "contrast")
        self.combo_scene_color.addItem("RGB", "rgb")
        self.combo_scene_color.addItem("Высоты (Z)", "height")
        self.combo_scene_color.addItem("Интенсивность", "intensity")
        self.combo_scene_color.setMinimumWidth(116)
        self.combo_scene_color.setToolTip("Режим раскраски наложенного исходного облака сцены")
        self.combo_scene_color.currentIndexChanged.connect(self._on_scene_color_mode_changed)
        self.combo_scene_color.setVisible(False)
        layout_scene.addWidget(self.combo_scene_color)

        self.lbl_scene_info = QtWidgets.QLabel("")
        self.lbl_scene_info.setStyleSheet("color: #8d99ae; font-size: 11px;")
        layout_scene.addWidget(self.lbl_scene_info)

        layout_scene.addStretch()

        self.scroll_scene = HorizontalScrollArea(self)
        self.scroll_scene.setWidget(self.bar_scene)
        self.scroll_scene.setFixedHeight(max(42, self.bar_scene.sizeHint().height() + 8))
        self.scroll_scene.setVisible(False)
        main_layout.addWidget(self.scroll_scene)

        # -----------------------------------------------------------------
        # Панель окружностей ствола из папки Services/ (Auto_Pipeline_Lite)
        # -----------------------------------------------------------------
        self.bar_services = QtWidgets.QWidget()
        self.bar_services.setObjectName("bar_services")
        self.bar_services.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        layout_services = QtWidgets.QHBoxLayout(self.bar_services)
        layout_services.setContentsMargins(6, 3, 6, 3)
        layout_services.setSpacing(8)
        layout_services.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        self.btn_service_rings = QtWidgets.QPushButton("Окружности (Services)")
        self.btn_service_rings.setCheckable(True)
        self.btn_service_rings.setChecked(self.service_rings_enabled)
        self.btn_service_rings.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.btn_service_rings.setMinimumWidth(
            self.btn_service_rings.fontMetrics().horizontalAdvance("Окружности (Services)") + 74
        )
        self.btn_service_rings.setToolTip(
            "Показывать 3D-окружности ствола из папки Services/ проекта (Auto_Pipeline_Lite)"
        )
        self.btn_service_rings.toggled.connect(self._on_service_rings_toggled)
        layout_services.addWidget(self.btn_service_rings)

        self.chk_ring_best = QtWidgets.QCheckBox("Лучшая")
        self.chk_ring_best.setChecked(self.service_ring_layers["best"])
        self.chk_ring_best.setToolTip("01_Best_Ring — лучшая окружность ствола (D ± 1 см)")
        self.chk_ring_best.toggled.connect(lambda checked: self._on_service_ring_layer_toggled("best", checked))
        layout_services.addWidget(self.chk_ring_best)

        self.chk_ring_plus2cm = QtWidgets.QCheckBox("+2 см")
        self.chk_ring_plus2cm.setChecked(self.service_ring_layers["plus2cm"])
        self.chk_ring_plus2cm.setToolTip("02_Ring_Plus2cm — кольцо (D + 2 см) ± 1 см")
        self.chk_ring_plus2cm.toggled.connect(lambda checked: self._on_service_ring_layer_toggled("plus2cm", checked))
        layout_services.addWidget(self.chk_ring_plus2cm)

        self.chk_ring_plus4cm = QtWidgets.QCheckBox("+4 см")
        self.chk_ring_plus4cm.setChecked(self.service_ring_layers["plus4cm"])
        self.chk_ring_plus4cm.setToolTip("03_Ring_Plus4cm — кольцо (D + 4 см) ± 1 см")
        self.chk_ring_plus4cm.toggled.connect(lambda checked: self._on_service_ring_layer_toggled("plus4cm", checked))
        layout_services.addWidget(self.chk_ring_plus4cm)

        self.btn_focus_service_ring = QtWidgets.QPushButton("На кольцо")
        self.btn_focus_service_ring.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.btn_focus_service_ring.setToolTip(
            "Переключить горизонтальный срез на высоту лучшей окружности и открыть вид сверху"
        )
        self.btn_focus_service_ring.setEnabled(False)
        self.btn_focus_service_ring.clicked.connect(self._on_focus_service_ring_clicked)
        layout_services.addWidget(self.btn_focus_service_ring)

        self.lbl_service_rings_info = QtWidgets.QLabel("")
        self.lbl_service_rings_info.setStyleSheet("color: #8d99ae; font-size: 11px;")
        layout_services.addWidget(self.lbl_service_rings_info)

        layout_services.addStretch()

        self.scroll_services = HorizontalScrollArea(self)
        self.scroll_services.setWidget(self.bar_services)
        self.scroll_services.setFixedHeight(max(42, self.bar_services.sizeHint().height() + 8))
        self.scroll_services.setVisible(False)
        main_layout.addWidget(self.scroll_services)

        # -----------------------------------------------------------------
        # PyVista QtInteractor (3D сцена)
        # -----------------------------------------------------------------
        self.plotter = QtInteractor(self, auto_update=False)
        self.plotter.set_background("#131418")
        self.plotter.setStyleSheet("background-color: #131418; border: none;")
        self.plotter.show_axes()
        self.plotter.installEventFilter(self)
        self.plotter.setMinimumHeight(140)
        main_layout.addWidget(self.plotter, 1)

        # Undo/Redo shortcuts handled safely by MainWindow & keyPressEvent

        self._update_eraser_ui_visibility()
        self._update_slice_ui_visibility()

        self.is_dark_theme = True
        self._refresh_icons()

    def _refresh_icons(self):
        """Обновляет иконки на кнопках под текущую тему оформления."""
        is_dark = getattr(self, "is_dark_theme", True)
        if hasattr(self, "btn_reset_cam"):
            self.btn_reset_cam.setIcon(get_icon("box", is_dark=is_dark, size=16))
        if hasattr(self, "btn_top"):
            self.btn_top.setIcon(get_icon("view-top", is_dark=is_dark, size=16))
        if hasattr(self, "btn_front"):
            self.btn_front.setIcon(get_icon("view-front", is_dark=is_dark, size=16))
        if hasattr(self, "btn_side"):
            self.btn_side.setIcon(get_icon("view-side", is_dark=is_dark, size=16))
        if hasattr(self, "btn_dock_toggle"):
            icon_name = "minimize-2" if "Закрепить" in self.btn_dock_toggle.text() else "external-link"
            self.btn_dock_toggle.setIcon(get_icon(icon_name, is_dark=is_dark, size=16))
        if hasattr(self, "btn_slice_view"):
            self.btn_slice_view.setIcon(get_icon("compass", is_dark=is_dark, size=16))
        if hasattr(self, "btn_auto_fit"):
            self.btn_auto_fit.setIcon(get_icon("circle-dot", color="#74c69d" if is_dark else "#1b4332", size=16))
        if hasattr(self, "btn_measure_ruler"):
            self.btn_measure_ruler.setIcon(get_icon("ruler", color="#ffd166" if is_dark else "#9c6644", size=16))
        if hasattr(self, "btn_apply_diam"):
            self.btn_apply_diam.setIcon(get_icon("check", color="#ffffff", size=16))
        if hasattr(self, "btn_clear_measure"):
            self.btn_clear_measure.setIcon(get_icon("x", is_dark=is_dark, size=16))
        if hasattr(self, "btn_eraser"):
            er_active = getattr(self, "eraser_active", False)
            self.btn_eraser.setIcon(
                get_icon("eraser", color="#ffffff", size=16)
                if er_active
                else get_icon("eraser", is_dark=is_dark, size=16)
            )
        if hasattr(self, "btn_eraser_undo"):
            self.btn_eraser_undo.setIcon(get_icon("undo", is_dark=is_dark, size=16))
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setIcon(get_icon("redo", is_dark=is_dark, size=16))
        if hasattr(self, "btn_eraser_reset"):
            self.btn_eraser_reset.setIcon(get_icon("refresh-cw", is_dark=is_dark, size=16))
        if hasattr(self, "btn_eraser_restore_bak"):
            self.btn_eraser_restore_bak.setIcon(get_icon("rotate-ccw", is_dark=is_dark, size=16))
        if hasattr(self, "btn_save_las"):
            self.btn_save_las.setIcon(get_icon("save", color="#ffffff", size=16))
        if hasattr(self, "btn_scene_overlay"):
            ov_active = getattr(self, "scene_overlay_enabled", False)
            self.btn_scene_overlay.setIcon(
                get_icon("layers", color="#ffffff", size=16)
                if ov_active
                else get_icon("layers", is_dark=is_dark, size=16)
            )
        if hasattr(self, "btn_service_rings"):
            sr_active = getattr(self, "service_rings_enabled", True)
            self.btn_service_rings.setIcon(
                get_icon("target", color="#ffffff", size=16)
                if sr_active
                else get_icon("target", is_dark=is_dark, size=16)
            )
        if hasattr(self, "btn_focus_service_ring"):
            self.btn_focus_service_ring.setIcon(get_icon("view-top", is_dark=is_dark, size=16))

    def set_dark_theme(self, is_dark: bool):
        """Адаптирует панели под светлую/тёмную тему, сохраняя чёрный фон 3D сцены."""
        self.is_dark_theme = is_dark
        # Фон под облаком точек всегда остаётся чёрным в любой из тем для максимальной контрастности
        self.plotter.set_background("#131418")
        self.plotter.setStyleSheet("background-color: #131418; border: none;")
        self.scroll_top.set_dark_theme(is_dark)
        self.scroll_slice.set_dark_theme(is_dark)
        if hasattr(self, "scroll_eraser"):
            self.scroll_eraser.set_dark_theme(is_dark)
        if hasattr(self, "scroll_scene"):
            self.scroll_scene.set_dark_theme(is_dark)
        if hasattr(self, "scroll_services"):
            self.scroll_services.set_dark_theme(is_dark)
        if is_dark:
            self.bar_top.setStyleSheet("background-color: #20222e; border-bottom: 1px solid #2d2f3d; padding: 2px;")
            self.bar_slice.setStyleSheet("background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;")
            if hasattr(self, "bar_eraser"):
                self.bar_eraser.setStyleSheet("background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;")
            if hasattr(self, "bar_scene"):
                self.bar_scene.setStyleSheet("background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px;")
            if hasattr(self, "bar_services"):
                self.bar_services.setStyleSheet("QWidget#bar_services { background-color: #1a1c26; border-bottom: 1px solid #2d2f3d; padding: 2px; }")
            if hasattr(self, "lbl_scene_info"):
                self.lbl_scene_info.setStyleSheet("color: #8d99ae; font-size: 11px;")
            if hasattr(self, "lbl_service_rings_info"):
                self.lbl_service_rings_info.setStyleSheet("background: transparent; color: #8d99ae; font-size: 11px; font-family: Consolas, monospace;")
            if hasattr(self, "btn_service_rings"):
                self.btn_service_rings.setStyleSheet(
                    "QPushButton { padding: 3px 10px; } "
                    "QPushButton:checked { background-color: #1b6b45; color: #ffffff; font-weight: bold; "
                    "border: 1px solid #52b788; padding: 3px 10px; }"
                )
            if hasattr(self, "chk_ring_best"):
                self.chk_ring_best.setStyleSheet("QCheckBox { color: #52e07c; font-weight: bold; } QCheckBox:disabled { color: #5c6370; }")
            if hasattr(self, "chk_ring_plus2cm"):
                self.chk_ring_plus2cm.setStyleSheet("QCheckBox { color: #ffd166; font-weight: bold; } QCheckBox:disabled { color: #5c6370; }")
            if hasattr(self, "chk_ring_plus4cm"):
                self.chk_ring_plus4cm.setStyleSheet("QCheckBox { color: #ff6b6b; font-weight: bold; } QCheckBox:disabled { color: #5c6370; }")
            self.lbl_info.setStyleSheet("color: #8d99ae; font-size: 10px;")
            self.lbl_measure_result.setStyleSheet("font-weight: bold; color: #ffd166; font-family: Consolas, monospace; font-size: 11px; padding: 0 4px;")
            self.btn_slice_dbh.setStyleSheet("background-color: #3d405b; color: #fff; font-weight: bold; padding: 2px 6px;")
            self.btn_auto_fit.setStyleSheet("background-color: #1b4332; color: #74c69d; font-weight: bold; border: 1px solid #2d6a4f; padding: 2px 7px;")
            self.btn_apply_diam.setStyleSheet(
                "QPushButton { background-color: #2b7a4b; color: #ffffff; font-weight: bold; padding: 2px 8px; } "
                "QPushButton:disabled { background-color: #232634; color: #6c757d; border-color: #2b2d3c; }"
            )
            self.btn_eraser.setStyleSheet("QPushButton:checked { background-color: #d90429; color: #ffffff; font-weight: bold; border: 1px solid #ff4d6d; }")
            if hasattr(self, "btn_scene_overlay"):
                self.btn_scene_overlay.setStyleSheet(
                    "QPushButton { padding: 3px 10px; } "
                    "QPushButton:checked { background-color: #7b2cbf; color: #ffffff; font-weight: bold; "
                    "border: 1px solid #c77dff; padding: 3px 10px; }"
                )
            self.btn_save_las.setStyleSheet(
                "QPushButton { background-color: #2b7a4b; color: #ffffff; font-weight: bold; padding: 2px 8px; } "
                "QPushButton:disabled { background-color: #232634; color: #6c757d; border-color: #2b2d3c; }"
            )
        else:
            self.bar_top.setStyleSheet("background-color: #f1f3f5; border-bottom: 1px solid #ced4da; padding: 2px;")
            self.bar_slice.setStyleSheet("background-color: #e9ecef; border-bottom: 1px solid #ced4da; padding: 2px;")
            if hasattr(self, "bar_eraser"):
                self.bar_eraser.setStyleSheet("background-color: #e9ecef; border-bottom: 1px solid #ced4da; padding: 2px;")
            if hasattr(self, "bar_scene"):
                self.bar_scene.setStyleSheet("background-color: #e9ecef; border-bottom: 1px solid #ced4da; padding: 2px;")
            if hasattr(self, "bar_services"):
                self.bar_services.setStyleSheet("QWidget#bar_services { background-color: #e9ecef; border-bottom: 1px solid #ced4da; padding: 2px; }")
            if hasattr(self, "lbl_scene_info"):
                self.lbl_scene_info.setStyleSheet("color: #495057; font-size: 11px;")
            if hasattr(self, "lbl_service_rings_info"):
                self.lbl_service_rings_info.setStyleSheet("background: transparent; color: #495057; font-size: 11px; font-family: Consolas, monospace;")
            if hasattr(self, "btn_service_rings"):
                self.btn_service_rings.setStyleSheet(
                    "QPushButton { padding: 3px 10px; } "
                    "QPushButton:checked { background-color: #2d6a4f; color: #ffffff; font-weight: bold; "
                    "border: 1px solid #40916c; padding: 3px 10px; }"
                )
            if hasattr(self, "chk_ring_best"):
                self.chk_ring_best.setStyleSheet("QCheckBox { color: #1b7a43; font-weight: bold; } QCheckBox:disabled { color: #adb5bd; }")
            if hasattr(self, "chk_ring_plus2cm"):
                self.chk_ring_plus2cm.setStyleSheet("QCheckBox { color: #a87400; font-weight: bold; } QCheckBox:disabled { color: #adb5bd; }")
            if hasattr(self, "chk_ring_plus4cm"):
                self.chk_ring_plus4cm.setStyleSheet("QCheckBox { color: #c92a2a; font-weight: bold; } QCheckBox:disabled { color: #adb5bd; }")
            self.lbl_info.setStyleSheet("color: #495057; font-size: 10px;")
            self.lbl_measure_result.setStyleSheet("font-weight: bold; color: #d48b00; font-family: Consolas, monospace; font-size: 11px; padding: 0 4px;")
            self.btn_slice_dbh.setStyleSheet("background-color: #ced4da; color: #212529; font-weight: bold; padding: 2px 6px;")
            self.btn_auto_fit.setStyleSheet("background-color: #d8f3dc; color: #1b4332; font-weight: bold; border: 1px solid #74c69d; padding: 2px 7px;")
            self.btn_apply_diam.setStyleSheet(
                "QPushButton { background-color: #2d6a4f; color: #ffffff; font-weight: bold; padding: 2px 8px; } "
                "QPushButton:disabled { background-color: #e9ecef; color: #adb5bd; border-color: #ced4da; }"
            )
            self.btn_eraser.setStyleSheet("QPushButton:checked { background-color: #e63946; color: #ffffff; font-weight: bold; border: 1px solid #d90429; }")
            if hasattr(self, "btn_scene_overlay"):
                self.btn_scene_overlay.setStyleSheet(
                    "QPushButton { padding: 3px 10px; } "
                    "QPushButton:checked { background-color: #5a189a; color: #ffffff; font-weight: bold; "
                    "border: 1px solid #9d4edd; padding: 3px 10px; }"
                )
            self.btn_save_las.setStyleSheet(
                "QPushButton { background-color: #2d6a4f; color: #ffffff; font-weight: bold; padding: 2px 8px; } "
                "QPushButton:disabled { background-color: #e9ecef; color: #adb5bd; border-color: #ced4da; }"
            )
        self._refresh_icons()
        self.plotter.render()

    def _create_separator(self) -> QtWidgets.QFrame:
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.Shape.VLine)
        sep.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        sep.setStyleSheet("color: #3d405b; margin: 0 2px;")
        return sep

    # =========================================================================
    # Загрузка LAS и подготовка геометрии
    # =========================================================================

    def _is_cloud_modified(self) -> bool:
        """Проверяет, отличается ли текущая маска активных точек от сохраненной на диске."""
        return bool(
            self.current_las_path is not None
            and getattr(self, "active_mask", None) is not None
            and getattr(self, "_saved_mask", None) is not None
            and not np.array_equal(self.active_mask, self._saved_mask)
            and np.any(self.active_mask)
        )

    def has_unsaved_changes(self) -> bool:
        """Проверяет, есть ли несохраненные изменения ластика в текущем облаке точек."""
        return bool(
            self._is_cloud_modified()
            and getattr(self, "btn_save_las", None) is not None
            and self.btn_save_las.isEnabled()
        )

    def load_las(self, file_path: Optional[Path]):
        """Загружает и отображает облако точек из файла .las/.laz."""
        file_path = Path(file_path) if file_path is not None else None

        # Автоматически сохраняем изменения ластика на предыдущем объекте перед переходом
        if self.has_unsaved_changes():
            self.save_cleaned_las(show_dialog=False)

        same_file = (
            file_path is not None
            and self.current_las_path is not None
            and Path(file_path) == Path(self.current_las_path)
        )
        self.current_las_path = file_path
        self._on_clear_measurements_clicked()
        self.ruler_billboard = None
        self.plotter.clear()
        self._brush_mesh = None
        self.current_mesh = None
        self.raw_points = None
        self.raw_height = None
        self.raw_intensity = None
        self.raw_rgb = None
        self.current_slice_points = None
        self._scene_raw_points = None
        self._scene_raw_rgb = None
        self._scene_raw_intensity = None
        self._service_ring_data.clear()
        self._best_ring_z_rel = None
        self._best_ring_diam_cm = None
        if file_path is None or not same_file:
            self._current_service_ring_paths = {}
            self._current_service_ring_counts = {}
        self._tree_world_center_x = None
        self._tree_world_center_y = None
        self._tree_world_z_min = None

        # Сброс ластика
        self._orig_points = None
        self._orig_points_f32 = None
        self._orig_height = None
        self._orig_intensity = None
        self._orig_rgb = None
        self._orig_las = None
        self.active_mask = None
        self._saved_mask = None
        self._is_erasing = False
        self._eraser_dirty_render = False
        self._last_brush_disp = None
        self._current_stroke_indices = []
        self.eraser_undo_stack.clear()
        self.eraser_redo_stack.clear()
        self.btn_eraser_undo.setEnabled(False)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(False)
        self.btn_eraser_reset.setEnabled(False)
        if hasattr(self, "btn_eraser_restore_bak"):
            self.btn_eraser_restore_bak.setEnabled(False)
        self.btn_save_las.setEnabled(False)
        self._update_eraser_ui_visibility()

        if file_path is not None:
            file_path = Path(file_path)

        if file_path is None or not file_path.exists():
            self.lbl_info.setText("Файл облака не найден")
            self.plotter.render()
            return

        try:
            las = laspy.read(str(file_path))
            n_pts = len(las.x)
            if n_pts == 0:
                self.lbl_info.setText("Облако пустое (0 точек)")
                self.plotter.render()
                return

            pts_x = np.asarray(las.x, dtype=np.float64)
            pts_y = np.asarray(las.y, dtype=np.float64)
            pts_z = np.asarray(las.z, dtype=np.float64)

            # Центрируем дерево относительно центра XY и основания Z_min в float64
            x_min, x_max = float(np.min(pts_x)), float(np.max(pts_x))
            y_min, y_max = float(np.min(pts_y)), float(np.max(pts_y))
            z_min, z_max = float(np.min(pts_z)), float(np.max(pts_z))

            center_x = (x_min + x_max) / 2.0
            center_y = (y_min + y_max) / 2.0
            self._tree_world_center_x = center_x
            self._tree_world_center_y = center_y
            self._tree_world_z_min = z_min

            x_rel = (pts_x - center_x).astype(np.float32)
            y_rel = (pts_y - center_y).astype(np.float32)
            z_rel = (pts_z - z_min).astype(np.float32)

            h_tree = max(0.1, z_max - z_min)
            w_crown = max(0.1, max(x_max - x_min, y_max - y_min))

            self.raw_points = np.column_stack((x_rel, y_rel, z_rel))
            self.raw_height = z_rel
            self.tree_height = float(h_tree)
            self.tree_width = float(w_crown)
            self.tree_bounds = (
                float(x_min - center_x), float(x_max - center_x),
                float(y_min - center_y), float(y_max - center_y),
                0.0, float(h_tree)
            )

            # Интенсивность (если есть)
            if hasattr(las, "intensity") and len(las.intensity) > 0:
                self.raw_intensity = np.array(las.intensity, dtype=np.float32)

            # Цвета RGB (если есть, поддержка 8-bit и 16-bit)
            if hasattr(las, "red") and len(las.red) > 0:
                r_raw = np.asarray(las.red, dtype=np.float32)
                g_raw = np.asarray(las.green, dtype=np.float32)
                b_raw = np.asarray(las.blue, dtype=np.float32)
                max_val = max(float(np.max(r_raw)), float(np.max(g_raw)), float(np.max(b_raw))) if len(r_raw) > 0 else 0.0
                scale_div = 256.0 if max_val > 255.0 else 1.0
                r = np.clip(r_raw / scale_div, 0, 255).astype(np.uint8)
                g = np.clip(g_raw / scale_div, 0, 255).astype(np.uint8)
                b = np.clip(b_raw / scale_div, 0, 255).astype(np.uint8)
                self.raw_rgb = np.column_stack((r, g, b))

            # Сохраняем эталонные данные для ластика
            self._orig_points = self.raw_points.copy()
            self._orig_points_f32 = (
                self._orig_points
                if self._orig_points.dtype == np.float32
                else self._orig_points.astype(np.float32)
            )
            self._orig_height = self.raw_height.copy()
            self._orig_intensity = self.raw_intensity.copy() if self.raw_intensity is not None else None
            self._orig_rgb = self.raw_rgb.copy() if self.raw_rgb is not None else None
            self._orig_las = las
            self.active_mask = np.ones(len(self.raw_points), dtype=bool)
            self._saved_mask = self.active_mask.copy()
            self._is_erasing = False
            self._current_stroke_indices = []
            self.eraser_undo_stack.clear()
            self.eraser_redo_stack.clear()
            self.btn_eraser_undo.setEnabled(False)
            if hasattr(self, "btn_eraser_redo"):
                self.btn_eraser_redo.setEnabled(False)
            has_bak = self.has_backup_las()
            self.btn_eraser_reset.setEnabled(False)
            if hasattr(self, "btn_eraser_restore_bak"):
                self.btn_eraser_restore_bak.setEnabled(has_bak)
            self.btn_save_las.setEnabled(False)
            self._update_eraser_ui_visibility()

            # Обновляем пределы слайдеров среза
            self._update_slice_controls_range()

            # Применяем текущий режим среза и отображаем
            self._apply_slice_and_render(reset_camera=False)

            # Начинаем с Front View и максимального растяжения облака под размер окна
            self.reset_camera_to_front_fit()

        except Exception as e:
            self.lbl_info.setText(f"Ошибка чтения: {e}")
            self.plotter.render()

    def _update_slice_controls_range(self):
        """Обновляет диапазоны слайдеров и спинбоксов под габариты дерева."""
        if self.slice_mode == "horizontal":
            z_min = float(self.tree_bounds[4])
            z_max = float(self.tree_bounds[5])
            self.slider_slice_pos.setRange(int(round(z_min * 100)), int(round(z_max * 100)))
            self.spin_slice_pos.setRange(z_min, z_max)
            if self.slice_pos > z_max or self.slice_pos < z_min:
                self.slice_pos = min(z_max, z_min + 1.30)
            self.spin_slice_pos.blockSignals(True)
            self.slider_slice_pos.blockSignals(True)
            self.spin_slice_pos.setValue(self.slice_pos)
            self.slider_slice_pos.setValue(int(round(self.slice_pos * 100)))
            self.spin_slice_pos.blockSignals(False)
            self.slider_slice_pos.blockSignals(False)
            self.btn_slice_dbh.setText("1.3 м (ствол)")
            self.btn_slice_dbh.setToolTip("Установить срез на высоту 1.30 м")
        elif self.slice_mode in ["vertical_xz", "vertical_yz"]:
            half_w = max(0.5, self.tree_width / 2.0)
            self.slice_pos = max(-half_w, min(half_w, self.slice_pos))
            self.slider_slice_pos.setRange(-int(half_w * 100), int(half_w * 100))
            self.spin_slice_pos.setRange(-half_w, half_w)
            self.spin_slice_pos.blockSignals(True)
            self.slider_slice_pos.blockSignals(True)
            self.spin_slice_pos.setValue(self.slice_pos)
            self.slider_slice_pos.setValue(int(round(self.slice_pos * 100)))
            self.spin_slice_pos.blockSignals(False)
            self.slider_slice_pos.blockSignals(False)
            self.btn_slice_dbh.setText("Центр (0 м)")
            self.btn_slice_dbh.setToolTip("Срез точно по центру ствола (0.00 м)")

    # =========================================================================
    # Фильтрация срезов и отрисовка меша
    # =========================================================================

    def _create_mesh_from_mask(self, mask: Optional[np.ndarray]) -> Optional[pv.PolyData]:
        if self.raw_points is None or len(self.raw_points) == 0:
            return None

        if mask is None:
            pts = self.raw_points
            h = self.raw_height
            inten = self.raw_intensity
            rgb = self.raw_rgb
        else:
            if not np.any(mask):
                return None
            pts = self.raw_points[mask]
            h = self.raw_height[mask]
            inten = self.raw_intensity[mask] if self.raw_intensity is not None else None
            rgb = self.raw_rgb[mask] if self.raw_rgb is not None else None

        mesh = pv.PolyData(pts)
        mesh["Height"] = h
        if inten is not None:
            mesh["Intensity"] = inten
        if rgb is not None:
            mesh["RGB"] = rgb
        return mesh

    def _apply_slice_and_render(self, reset_camera: bool = False, render: bool = True, update_grid: bool = True):
        if self.raw_points is None:
            return

        thick = self.slice_thickness
        n_erased = int(np.sum(~self.active_mask)) if self.active_mask is not None else 0
        erased_suffix = f" (стерто: {n_erased:,} тчк)" if n_erased > 0 else ""

        if self.slice_mode == "none":
            mesh = self._create_mesh_from_mask(None)
            self.current_slice_points = self.raw_points
            self._render_mesh(mesh, reset_camera=reset_camera, render=render)
            self.lbl_info.setText(
                f"{len(self.raw_points):,} тчк{erased_suffix} | В={self.tree_height:.1f} м | Ш={self.tree_width:.1f} м"
            )
        else:
            if self.slice_mode == "horizontal":
                z_val = self.slice_pos
                mask = (self.raw_points[:, 2] >= z_val - thick / 2.0) & (
                    self.raw_points[:, 2] <= z_val + thick / 2.0
                )
                axis_name = f"Z={z_val:.2f}м"
            elif self.slice_mode == "vertical_xz":
                y_val = self.slice_pos
                mask = (self.raw_points[:, 1] >= y_val - thick / 2.0) & (
                    self.raw_points[:, 1] <= y_val + thick / 2.0
                )
                axis_name = f"Y={y_val:.2f}м"
            elif self.slice_mode == "vertical_yz":
                x_val = self.slice_pos
                mask = (self.raw_points[:, 0] >= x_val - thick / 2.0) & (
                    self.raw_points[:, 0] <= x_val + thick / 2.0
                )
                axis_name = f"X={x_val:.2f}м"
            else:
                mask = None
                axis_name = ""

            mesh = self._create_mesh_from_mask(mask)
            self.current_slice_points = (
                self.raw_points[mask] if (mask is not None and np.any(mask)) else np.zeros((0, 3), dtype=np.float32)
            )
            n_slice = len(self.current_slice_points)

            self._render_mesh(mesh, reset_camera=reset_camera, render=render)
            self.lbl_info.setText(
                f"Срез ({axis_name}, ±{thick*50:.0f}см): {n_slice:,} / {len(self.raw_points):,} тчк{erased_suffix}"
            )

        # Обновляем подложку, наложение исходного облака и окружности Services/
        if update_grid:
            self._update_grid(render=False)
        self._update_scene_overlay(render=False)
        self._update_service_rings_overlay(render=False)
        if render:
            self.plotter.render()

    def _render_mesh(self, mesh: Optional[pv.PolyData], reset_camera: bool = False, render: bool = True):
        if mesh is None:
            self.current_mesh = None
            self.plotter.remove_actor("point_cloud")
            if render:
                self.plotter.render()
            return

        self.current_mesh = mesh

        scalars = None
        rgb = False
        color = None

        if self.color_mode == "height":
            scalars = "Height"
            cmap = self.current_cmap
        elif self.color_mode == "intensity" and "Intensity" in mesh.point_data:
            scalars = "Intensity"
            cmap = "gray"
        elif self.color_mode == "rgb" and "RGB" in mesh.point_data:
            scalars = "RGB"
            rgb = True
            cmap = None
        else:
            color = "#48cae4"
            cmap = None

        use_spheres = (not getattr(self, "_is_erasing", False)) and (mesh.n_points <= 150_000)
        self.plotter.add_mesh(
            mesh,
            scalars=scalars,
            rgb=rgb,
            color=color,
            cmap=cmap,
            point_size=self.point_size,
            render_points_as_spheres=use_spheres,
            show_scalar_bar=False,
            name="point_cloud",
            render=False,
        )

        if reset_camera:
            self.plotter.reset_camera()
        if render:
            self.plotter.render()

    # =========================================================================
    # Подложка с разным сечением (Координатная сетка)
    # =========================================================================

    def _update_grid(self, render: bool = True):
        """Создает и обновляет координатную сетку-подложку."""
        if not self.grid_enabled or self.raw_points is None:
            self.plotter.remove_actor("grid_plane")
            self.plotter.remove_actor("grid_axes")
            if render:
                self.plotter.render()
            return

        step = float(self.grid_step)
        bounds = self.tree_bounds
        span_x = max(1.5, bounds[1] - bounds[0])
        span_y = max(1.5, bounds[3] - bounds[2])
        span_z = max(1.5, bounds[5] - bounds[4])

        if self.slice_mode == "horizontal":
            plane = "xy"
            origin = (0.0, 0.0, float(self.slice_pos))
            size_u = max(2.0, span_x * 1.3)
            size_v = max(2.0, span_y * 1.3)
        elif self.slice_mode == "vertical_xz":
            plane = "xz"
            origin = (0.0, float(self.slice_pos), span_z / 2.0)
            size_u = max(2.0, span_x * 1.3)
            size_v = max(2.0, span_z * 1.1)
        elif self.slice_mode == "vertical_yz":
            plane = "yz"
            origin = (float(self.slice_pos), 0.0, span_z / 2.0)
            size_u = max(2.0, span_y * 1.3)
            size_v = max(2.0, span_z * 1.1)
        else:  # 'none' - полное облако
            plane = "xy"
            origin = (0.0, 0.0, float(self.tree_bounds[4]))
            size_u = max(3.0, span_x * 1.4)
            size_v = max(3.0, span_y * 1.4)

        grid_mesh, axes_mesh = self._make_grid_meshes(plane, origin, size_u, size_v, step)

        if grid_mesh is not None:
            self.plotter.add_mesh(
                grid_mesh, color="#3a4055", opacity=0.45, line_width=1, name="grid_plane", render=False
            )
        else:
            self.plotter.remove_actor("grid_plane")

        if axes_mesh is not None:
            self.plotter.add_mesh(
                axes_mesh, color="#4cc9f0", opacity=0.85, line_width=1.8, name="grid_axes", render=False
            )
        else:
            self.plotter.remove_actor("grid_axes")

        if render:
            self.plotter.render()

    def _make_grid_meshes(
        self, plane: str, origin: Tuple[float, float, float], size_u: float, size_v: float, step: float
    ) -> Tuple[Optional[pv.PolyData], Optional[pv.PolyData]]:
        """Генерирует PolyData сетки с заданным шагом (сечением)."""
        u_min, u_max = -size_u / 2.0, size_u / 2.0
        v_min, v_max = -size_v / 2.0, size_v / 2.0

        # Выравниваем границы сетки по нулю, чтобы деления всегда шли точно через 0.0
        u_start = float(np.floor(u_min / step) * step)
        u_end = float(np.ceil(u_max / step) * step)
        v_start = float(np.floor(v_min / step) * step)
        v_end = float(np.ceil(v_max / step) * step)

        us = np.arange(u_start, u_end + step * 0.5, step)
        vs = np.arange(v_start, v_end + step * 0.5, step)
        us[np.abs(us) < 1e-5] = 0.0
        vs[np.abs(vs) < 1e-5] = 0.0
        ox, oy, oz = origin

        u_lo, u_hi = float(us[0]), float(us[-1])
        v_lo, v_hi = float(vs[0]), float(vs[-1])

        pts = []
        lines = []
        idx = 0

        axes_pts = []
        axes_lines = []
        axes_idx = 0

        for v in vs:
            is_axis = abs(v) < 1e-4
            if plane == "xy":
                p1 = [ox + u_lo, oy + v, oz]
                p2 = [ox + u_hi, oy + v, oz]
            elif plane == "xz":
                p1 = [ox + u_lo, oy, oz + v]
                p2 = [ox + u_hi, oy, oz + v]
            else:  # yz
                p1 = [ox, oy + u_lo, oz + v]
                p2 = [ox, oy + u_hi, oz + v]

            if is_axis:
                axes_pts.extend([p1, p2])
                axes_lines.extend([2, axes_idx, axes_idx + 1])
                axes_idx += 2
            else:
                pts.extend([p1, p2])
                lines.extend([2, idx, idx + 1])
                idx += 2

        for u in us:
            is_axis = abs(u) < 1e-4
            if plane == "xy":
                p1 = [ox + u, oy + v_lo, oz]
                p2 = [ox + u, oy + v_hi, oz]
            elif plane == "xz":
                p1 = [ox + u, oy, oz + v_lo]
                p2 = [ox + u, oy, oz + v_hi]
            else:  # yz
                p1 = [ox, oy + u, oz + v_lo]
                p2 = [ox, oy + u, oz + v_hi]

            if is_axis:
                axes_pts.extend([p1, p2])
                axes_lines.extend([2, axes_idx, axes_idx + 1])
                axes_idx += 2
            else:
                pts.extend([p1, p2])
                lines.extend([2, idx, idx + 1])
                idx += 2

        grid_mesh = (
            pv.PolyData(np.array(pts, dtype=np.float32), lines=np.array(lines, dtype=np.int32))
            if pts
            else None
        )
        axes_mesh = (
            pv.PolyData(np.array(axes_pts, dtype=np.float32), lines=np.array(axes_lines, dtype=np.int32))
            if axes_pts
            else None
        )
        return grid_mesh, axes_mesh

    # =========================================================================
    # Инструменты замера диаметров (Авто-фитинг и Линейка)
    # =========================================================================

    def _fit_circle_2d(self, pts2d: np.ndarray) -> Optional[Tuple[float, float, float]]:
        """
        Алгебраический фитинг окружности с привязкой к стволу и RANSAC отсевом веток и шума.
        Возвращает: (xc, yc, radius_m).
        """
        if len(pts2d) < 5:
            return None

        # Определяем положение ствола по комлевой зоне (0.25 - 0.85м)
        slice_median = np.median(pts2d, axis=0)
        stem_center = slice_median

        if self.raw_points is not None and len(self.raw_points) > 0:
            if self.slice_mode == "horizontal":
                z_base = float(self.tree_bounds[4])
                base_mask = (self.raw_points[:, 2] >= z_base + 0.25) & (self.raw_points[:, 2] <= z_base + 0.85)
                if np.any(base_mask):
                    base_median = np.median(self.raw_points[base_mask, :2], axis=0)
                    if float(np.hypot(base_median[0] - slice_median[0], base_median[1] - slice_median[1])) <= 0.35:
                        stem_center = base_median

        # Выделяем точки в радиусе 0.45м от центра ствола (исключаем раскидистые нижние ветки)
        dists_to_stem = np.hypot(pts2d[:, 0] - stem_center[0], pts2d[:, 1] - stem_center[1])
        near_stem = dists_to_stem <= 0.45
        if np.count_nonzero(near_stem) >= 8:
            core = pts2d[near_stem]
        else:
            p85 = np.percentile(dists_to_stem, 85)
            core = pts2d[dists_to_stem <= max(0.4, p85)]
            if len(core) < 5:
                core = pts2d

        n = len(core)
        if n < 3:
            return None
        rng = np.random.default_rng(42)
        best_inl = None
        best_cnt = -1
        best_circle = None

        # 60 итераций RANSAC CircleModel
        for _ in range(60):
            if n < 3:
                break
            idx = rng.choice(n, 3, replace=False)
            pts3 = core[idx]
            A = np.column_stack([2 * pts3[:, 0], 2 * pts3[:, 1], np.ones(3)])
            b = pts3[:, 0] ** 2 + pts3[:, 1] ** 2
            try:
                sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
                xc, yc, c = sol
                val = xc ** 2 + yc ** 2 + c
                if val <= 0:
                    continue
                r = float(np.sqrt(val))
                if not (0.020 <= r <= 1.25):  # реалистичный диаметр ствола от 4 см до 250 см
                    continue
                d = np.abs(np.hypot(core[:, 0] - xc, core[:, 1] - yc) - r)
                inl = d < 0.025  # допуск 2.5 см
                cnt = int(np.count_nonzero(inl))
                if cnt > best_cnt:
                    best_cnt = cnt
                    best_inl = inl
                    best_circle = (float(xc), float(yc), r)
            except Exception:
                pass

        # Финальный пересчет МНК по всем инлайерам
        if best_inl is not None and best_cnt >= 5:
            pts_inl = core[best_inl]
            A = np.column_stack([2 * pts_inl[:, 0], 2 * pts_inl[:, 1], np.ones(len(pts_inl))])
            b = pts_inl[:, 0] ** 2 + pts_inl[:, 1] ** 2
            try:
                sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
                xc, yc, c = sol
                val = xc ** 2 + yc ** 2 + c
                if val > 0:
                    r = float(np.sqrt(val))
                    if 0.020 <= r <= 1.25:
                        return float(xc), float(yc), r
            except Exception:
                pass

        return best_circle

    def _render_fitted_circle(
        self, xc: float, yc: float, zc: float, r: float, plane: str = "xy"
    ):
        """Отрисовывает вписанную окружность, крестик центра и диаметр."""
        n_pts = 72
        theta = np.linspace(0, 2 * np.pi, n_pts, endpoint=True)
        cos_t = np.cos(theta)
        sin_t = np.sin(theta)

        if plane == "xy":
            circle_pts = np.column_stack((xc + r * cos_t, yc + r * sin_t, np.full_like(theta, zc)))
            cross_pts = np.array(
                [
                    [xc - 0.04, yc, zc], [xc + 0.04, yc, zc],
                    [xc, yc - 0.04, zc], [xc, yc + 0.04, zc],
                ],
                dtype=np.float32,
            )
            diam_pts = np.array([[xc - r, yc, zc], [xc + r, yc, zc]], dtype=np.float32)
        elif plane == "xz":
            circle_pts = np.column_stack((xc + r * cos_t, np.full_like(theta, yc), zc + r * sin_t))
            cross_pts = np.array(
                [
                    [xc - 0.04, yc, zc], [xc + 0.04, yc, zc],
                    [xc, yc, zc - 0.04], [xc, yc, zc + 0.04],
                ],
                dtype=np.float32,
            )
            diam_pts = np.array([[xc - r, yc, zc], [xc + r, yc, zc]], dtype=np.float32)
        else:  # yz
            circle_pts = np.column_stack((np.full_like(theta, xc), yc + r * cos_t, zc + r * sin_t))
            cross_pts = np.array(
                [
                    [xc, yc - 0.04, zc], [xc, yc + 0.04, zc],
                    [xc, yc, zc - 0.04], [xc, yc, zc + 0.04],
                ],
                dtype=np.float32,
            )
            diam_pts = np.array([[xc, yc - r, zc], [xc, yc + r, zc]], dtype=np.float32)

        c_lines = np.array([n_pts] + list(range(n_pts)), dtype=np.int32)
        circle_mesh = pv.PolyData(np.array(circle_pts, dtype=np.float32), lines=c_lines)

        cross_lines = np.array([2, 0, 1, 2, 2, 3], dtype=np.int32)
        cross_mesh = pv.PolyData(cross_pts, lines=cross_lines)

        diam_lines = np.array([2, 0, 1], dtype=np.int32)
        diam_mesh = pv.PolyData(diam_pts, lines=diam_lines)

        self.plotter.add_mesh(circle_mesh, color="#06d6a0", line_width=3.5, name="fitted_circle")
        self.plotter.add_mesh(cross_mesh, color="#ffd166", line_width=2.5, name="circle_center")
        self.plotter.add_mesh(diam_mesh, color="#ffd166", line_width=2.0, name="circle_diam_line")
        self.plotter.render()

    def _on_auto_fit_clicked(self):
        """Автоматический фитинг окружности ствола. Всегда работает на горизонтальном срезе XY."""
        if self.raw_points is None or len(self.raw_points) == 0:
            return

        # Если режим среза не горизонтальный (или выключен), переключаем на горизонтальный на DBH
        if self.slice_mode in ["none", "vertical_xz", "vertical_yz"]:
            self.combo_slice_mode.blockSignals(True)
            self.spin_slice_pos.blockSignals(True)
            self.slider_slice_pos.blockSignals(True)
            try:
                idx_h = self.combo_slice_mode.findData("horizontal")
                if idx_h >= 0:
                    self.combo_slice_mode.setCurrentIndex(idx_h)
                self.slice_mode = "horizontal"
                self.slider_slice_pos.setEnabled(True)
                self.spin_slice_pos.setEnabled(True)
                self.btn_slice_dbh.setEnabled(True)
                self.btn_slice_view.setEnabled(True)
                self._update_slice_controls_range()
                z_min = float(self.tree_bounds[4])
                z_max = float(self.tree_bounds[5])
                self.slice_pos = max(z_min, min(z_max, z_min + 1.30))
                self.spin_slice_pos.setValue(self.slice_pos)
                self.slider_slice_pos.setValue(int(round(self.slice_pos * 100)))
            finally:
                self.combo_slice_mode.blockSignals(False)
                self.spin_slice_pos.blockSignals(False)
                self.slider_slice_pos.blockSignals(False)
            self._update_slice_ui_visibility()
            self._apply_slice_and_render(reset_camera=False, render=True)

        if self.current_slice_points is None or len(self.current_slice_points) < 6:
            self.lbl_measure_result.setText("Мало точек для вписывания")
            return

        pts = self.current_slice_points
        pts2d = pts[:, :2]
        zc = float(self.slice_pos)
        res = self._fit_circle_2d(pts2d)
        if res is not None:
            xc, yc, r = res
            self._render_fitted_circle(xc, yc, zc, r, plane="xy")
            d_cm = r * 200.0
            self.last_measured_diam = d_cm
            self.lbl_measure_result.setText(f"{d_cm:.1f} см")
            self.btn_apply_diam.setEnabled(True)
            self.btn_apply_diam.setText("В таблицу")
            self.btn_apply_diam.setToolTip(f"Записать измеренный диаметр {d_cm:.1f} см в текущую строку атрибутов дерева")
        else:
            self.lbl_measure_result.setText("Круг не вписан")

    def _ensure_ruler_billboard(self):
        """Гарантирует наличие billboard актера для текста линейки в текущей 3D сцене с учетом DPI."""
        scale = self.plotter.devicePixelRatioF() if hasattr(self.plotter, "devicePixelRatioF") else 1.0
        font_size = max(13, int(round(14 * scale)))
        if self.ruler_billboard is None:
            self.ruler_billboard = vtkBillboardTextActor3D()
            self.ruler_billboard.GetTextProperty().SetFontSize(font_size)
            self.ruler_billboard.GetTextProperty().SetColor(1.0, 0.82, 0.4)  # #ffd166
            self.ruler_billboard.GetTextProperty().SetBold(True)
            self.ruler_billboard.GetTextProperty().SetJustificationToCentered()
            self.ruler_billboard.GetTextProperty().SetVerticalJustificationToBottom()
            self.ruler_billboard.SetVisibility(False)
        else:
            self.ruler_billboard.GetTextProperty().SetFontSize(font_size)

        props = self.plotter.renderer.GetViewProps()
        present = False
        for i in range(props.GetNumberOfItems()):
            if props.GetItemAsObject(i) == self.ruler_billboard:
                present = True
                break
        if not present:
            self.plotter.renderer.AddActor(self.ruler_billboard)

    def _display_to_plane_point(self, disp_x: int, disp_y: int) -> Optional[np.ndarray]:
        """
        Преобразует координаты экрана (в физической системе VTK Display, левый нижний угол)
        в точную 3D точку на плоскости текущего среза или плоскости взгляда камеры.
        Свободная линейка без привязки к точкам (как в QGIS).
        Исключает паразитную Z-глубину и погрешности масштабирования High-DPI экранов.
        """
        win_size = self.plotter.render_window.GetSize()
        win_w = win_size[0] if win_size[0] > 0 else 800
        win_h = win_size[1] if win_size[1] > 0 else 600

        disp_x = max(0, min(win_w, disp_x))
        disp_y = max(0, min(win_h, disp_y))

        coord = pv._vtk.vtkCoordinate()
        coord.SetCoordinateSystemToDisplay()
        coord.SetValue(disp_x, disp_y, 0.0)
        p_near = np.array(coord.GetComputedWorldValue(self.plotter.renderer), dtype=np.float64)

        coord.SetValue(disp_x, disp_y, 1.0)
        p_far = np.array(coord.GetComputedWorldValue(self.plotter.renderer), dtype=np.float64)

        ray = p_far - p_near
        norm_ray = np.linalg.norm(ray)
        if norm_ray < 1e-8:
            return None

        if self.slice_mode == "horizontal":
            z_plane = float(self.slice_pos)
            if abs(ray[2]) < 1e-8:
                return None
            t = (z_plane - p_near[2]) / ray[2]
            pt = p_near + t * ray
            pt[2] = z_plane
            return pt

        elif self.slice_mode == "vertical_xz":
            y_plane = float(self.slice_pos)
            if abs(ray[1]) < 1e-8:
                return None
            t = (y_plane - p_near[1]) / ray[1]
            pt = p_near + t * ray
            pt[1] = y_plane
            return pt

        elif self.slice_mode == "vertical_yz":
            x_plane = float(self.slice_pos)
            if abs(ray[0]) < 1e-8:
                return None
            t = (x_plane - p_near[0]) / ray[0]
            pt = p_near + t * ray
            pt[0] = x_plane
            return pt

        else:  # 'none' - полное 3D облако
            # Проекция на плоскость взгляда камеры, проходящую через точку А.
            # Если точка А еще не поставлена, плоскость проходит через focal_point.
            if getattr(self, "ruler_p1", None) is not None:
                ref_pt = self.ruler_p1
            else:
                ref_pt = np.array(self.plotter.camera.focal_point, dtype=np.float64)
            cam_dir = np.array(self.plotter.camera.direction, dtype=np.float64)
            denom = np.dot(ray, cam_dir)
            if abs(denom) > 1e-8:
                t = np.dot(ref_pt - p_near, cam_dir) / denom
                return p_near + t * ray
            return p_near

    def _clear_ruler_visuals(self):
        """Очищает визуальные элементы линейки."""
        self.plotter.remove_actor("ruler_m1")
        self.plotter.remove_actor("ruler_m2")
        self.plotter.remove_actor("ruler_line")
        self.plotter.remove_actor("ruler_label")
        if self.ruler_billboard is not None:
            self.ruler_billboard.SetVisibility(False)
        self.plotter.render()

    def _qt_pos_to_vtk_display(self, pos) -> Tuple[int, int]:
        """Преобразует логические координаты мыши Qt в физические координаты VTK Display с учётом HiDPI и разных мониторов."""
        pw = max(1, int(self.plotter.width()))
        ph = max(1, int(self.plotter.height()))
        try:
            win_w, win_h = self.plotter.render_window.GetSize()
        except Exception:
            win_w, win_h = 0, 0
        if win_w > 0 and win_h > 0:
            sx = win_w / float(pw)
            sy = win_h / float(ph)
        else:
            dpr = self.plotter.devicePixelRatioF() if hasattr(self.plotter, "devicePixelRatioF") else 1.0
            sx = sy = float(dpr or 1.0)
        disp_x = int(round(pos.x() * sx))
        disp_y = int(round((ph - pos.y() - 1) * sy))
        return disp_x, disp_y

    def _find_main_statusbar(self):
        """Находит QStatusBar главного окна, даже если окно облака точек откреплено."""
        p = self
        while p is not None:
            if isinstance(p, QtWidgets.QMainWindow) and hasattr(p, "statusBar") and p.statusBar():
                return p.statusBar()
            p = p.parentWidget()
        win = self.window()
        if win is not None and hasattr(win, "statusBar") and win.statusBar():
            return win.statusBar()
        return None

    def eventFilter(self, watched, event):
        """Перехват событий мыши и клавиатуры для ластика, отката и линейки с защитой VTK от кириллицы."""
        if watched == self.plotter:
            etype = event.type()
            if etype == QtCore.QEvent.Type.KeyPress:
                mods = event.modifiers()
                has_ctrl = bool(mods & QtCore.Qt.KeyboardModifier.ControlModifier)
                has_alt = bool(mods & QtCore.Qt.KeyboardModifier.AltModifier)
                has_shift = bool(mods & QtCore.Qt.KeyboardModifier.ShiftModifier)
                key = event.key()
                nv_key = event.nativeVirtualKey() if hasattr(event, "nativeVirtualKey") else 0
                txt = (event.text() or "").lower()

                if has_ctrl and not has_alt:
                    if key in (QtCore.Qt.Key.Key_Z, 0x042F, 0x044F) or nv_key == ord("Z") or txt in ("z", "я"):
                        if has_shift:
                            self.redo_eraser()
                        else:
                            self.undo_eraser()
                        event.accept()
                        return True
                    if key in (QtCore.Qt.Key.Key_Y, 0x041D, 0x043D) or nv_key == ord("Y") or txt in ("y", "н"):
                        self.redo_eraser()
                        event.accept()
                        return True

                if not has_ctrl and not has_alt:
                    if key in (QtCore.Qt.Key.Key_E, 0x0423, 0x0443) or nv_key == ord("E") or txt == "у":
                        self.btn_eraser.toggle()
                        event.accept()
                        return True
                    if key in (QtCore.Qt.Key.Key_BracketLeft, 0x0425, 0x0445) or nv_key == 0xDB or txt == "х":
                        if getattr(self, "eraser_active", False):
                            val = max(0.02, round(self.eraser_radius - 0.02, 2))
                            self.spin_eraser_radius.setValue(val)
                        else:
                            self.set_point_size(self.point_size - 1)
                        event.accept()
                        return True
                    if key in (QtCore.Qt.Key.Key_BracketRight, 0x042A, 0x044A) or nv_key == 0xDD or txt == "ъ":
                        if getattr(self, "eraser_active", False):
                            val = min(2.00, round(self.eraser_radius + 0.02, 2))
                            self.spin_eraser_radius.setValue(val)
                        else:
                            self.set_point_size(self.point_size + 1)
                        event.accept()
                        return True

                # Блокируем не-ASCII символы (кириллицу) до передачи в VTK QVTKRenderWindowInteractor
                if event.text() and any(ord(ch) > 127 for ch in event.text()):
                    event.accept()
                    return True

            if getattr(self, "eraser_active", False):
                if etype == QtCore.QEvent.Type.MouseButtonPress:
                    if event.button() == QtCore.Qt.MouseButton.LeftButton:
                        self._is_erasing = True
                        self._current_stroke_indices = []
                        self._eraser_dirty_render = False
                        self._last_eraser_sync_ts = time.monotonic()
                        self._last_brush_render_ts = self._last_eraser_sync_ts
                        pos = event.position() if hasattr(event, "position") else event.pos()
                        disp_x, disp_y = self._qt_pos_to_vtk_display(pos)
                        self._last_brush_disp = (disp_x, disp_y)
                        self._erase_at_display_pos(disp_x, disp_y, render=False, sync_mesh=True)
                        self._update_brush_indicator(disp_x, disp_y, render=True)
                        return True

                elif etype == QtCore.QEvent.Type.MouseMove:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    disp_x, disp_y = self._qt_pos_to_vtk_display(pos)
                    now = time.monotonic()
                    if self._is_erasing:
                        if not (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
                            self._finalize_active_eraser_stroke()
                            self._update_brush_indicator(disp_x, disp_y, render=True)
                            return True
                        should_sync = (now - getattr(self, "_last_eraser_sync_ts", 0.0)) >= 0.045
                        self._erase_at_display_pos(
                            disp_x, disp_y, render=False, update_grid=False, sync_mesh=should_sync
                        )
                        if should_sync:
                            self._last_eraser_sync_ts = now
                            self._last_brush_render_ts = now
                            self._last_brush_disp = (disp_x, disp_y)
                            self._update_brush_indicator(disp_x, disp_y, render=True)
                        elif (now - getattr(self, "_last_brush_render_ts", 0.0)) >= 0.030:
                            self._last_brush_render_ts = now
                            self._last_brush_disp = (disp_x, disp_y)
                            self._update_brush_indicator(disp_x, disp_y, render=True)
                        return True
                    last_disp = getattr(self, "_last_brush_disp", None)
                    if (
                        last_disp is None
                        or abs(disp_x - last_disp[0]) >= 2
                        or abs(disp_y - last_disp[1]) >= 2
                    ) and (now - getattr(self, "_last_brush_render_ts", 0.0)) >= 0.030:
                        self._last_brush_disp = (disp_x, disp_y)
                        self._last_brush_render_ts = now
                        self._update_brush_indicator(disp_x, disp_y, render=True)

                elif etype == QtCore.QEvent.Type.MouseButtonRelease:
                    if event.button() == QtCore.Qt.MouseButton.LeftButton and self._is_erasing:
                        self._finalize_active_eraser_stroke()
                        if getattr(self, "grid_enabled", False):
                            self._update_grid(render=True)
                        else:
                            self.plotter.render()
                        return True

                elif etype == QtCore.QEvent.Type.Leave:
                    self._last_brush_disp = None
                    self.plotter.remove_actor("eraser_brush")
                    self._brush_mesh = None
                    self.plotter.render()

            elif getattr(self, "ruler_active", False):
                if etype in (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.MouseButtonDblClick):
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    vtk_x, vtk_y = self._qt_pos_to_vtk_display(pos)
                    if event.button() == QtCore.Qt.MouseButton.LeftButton:
                        self._on_ruler_click((vtk_x, vtk_y))
                        return True
                    if event.button() == QtCore.Qt.MouseButton.RightButton:
                        self._on_ruler_right_click((vtk_x, vtk_y))
                        return True
                elif etype == QtCore.QEvent.Type.MouseMove and getattr(self, "ruler_p1", None) is not None:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    vtk_x, vtk_y = self._qt_pos_to_vtk_display(pos)
                    self._on_ruler_mouse_move(vtk_x, vtk_y)

        return super().eventFilter(watched, event)

    def _on_ruler_mouse_move(self, vtk_x: int, vtk_y: int):
        """Динамическое растяжение линейки при движении мыши (режим резиновой нити)."""
        if not self.ruler_active or self.ruler_p1 is None:
            return

        pt = self._display_to_plane_point(vtk_x, vtk_y)
        if pt is None:
            return

        if self.slice_mode == "horizontal":
            d_m = float(np.hypot(self.ruler_p1[0] - pt[0], self.ruler_p1[1] - pt[1]))
        elif self.slice_mode == "vertical_xz":
            d_m = float(np.hypot(self.ruler_p1[0] - pt[0], self.ruler_p1[2] - pt[2]))
        elif self.slice_mode == "vertical_yz":
            d_m = float(np.hypot(self.ruler_p1[1] - pt[1], self.ruler_p1[2] - pt[2]))
        else:
            d_m = float(np.linalg.norm(self.ruler_p1 - pt))

        if d_m < 0.002:
            return

        d_cm = d_m * 100.0
        r_marker = max(0.008, min(0.03, self.tree_width * 0.008))

        # 1. Тянущийся отрезок от Точки А к положению курсора
        ruler_line = pv.Line(self.ruler_p1, pt)
        self.plotter.add_mesh(
            ruler_line, color="#ffd166", line_width=3.5, name="ruler_line", reset_camera=False, render=False
        )

        # 2. Подвижный маркер точки Б под курсором
        marker2 = pv.Sphere(radius=r_marker, center=pt)
        self.plotter.add_mesh(
            marker2, color="#ffd166", name="ruler_m2", reset_camera=False, render=False
        )

        # 3. Плавающий 3D бейдж над серединой натягиваемого отрезка
        mid_pt = (self.ruler_p1 + pt) / 2.0
        if d_m >= 1.0:
            badge = f"{d_m:.2f} м"
            dist_str = f"{d_m:.2f} м ({d_cm:.1f} см)"
        else:
            badge = f"{d_cm:.1f} см"
            dist_str = f"{d_cm:.1f} см"

        self._ensure_ruler_billboard()
        self.ruler_billboard.SetPosition(mid_pt[0], mid_pt[1], mid_pt[2])
        self.ruler_billboard.SetInput(badge)
        self.ruler_billboard.SetVisibility(True)

        self.plotter.render()
        self.lbl_measure_result.setText(f"Линейка: {dist_str}")

    def _finalize_ruler_point_b(self, pt: np.ndarray):
        """Фиксирует точку Б и завершает замер (по второму клику ЛКМ или ПКМ)."""
        if self.ruler_p1 is None:
            return

        if self.slice_mode == "horizontal":
            d_m = float(np.hypot(self.ruler_p1[0] - pt[0], self.ruler_p1[1] - pt[1]))
        elif self.slice_mode == "vertical_xz":
            d_m = float(np.hypot(self.ruler_p1[0] - pt[0], self.ruler_p1[2] - pt[2]))
        elif self.slice_mode == "vertical_yz":
            d_m = float(np.hypot(self.ruler_p1[1] - pt[1], self.ruler_p1[2] - pt[2]))
        else:
            d_m = float(np.linalg.norm(self.ruler_p1 - pt))

        if d_m < 0.002:
            self.lbl_measure_result.setText("Точка Б слишком близко к точке А (< 2 мм) — выберите другую точку")
            return

        self.ruler_p2 = pt
        r_marker = max(0.008, min(0.03, self.tree_width * 0.008))
        marker2 = pv.Sphere(radius=r_marker, center=pt)
        ruler_line = pv.Line(self.ruler_p1, self.ruler_p2)

        self.plotter.add_mesh(
            marker2, color="#ffd166", name="ruler_m2", reset_camera=False, render=False
        )
        self.plotter.add_mesh(
            ruler_line, color="#ffd166", line_width=3.5, name="ruler_line", reset_camera=False, render=False
        )

        d_cm = d_m * 100.0
        self.last_measured_diam = d_cm

        if d_m >= 1.0:
            dist_str = f"{d_m:.2f} м ({d_cm:.1f} см)"
            label_badge = f"{d_m:.2f} м"
        else:
            dist_str = f"{d_cm:.1f} см"
            label_badge = f"{d_cm:.1f} см"

        mid_pt = (self.ruler_p1 + self.ruler_p2) / 2.0
        self._ensure_ruler_billboard()
        self.ruler_billboard.SetPosition(mid_pt[0], mid_pt[1], mid_pt[2])
        self.ruler_billboard.SetInput(label_badge)
        self.ruler_billboard.SetVisibility(True)

        self.plotter.render()

        self.lbl_measure_result.setText(f"{dist_str}")
        self.btn_apply_diam.setEnabled(True)
        self.btn_apply_diam.setText("В таблицу")
        self.btn_apply_diam.setToolTip(f"Записать измеренный диаметр {d_cm:.1f} см в текущую строку атрибутов дерева")

        # Сбрасываем точку А: замер зафиксирован, следующий клик начинает новый
        self.ruler_p1 = None

    def _on_ruler_click(self, pos):
        """Обработка клика мыши ЛКМ: 1-й клик ставит точку А, 2-й клик фиксирует точку Б."""
        if not self.ruler_active or self.raw_points is None:
            return

        click_x, click_y = int(pos[0]), int(pos[1])
        pt = self._display_to_plane_point(click_x, click_y)
        if pt is None:
            return

        if self.ruler_p1 is None:
            # Первый клик: точка А
            self.ruler_p1 = pt
            self.ruler_p2 = None
            self._clear_ruler_visuals()
            r_marker = max(0.008, min(0.03, self.tree_width * 0.008))
            marker1 = pv.Sphere(radius=r_marker, center=pt)
            self.plotter.add_mesh(
                marker1, color="#ffd166", name="ruler_m1", reset_camera=False
            )
            self.plotter.render()
            self.lbl_measure_result.setText("Наведите мышь и нажмите для фиксации точки Б...")
        else:
            # Второй клик: фиксация точки Б
            self._finalize_ruler_point_b(pt)

    def _on_ruler_right_click(self, pos):
        """
        Обработка клика ПКМ (вторая кнопка):
        - Если линейка растягивается (задана точка А) -> фиксирует точку Б прямо в месте курсора!
        - Если замер уже зафиксирован или точки А нет -> сбрасывает линейку.
        """
        if not self.ruler_active:
            return

        if self.ruler_p1 is not None:
            # Фиксация второй кнопкой мыши!
            click_x, click_y = int(pos[0]), int(pos[1])
            pt = self._display_to_plane_point(click_x, click_y)
            if pt is not None:
                self._finalize_ruler_point_b(pt)
                return

        # Иначе сброс замера
        self.ruler_p1 = None
        self.ruler_p2 = None
        self._clear_ruler_visuals()
        self.lbl_measure_result.setText("Линейка: укажите точку А")
        if self.last_measured_diam is None:
            self.btn_apply_diam.setEnabled(False)

    def _on_ruler_toggled(self, checked: bool):
        """Включение/выключение динамической свободной линейки с режимом растяжения."""
        if checked and getattr(self, "eraser_active", False):
            self.btn_eraser.setChecked(False)

        self.ruler_active = checked
        self.plotter.setMouseTracking(bool(checked or getattr(self, "eraser_active", False)))
        if checked:
            self.ruler_p1 = None
            self.ruler_p2 = None
            self._clear_ruler_visuals()
            self.plotter.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            self.lbl_measure_result.setText("Шаг 1: укажите точку А...")
        else:
            self.plotter.setCursor(
                QtCore.Qt.CursorShape.CrossCursor
                if getattr(self, "eraser_active", False)
                else QtCore.Qt.CursorShape.ArrowCursor
            )
            self.ruler_p1 = None
            self.ruler_p2 = None
            self._clear_ruler_visuals()
            if self.last_measured_diam is None:
                self.lbl_measure_result.setText("Диаметр: —")
                self.btn_apply_diam.setEnabled(False)

    def _on_apply_diameter_clicked(self):
        """Передает замер диаметра в карточку дерева."""
        if self.last_measured_diam is not None:
            self.diameter_measured.emit(round(float(self.last_measured_diam), 1))

    def _on_clear_measurements_clicked(self):
        """Сбрасывает замеры, скрывает линейку и окружность."""
        try:
            self.plotter.untrack_click_position(side="left")
        except Exception:
            pass
        try:
            self.plotter.untrack_click_position(side="right")
        except Exception:
            pass
        self.ruler_active = False
        self.ruler_p1 = None
        self.ruler_p2 = None
        self._clear_ruler_visuals()
        self.plotter.remove_actor("fitted_circle")
        self.plotter.remove_actor("circle_center")
        self.plotter.remove_actor("circle_diam_line")
        self.plotter.setCursor(
            QtCore.Qt.CursorShape.CrossCursor
            if getattr(self, "eraser_active", False)
            else QtCore.Qt.CursorShape.ArrowCursor
        )
        self.plotter.render()
        self.btn_measure_ruler.setChecked(False)
        self.last_measured_diam = None
        self.lbl_measure_result.setText("Диаметр: —")
        self.btn_apply_diam.setEnabled(False)
        self.btn_apply_diam.setText("В таблицу")

    # =========================================================================
    # Обработчики событий UI (Срезы, подложка, ракурсы)
    # =========================================================================

    def _update_slice_ui_visibility(self):
        """Динамически скрывает неактивные элементы настройки среза в режиме 'none' (Всё облако)."""
        is_sliced = bool(getattr(self, "slice_mode", "none") != "none")
        if hasattr(self, "lbl_slice_pos"):
            self.lbl_slice_pos.setVisible(is_sliced)
        if hasattr(self, "slider_slice_pos"):
            self.slider_slice_pos.setVisible(is_sliced)
        if hasattr(self, "spin_slice_pos"):
            self.spin_slice_pos.setVisible(is_sliced)
        if hasattr(self, "btn_slice_dbh"):
            self.btn_slice_dbh.setVisible(is_sliced)
        if hasattr(self, "lbl_slice_thick"):
            self.lbl_slice_thick.setVisible(is_sliced)
        if hasattr(self, "combo_slice_thick"):
            self.combo_slice_thick.setVisible(is_sliced)
        if hasattr(self, "btn_slice_view"):
            self.btn_slice_view.setVisible(is_sliced)

    def _on_slice_mode_changed(self, idx: int):
        self.slice_mode = self.combo_slice_mode.currentData()
        if self.slice_mode == "horizontal":
            z_min = float(self.tree_bounds[4])
            z_max = float(self.tree_bounds[5])
            self.slice_pos = min(z_max, z_min + 1.30)
        elif self.slice_mode in ["vertical_xz", "vertical_yz"]:
            self.slice_pos = 0.0

        is_sliced = self.slice_mode != "none"
        self.slider_slice_pos.setEnabled(is_sliced)
        self.spin_slice_pos.setEnabled(is_sliced)
        self.btn_slice_dbh.setEnabled(is_sliced)
        self.btn_slice_view.setEnabled(is_sliced)

        if self.ruler_p1 is not None or self.ruler_p2 is not None:
            self.ruler_p1 = None
            self.ruler_p2 = None
            self._clear_ruler_visuals()
            if self.ruler_active and hasattr(self, "lbl_measure_result"):
                self.lbl_measure_result.setText("Линейка: плоскость изменена, укажите точку А")
        self._update_slice_ui_visibility()
        self._update_slice_controls_range()
        self._apply_slice_and_render(reset_camera=False)

    def _on_slice_pos_slider_changed(self, val: int):
        pos = val / 100.0
        self.slice_pos = pos
        if self.ruler_p1 is not None:
            self.ruler_p1 = None
            self._clear_ruler_visuals()
            if self.ruler_active and hasattr(self, "lbl_measure_result"):
                self.lbl_measure_result.setText("Линейка: высота среза изменена, укажите точку А")
        self.spin_slice_pos.blockSignals(True)
        self.spin_slice_pos.setValue(pos)
        self.spin_slice_pos.blockSignals(False)
        self._apply_slice_and_render(reset_camera=False)

    def _on_slice_pos_spin_changed(self, val: float):
        self.slice_pos = val
        if self.ruler_p1 is not None:
            self.ruler_p1 = None
            self._clear_ruler_visuals()
            if self.ruler_active and hasattr(self, "lbl_measure_result"):
                self.lbl_measure_result.setText("Линейка: высота среза изменена, укажите точку А")
        self.slider_slice_pos.blockSignals(True)
        self.slider_slice_pos.setValue(int(round(val * 100)))
        self.slider_slice_pos.blockSignals(False)
        self._apply_slice_and_render(reset_camera=False)

    def _on_slice_dbh_clicked(self):
        self.spin_slice_pos.blockSignals(True)
        self.slider_slice_pos.blockSignals(True)
        try:
            if self.slice_mode == "horizontal":
                z_min = float(self.tree_bounds[4])
                z_max = float(self.tree_bounds[5])
                self.slice_pos = max(z_min, min(z_max, z_min + 1.30))
                self.spin_slice_pos.setValue(self.slice_pos)
                self.slider_slice_pos.setValue(int(round(self.slice_pos * 100)))
            else:
                self.slice_pos = 0.00
                self.spin_slice_pos.setValue(0.00)
                self.slider_slice_pos.setValue(0)
        finally:
            self.spin_slice_pos.blockSignals(False)
            self.slider_slice_pos.blockSignals(False)
        self._apply_slice_and_render(reset_camera=False, render=True)

    def _on_slice_thick_changed(self, idx: int):
        self.slice_thickness = float(self.combo_slice_thick.currentData())
        self._apply_slice_and_render(reset_camera=False)

    def _on_slice_view_clicked(self):
        """Ориентирует камеру перпендикулярно текущему срезу."""
        if self.slice_mode == "horizontal":
            self.view_top()
        elif self.slice_mode == "vertical_xz":
            self.view_front()
        elif self.slice_mode == "vertical_yz":
            self.plotter.view_yz()
            self.plotter.render()
        else:
            self.view_isometric()

    def _on_grid_toggled(self, checked: bool):
        self.grid_enabled = bool(checked)
        if hasattr(self, "lbl_grid_step"):
            self.lbl_grid_step.setVisible(self.grid_enabled)
        if hasattr(self, "combo_grid_step"):
            self.combo_grid_step.setVisible(self.grid_enabled)
        self._update_grid()

    def _on_grid_step_changed(self, idx: int):
        self.grid_step = float(self.combo_grid_step.currentData())
        self._update_grid()

    def _on_color_mode_changed(self, idx: int):
        modes = ["height", "intensity", "rgb", "solid"]
        if 0 <= idx < len(modes):
            self.color_mode = modes[idx]
            self._render_mesh(self.current_mesh, reset_camera=False)

    def set_point_size(self, size: int):
        """Настраивает размер точек в 3D облаке с мгновенным аппаратным обновлением на GPU."""
        val = max(1, min(25, int(size)))
        self.point_size = val

        self.spin_point_size.blockSignals(True)
        self.spin_point_size.setValue(val)
        self.spin_point_size.blockSignals(False)

        actor = self.plotter.actors.get("point_cloud")
        overlay_actor = self.plotter.actors.get("scene_overlay")
        if overlay_actor and hasattr(overlay_actor, "GetProperty"):
            overlay_actor.GetProperty().SetPointSize(float(max(1, val - 1)))
        for spec in SERVICE_RING_SPECS:
            ring_actor = self.plotter.actors.get(f"service_ring_{spec['key']}")
            if ring_actor and hasattr(ring_actor, "GetProperty"):
                ring_actor.GetProperty().SetPointSize(float(max(4, val + 2)))
        if actor and hasattr(actor, "GetProperty"):
            actor.GetProperty().SetPointSize(float(val))
            self.plotter.render()
        elif self.current_mesh is not None:
            self._render_mesh(self.current_mesh, reset_camera=False)

    def _on_point_size_changed(self, val: int):
        self.set_point_size(val)

    def set_floating_state(self, is_floating: bool):
        """Обновляет надпись и иконку кнопки открепления/закрепления окна."""
        is_dark = getattr(self, "is_dark_theme", True)
        if is_floating:
            self.btn_dock_toggle.setText("Закрепить")
            self.btn_dock_toggle.setIcon(get_icon("minimize-2", is_dark=is_dark, size=16))
            self.btn_dock_toggle.setToolTip("Закрепить окно облака точек обратно в главное окно")
        else:
            self.btn_dock_toggle.setText("Открепить")
            self.btn_dock_toggle.setIcon(get_icon("external-link", is_dark=is_dark, size=16))
            self.btn_dock_toggle.setToolTip("Сделать окно облака точек плавающим (для переноса на второй экран)")

    def reset_camera_to_front_fit(self, fill_ratio: float = 0.94):
        """
        Устанавливает ракурс 'Спереди' (Front View / плоскость XZ) и рассчитывает
        дистанцию камеры так, чтобы облако точек максимально заполняло окно без обрезки краев.
        """
        if self.raw_points is None or len(self.raw_points) == 0:
            return

        self.plotter.view_xz()

        bounds = self.tree_bounds
        cx = (bounds[0] + bounds[1]) / 2.0
        cy = (bounds[2] + bounds[3]) / 2.0
        cz = (bounds[4] + bounds[5]) / 2.0
        span_x = max(0.2, bounds[1] - bounds[0])
        span_z = max(0.2, bounds[5] - bounds[4])

        win_size = self.plotter.render_window.GetSize()
        win_w = max(10, win_size[0])
        win_h = max(10, win_size[1])
        aspect = max(0.05, win_w / win_h)

        cam = self.plotter.camera
        va = getattr(cam, "view_angle", 30.0)
        va_rad = math.radians(va / 2.0)

        # Дистанция камеры для максимального растяжения под окно
        dist_h = (span_z / fill_ratio) / (2.0 * math.tan(va_rad))
        dist_w = (span_x / fill_ratio) / (2.0 * math.tan(va_rad) * aspect)
        dist = max(dist_h, dist_w)

        cam.focal_point = (cx, cy, cz)
        cam.position = (cx, cy - dist, cz)
        cam.up = (0.0, 0.0, 1.0)
        self.plotter.reset_camera_clipping_range()
        self.plotter.render()

    def view_isometric(self):
        self.plotter.view_isometric()
        self.plotter.render()

    def view_top(self):
        self.plotter.view_xy()
        self.plotter.render()

    def view_front(self):
        self.reset_camera_to_front_fit()

    def view_side(self):
        self.plotter.view_yz()
        self.plotter.render()

    def _update_eraser_ui_visibility(self):
        """Управляет видимостью отдельной панели отката и настроек ластика."""
        is_active = bool(getattr(self, "eraser_active", False))
        has_changes = bool(self.has_unsaved_changes())
        has_bak = bool(self.has_backup_las())
        has_undo_or_redo = bool(getattr(self, "eraser_undo_stack", None)) or bool(getattr(self, "eraser_redo_stack", None))
        has_erased = bool(self.active_mask is not None and not np.all(self.active_mask))
        show_secondary = bool(is_active or has_changes or has_bak or has_undo_or_redo or has_erased)
        if hasattr(self, "scroll_eraser"):
            self.scroll_eraser.setVisible(show_secondary)
        if hasattr(self, "lbl_eraser_radius"):
            self.lbl_eraser_radius.setVisible(bool(is_active))
            self.spin_eraser_radius.setVisible(bool(is_active))
            self.chk_eraser_through.setVisible(bool(is_active))
            self.btn_eraser_reset.setVisible(bool(show_secondary))
            self.btn_eraser_reset.setEnabled(bool(has_erased))
            self.btn_eraser_undo.setVisible(bool(show_secondary))
            if hasattr(self, "btn_eraser_redo"):
                self.btn_eraser_redo.setVisible(bool(show_secondary))
            if hasattr(self, "btn_eraser_restore_bak"):
                self.btn_eraser_restore_bak.setVisible(bool(show_secondary))
                self.btn_eraser_restore_bak.setEnabled(bool(has_bak))
            self.btn_save_las.setVisible(bool(show_secondary))

    def _finalize_active_eraser_stroke(self):
        """Завершает текущий мазок ластика, фиксирует его в стеке отмены и синхронизирует 3D сцену."""
        if self._is_erasing:
            self._is_erasing = False
            needs_flush = bool(getattr(self, "_eraser_dirty_render", False) or self._current_stroke_indices)
            if self._current_stroke_indices:
                self.eraser_undo_stack.append(np.array(self._current_stroke_indices, dtype=np.int64))
                self._current_stroke_indices = []
                self.eraser_redo_stack.clear()
            if needs_flush:
                self.plotter.remove_actor("fitted_circle")
                self.plotter.remove_actor("circle_center")
                self.plotter.remove_actor("circle_diam_line")
                self._sync_active_points_and_render(render=False, update_grid=False)
                self._eraser_dirty_render = False
            self.btn_eraser_undo.setEnabled(bool(self.eraser_undo_stack))
            if hasattr(self, "btn_eraser_redo"):
                self.btn_eraser_redo.setEnabled(bool(self.eraser_redo_stack))
            has_erased = bool(self.active_mask is not None and not np.all(self.active_mask))
            self.btn_eraser_reset.setEnabled(has_erased)
            self.btn_save_las.setEnabled(self._is_cloud_modified())
            self._update_eraser_ui_visibility()
            if getattr(self, "grid_enabled", False):
                self._update_grid(render=False)

    def _on_eraser_toggled(self, checked: bool):
        """Включение/выключение режима ластика."""
        self.eraser_active = checked
        self.plotter.setMouseTracking(bool(checked or getattr(self, "ruler_active", False)))
        self._refresh_icons()
        self._update_eraser_ui_visibility()

        if checked:
            if getattr(self, "ruler_active", False):
                self.btn_measure_ruler.setChecked(False)
            self.plotter.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            self.lbl_info.setText("Ластик: зажмите левую кнопку мыши и стирайте лишние точки на облаке или срезе")
        else:
            self._finalize_active_eraser_stroke()
            self.plotter.remove_actor("eraser_brush")
            self._brush_mesh = None
            self.plotter.setCursor(
                QtCore.Qt.CursorShape.CrossCursor
                if getattr(self, "ruler_active", False)
                else QtCore.Qt.CursorShape.ArrowCursor
            )
            self.plotter.render()
            if self.raw_points is not None:
                n_erased = int(np.sum(~self.active_mask)) if self.active_mask is not None else 0
                erased_suffix = f" (стерто: {n_erased:,} тчк)" if n_erased > 0 else ""
                self.lbl_info.setText(
                    f"{len(self.raw_points):,} тчк{erased_suffix} | В={self.tree_height:.1f} м | Ш={self.tree_width:.1f} м"
                )

    def _on_eraser_radius_spin_changed(self, val: float):
        self.eraser_radius = float(val)

    def _on_eraser_through_toggled(self, checked: bool):
        self.eraser_through = checked

    def _erase_at_display_pos(
        self,
        disp_x: int,
        disp_y: int,
        render: bool = True,
        update_grid: bool = True,
        sync_mesh: bool = True,
    ):
        """Удаляет точки под курсором ластика на текущей позиции экрана."""
        if self._orig_points is None or self.active_mask is None or self.raw_points is None or len(self.raw_points) == 0:
            return

        active_indices = np.where(self.active_mask)[0]
        if len(active_indices) == 0:
            return

        base_f32 = getattr(self, "_orig_points_f32", None)
        if base_f32 is not None and len(base_f32) == len(self._orig_points):
            pts = base_f32[active_indices]
        else:
            pts = self._orig_points[active_indices]
        erased_local_indices = None

        if self.slice_mode != "none":
            pt = self._display_to_plane_point(disp_x, disp_y)
            if pt is None:
                return

            thick = self.slice_thickness
            r = self.eraser_radius

            if self.slice_mode == "horizontal":
                z_val = self.slice_pos
                in_slice = (pts[:, 2] >= z_val - thick / 2.0) & (pts[:, 2] <= z_val + thick / 2.0)
                dist_2d = np.hypot(pts[:, 0] - pt[0], pts[:, 1] - pt[1])
                erased_local_indices = np.where(in_slice & (dist_2d <= r))[0]

            elif self.slice_mode == "vertical_xz":
                y_val = self.slice_pos
                in_slice = (pts[:, 1] >= y_val - thick / 2.0) & (pts[:, 1] <= y_val + thick / 2.0)
                dist_2d = np.hypot(pts[:, 0] - pt[0], pts[:, 2] - pt[2])
                erased_local_indices = np.where(in_slice & (dist_2d <= r))[0]

            elif self.slice_mode == "vertical_yz":
                x_val = self.slice_pos
                in_slice = (pts[:, 0] >= x_val - thick / 2.0) & (pts[:, 0] <= x_val + thick / 2.0)
                dist_2d = np.hypot(pts[:, 1] - pt[1], pts[:, 2] - pt[2])
                erased_local_indices = np.where(in_slice & (dist_2d <= r))[0]

        else:  # slice_mode == "none" - полное 3D облако
            win_size = self.plotter.render_window.GetSize()
            win_w = win_size[0] if win_size[0] > 0 else 800
            win_h = win_size[1] if win_size[1] > 0 else 600
            disp_x = max(0, min(win_w, disp_x))
            disp_y = max(0, min(win_h, disp_y))

            coord = pv._vtk.vtkCoordinate()
            coord.SetCoordinateSystemToDisplay()
            coord.SetValue(disp_x, disp_y, 0.0)
            p_near = np.asarray(coord.GetComputedWorldValue(self.plotter.renderer), dtype=np.float32)

            coord.SetValue(disp_x, disp_y, 1.0)
            p_far = np.asarray(coord.GetComputedWorldValue(self.plotter.renderer), dtype=np.float32)

            ray = p_far - p_near
            ray_len = float(np.linalg.norm(ray))
            if ray_len < 1e-8:
                return
            u = ray / ray_len

            pts_f32 = pts if pts.dtype == np.float32 else pts.astype(np.float32)
            v = pts_f32 - p_near
            t = np.dot(v, u)
            in_front = t > 0.0

            v_len2 = np.sum(v**2, axis=1)
            d_perp2 = np.maximum(0.0, v_len2 - t**2)
            r2 = float(self.eraser_radius**2)
            in_cylinder = in_front & (d_perp2 <= r2)

            if not self.eraser_through:
                # 3D Сфера вокруг ближайшей к камере точки
                cand_idx = np.where(in_cylinder)[0]
                if len(cand_idx) > 0:
                    t_cand = t[cand_idx]
                    min_i = cand_idx[np.argmin(t_cand)]
                    hit_pt = pts_f32[min_i]
                    dist_hit2 = np.sum((pts_f32 - hit_pt)**2, axis=1)
                    erased_local_indices = np.where(dist_hit2 <= r2)[0]
                else:
                    erased_local_indices = np.array([], dtype=np.int64)
            else:
                erased_local_indices = np.where(in_cylinder)[0]

        if erased_local_indices is not None and len(erased_local_indices) > 0:
            global_indices = active_indices[erased_local_indices]
            self.active_mask[global_indices] = False
            self._current_stroke_indices.extend(global_indices.tolist())
            if sync_mesh:
                self.plotter.remove_actor("fitted_circle")
                self.plotter.remove_actor("circle_center")
                self.plotter.remove_actor("circle_diam_line")
                self._sync_active_points_and_render(render=render, update_grid=update_grid)
                self._eraser_dirty_render = False
                self.btn_eraser_undo.setEnabled(True)
                self.btn_eraser_reset.setEnabled(True)
                self.btn_save_las.setEnabled(self._is_cloud_modified())
                self._update_eraser_ui_visibility()
            else:
                self._eraser_dirty_render = True

    def _update_brush_indicator(self, disp_x: int, disp_y: int, render: bool = True):
        """Отображает визуальный контур кисти ластика под курсором."""
        if not self.eraser_active:
            self.plotter.remove_actor("eraser_brush")
            return

        pt = self._display_to_plane_point(disp_x, disp_y)
        if pt is None:
            self.plotter.remove_actor("eraser_brush")
            return

        r = self.eraser_radius
        theta = np.linspace(0, 2 * np.pi, 32, endpoint=False)
        cos_t = np.cos(theta) * r
        sin_t = np.sin(theta) * r

        if self.slice_mode == "horizontal":
            circle_pts = np.column_stack((pt[0] + cos_t, pt[1] + sin_t, np.full_like(theta, pt[2])))
        elif self.slice_mode == "vertical_xz":
            circle_pts = np.column_stack((pt[0] + cos_t, np.full_like(theta, pt[1]), pt[2] + sin_t))
        elif self.slice_mode == "vertical_yz":
            circle_pts = np.column_stack((np.full_like(theta, pt[0]), pt[1] + cos_t, pt[2] + sin_t))
        else:
            # Ориентируем круг перпендикулярно вектору взгляда камеры
            cam = self.plotter.camera
            cam_dir = np.array(cam.direction, dtype=np.float64)
            norm_dir = np.linalg.norm(cam_dir)
            if norm_dir > 1e-8:
                cam_dir /= norm_dir
            cam_up = np.array(cam.up, dtype=np.float64)
            right = np.cross(cam_dir, cam_up)
            norm_r = np.linalg.norm(right)
            if norm_r > 1e-8:
                right /= norm_r
            up = np.cross(right, cam_dir)
            norm_u = np.linalg.norm(up)
            if norm_u > 1e-8:
                up /= norm_u

            circle_pts = pt + np.outer(cos_t, right) + np.outer(sin_t, up)

        if (
            self._brush_mesh is not None
            and "eraser_brush" in self.plotter.actors
            and len(self._brush_mesh.points) == len(circle_pts)
        ):
            self._brush_mesh.points = np.asarray(circle_pts, dtype=np.float32)
            if render:
                self.plotter.render()
        else:
            c_lines = np.array([33] + list(range(32)) + [0], dtype=np.int32)
            self._brush_mesh = pv.PolyData(np.asarray(circle_pts, dtype=np.float32), lines=c_lines)
            self.plotter.add_mesh(
                self._brush_mesh,
                color="#ff4d6d",
                line_width=2.5,
                name="eraser_brush",
                reset_camera=False,
                render=render,
            )

    def _sync_active_points_and_render(self, render: bool = True, update_grid: bool = True):
        """Синхронизирует текущие массивы точек с active_mask и перерисовывает сцену."""
        if self._orig_points is None or self.active_mask is None:
            return

        self.raw_points = self._orig_points[self.active_mask]
        self.raw_height = self._orig_height[self.active_mask]
        self.raw_intensity = (
            self._orig_intensity[self.active_mask] if self._orig_intensity is not None else None
        )
        self.raw_rgb = (
            self._orig_rgb[self.active_mask] if self._orig_rgb is not None else None
        )

        if len(self.raw_points) > 0:
            z_min = float(np.min(self.raw_points[:, 2]))
            z_max = float(np.max(self.raw_points[:, 2]))
            x_min = float(np.min(self.raw_points[:, 0]))
            x_max = float(np.max(self.raw_points[:, 0]))
            y_min = float(np.min(self.raw_points[:, 1]))
            y_max = float(np.max(self.raw_points[:, 1]))
            self.tree_height = max(0.1, z_max - z_min)
            self.tree_width = max(0.1, max(x_max - x_min, y_max - y_min))
            self.tree_bounds = (x_min, x_max, y_min, y_max, z_min, z_max)

        if update_grid and len(self.raw_points) > 0:
            self._update_slice_controls_range()
        self._apply_slice_and_render(reset_camera=False, render=render, update_grid=update_grid)

    def has_backup_las(self) -> bool:
        """Проверяет наличие файла резервной копии .las.bak на диске для текущего облака."""
        if not self.current_las_path:
            return False
        try:
            bak_path = self.current_las_path.with_suffix(self.current_las_path.suffix + ".bak")
            return bak_path.exists() and bak_path.is_file()
        except Exception:
            return False

    def restore_from_backup_las(self, show_dialog: bool = True) -> bool:
        """
        Восстанавливает исходный файл .las из резервной копии .las.bak на диске,
        перезагружает облако точек и эмитит сигнал cloud_saved для автоматического
        пересчета габаритов (Height_m, Crown_Area_m2) и сброса кэша масок фото.
        """
        if not self.has_backup_las():
            if show_dialog:
                QtWidgets.QMessageBox.information(
                    self,
                    "Восстановление из резервной копии",
                    "Файл резервной копии (.las.bak) не найден для текущего объекта."
                )
            return False

        target_path = Path(self.current_las_path)
        bak_path = target_path.with_suffix(target_path.suffix + ".bak")
        try:
            # Сбрасываем несохраненные правки перед load_las, чтобы автосохранение не перезаписало восстановленный .las
            self.discard_unsaved_changes()
            shutil.copy2(bak_path, target_path)
            self.load_las(target_path)
            self.cloud_saved.emit(target_path)
            if show_dialog:
                QtWidgets.QMessageBox.information(
                    self,
                    "Восстановление успешно",
                    f"Облако точек успешно восстановлено из резервной копии:\n{bak_path.name}\n\n"
                    f"Точек в облаке: {len(self.raw_points) if self.raw_points is not None else 0}"
                )
            return True
        except Exception as e:
            if show_dialog:
                QtWidgets.QMessageBox.critical(
                    self,
                    "Ошибка восстановления",
                    f"Не удалось восстановить облако из резервной копии:\n{e}"
                )
            return False

    def cancel_unsaved_eraser_edits(self):
        """
        Отменяет все несохраненные правки текущей сессии ластика, восстанавливая
        состояние облака до сохраненного (_saved_mask) и перерисовывая сцену.
        """
        self._is_erasing = False
        self._current_stroke_indices = []
        self.eraser_undo_stack.clear()
        self.eraser_redo_stack.clear()
        if self._saved_mask is not None and self.active_mask is not None:
            self.active_mask = self._saved_mask.copy()
            self._sync_active_points_and_render(render=True)
        if getattr(self, "btn_save_las", None):
            self.btn_save_las.setEnabled(False)
        self.btn_eraser_undo.setEnabled(False)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(False)
        n_erased = int(np.sum(~self.active_mask)) if self.active_mask is not None else 0
        self.btn_eraser_reset.setEnabled(n_erased > 0)
        self._update_eraser_ui_visibility()

    def discard_unsaved_changes(self):
        """Сбрасывает флаг несохраненных изменений ластика без записи на диск (для обратной совместимости)."""
        self._is_erasing = False
        self._current_stroke_indices = []
        self.eraser_undo_stack.clear()
        self.eraser_redo_stack.clear()
        self._saved_mask = self.active_mask.copy() if self.active_mask is not None else None
        if getattr(self, "btn_save_las", None):
            self.btn_save_las.setEnabled(False)
        if hasattr(self, "btn_eraser_undo"):
            self.btn_eraser_undo.setEnabled(False)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(False)
        self._update_eraser_ui_visibility()

    @staticmethod
    def _unpack_eraser_entry(entry) -> Tuple[str, np.ndarray]:
        if isinstance(entry, tuple) and len(entry) == 2:
            return str(entry[0]), np.asarray(entry[1], dtype=np.int64)
        return "erase", np.asarray(entry, dtype=np.int64)

    def undo_eraser(self):
        """Отменяет последний мазок ластика (или сброс точек) по Ctrl+Z."""
        if self._is_erasing:
            self._finalize_active_eraser_stroke()
        if not self.eraser_undo_stack or self.active_mask is None:
            return
        raw_entry = self.eraser_undo_stack.pop()
        op, idx_arr = self._unpack_eraser_entry(raw_entry)
        changed_count = 0
        if len(idx_arr) > 0:
            valid_idx = idx_arr[(idx_arr >= 0) & (idx_arr < len(self.active_mask))]
            if len(valid_idx) > 0:
                if op == "restore":
                    self.active_mask[valid_idx] = False
                else:
                    self.active_mask[valid_idx] = True
                changed_count = len(valid_idx)
        self.eraser_redo_stack.append(("restore", idx_arr) if op == "restore" else idx_arr)
        self.plotter.remove_actor("fitted_circle")
        self.plotter.remove_actor("circle_center")
        self.plotter.remove_actor("circle_diam_line")
        self._sync_active_points_and_render(render=True)
        self.btn_eraser_undo.setEnabled(len(self.eraser_undo_stack) > 0)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(len(self.eraser_redo_stack) > 0)
        n_erased = int(np.sum(~self.active_mask))
        self.btn_eraser_reset.setEnabled(n_erased > 0)
        self.btn_save_las.setEnabled(self._is_cloud_modified())
        self._update_eraser_ui_visibility()
        sb = self._find_main_statusbar()
        if sb is not None:
            verb = "скрыто обратно" if op == "restore" else "возвращено"
            sb.showMessage(
                f"Откат ластика: {verb} {changed_count:,} тчк (шагов отката осталось: {len(self.eraser_undo_stack)}).",
                3000,
            )

    def redo_eraser(self):
        """Повторяет последнее отменённое действие ластика (Ctrl+Y / Ctrl+Shift+Z)."""
        if self._is_erasing:
            self._finalize_active_eraser_stroke()
        if not self.eraser_redo_stack or self.active_mask is None:
            return
        raw_entry = self.eraser_redo_stack.pop()
        op, idx_arr = self._unpack_eraser_entry(raw_entry)
        changed_count = 0
        if len(idx_arr) > 0:
            valid_idx = idx_arr[(idx_arr >= 0) & (idx_arr < len(self.active_mask))]
            if len(valid_idx) > 0:
                if op == "restore":
                    self.active_mask[valid_idx] = True
                else:
                    self.active_mask[valid_idx] = False
                changed_count = len(valid_idx)
        self.eraser_undo_stack.append(("restore", idx_arr) if op == "restore" else idx_arr)
        self.plotter.remove_actor("fitted_circle")
        self.plotter.remove_actor("circle_center")
        self.plotter.remove_actor("circle_diam_line")
        self._sync_active_points_and_render(render=True)
        self.btn_eraser_undo.setEnabled(len(self.eraser_undo_stack) > 0)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(len(self.eraser_redo_stack) > 0)
        n_erased = int(np.sum(~self.active_mask))
        self.btn_eraser_reset.setEnabled(n_erased > 0)
        self.btn_save_las.setEnabled(self._is_cloud_modified())
        self._update_eraser_ui_visibility()
        sb = self._find_main_statusbar()
        if sb is not None:
            verb = "возвращено" if op == "restore" else "удалено"
            sb.showMessage(
                f"Повтор ластика: {verb} {changed_count:,} тчк (шагов отката: {len(self.eraser_undo_stack)}).",
                3000,
            )

    def reset_erased_points(self):
        """Восстанавливает все точки в текущем облаке (с возможностью отмены по Ctrl+Z)."""
        if self._is_erasing:
            self._finalize_active_eraser_stroke()
        if self.active_mask is None or self._orig_points is None:
            return
        if np.all(self.active_mask):
            return
        erased_idx = np.where(~self.active_mask)[0]
        self.eraser_undo_stack.append(("restore", erased_idx))
        self.eraser_redo_stack.clear()
        self.active_mask.fill(True)
        self.plotter.remove_actor("fitted_circle")
        self.plotter.remove_actor("circle_center")
        self.plotter.remove_actor("circle_diam_line")
        self._sync_active_points_and_render(render=True)
        self.btn_eraser_reset.setEnabled(False)
        self.btn_save_las.setEnabled(self._is_cloud_modified())
        self.btn_eraser_undo.setEnabled(True)
        if hasattr(self, "btn_eraser_redo"):
            self.btn_eraser_redo.setEnabled(False)
        self._update_eraser_ui_visibility()

    def save_cleaned_las(self, custom_path: Optional[Path] = None, show_dialog: bool = True) -> bool:
        """
        Атомарно сохраняет очищенное облако точек в файл .las/.laz с созданием резервной копии .bak.
        Эмитит сигнал cloud_saved(target_path) при успешном сохранении.
        """
        if self._is_erasing:
            self._finalize_active_eraser_stroke()
        if isinstance(custom_path, bool):
            custom_path = None
        target_path = custom_path or self.current_las_path
        if target_path is None or self._orig_las is None or self.active_mask is None:
            return False

        if not np.any(self.active_mask):
            return False

        target_path = Path(target_path)
        tmp_path = target_path.with_name(f".{target_path.stem}.tmp_{uuid.uuid4().hex[:8]}{target_path.suffix}")
        try:
            bak_path = target_path.with_suffix(target_path.suffix + ".bak")
            if target_path.exists() and not bak_path.exists():
                shutil.copy2(target_path, bak_path)

            clean_las = self._orig_las[self.active_mask]
            clean_las.write(str(tmp_path))
            os.replace(str(tmp_path), str(target_path))
            self._saved_mask = self.active_mask.copy()
            self.btn_save_las.setEnabled(False)
            self._update_eraser_ui_visibility()
            n_erased = int(np.sum(~self.active_mask))

            sb = self._find_main_statusbar()
            if sb is not None:
                sb.showMessage(
                    f"Облако {target_path.name} сохранено ({len(clean_las.x):,} тчк, стерто: {n_erased:,})",
                    6000,
                )
            elif show_dialog:
                QtWidgets.QMessageBox.information(
                    self,
                    "Облако точек сохранено",
                    f"Файл успешно сохранен:\n{target_path.name}\n\n"
                    f"Сохранено точек: {len(clean_las.x):,}\n"
                    f"Удалено точек: {n_erased:,}\n"
                    f"Резервная копия: {bak_path.name}",
                )

            # Эмитим сигнал для синхронизации метрик и фотомасок в главном окне
            self.cloud_saved.emit(target_path)
            return True
        except Exception as e:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
            if show_dialog:
                QtWidgets.QMessageBox.critical(
                    self, "Ошибка сохранения", f"Не удалось сохранить .las:\n{e}"
                )
            return False

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == QtCore.Qt.Key.Key_E:
            self.btn_eraser.toggle()
            event.accept()
            return
        if event.key() == QtCore.Qt.Key.Key_BracketLeft:
            if self.eraser_active:
                val = max(0.02, round(self.eraser_radius - 0.02, 2))
                self.spin_eraser_radius.setValue(val)
                event.accept()
                return
            else:
                self.set_point_size(self.point_size - 1)
                event.accept()
                return
        if event.key() == QtCore.Qt.Key.Key_BracketRight:
            if self.eraser_active:
                val = min(2.00, round(self.eraser_radius + 0.02, 2))
                self.spin_eraser_radius.setValue(val)
                event.accept()
                return
            else:
                self.set_point_size(self.point_size + 1)
                event.accept()
                return
        if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            if event.key() == QtCore.Qt.Key.Key_Z:
                if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier:
                    self.redo_eraser()
                else:
                    self.undo_eraser()
                event.accept()
                return
            elif event.key() == QtCore.Qt.Key.Key_Y:
                self.redo_eraser()
                event.accept()
                return
        super().keyPressEvent(event)

    def close_plotter(self):
        """Безопасно и однократно закрывает 3D-холст PyVistaQt при завершении работы."""
        plotter = getattr(self, "plotter", None)
        if plotter is None:
            return
        if getattr(self, "_plotter_closed", False) or getattr(plotter, "_closed", False):
            return
        try:
            from PyQt6 import sip
            if sip.isdeleted(plotter):
                self._plotter_closed = True
                return
        except Exception:
            pass
        close_fn = getattr(plotter, "close", None)
        is_mocked = getattr(close_fn, "__name__", "") == "<lambda>"
        try:
            plotter.close()
        except Exception:
            pass
        if not is_mocked:
            self._plotter_closed = True

    def closeEvent(self, event):
        self.shutdown_scene_index()
        self.close_plotter()
        super().closeEvent(event)

    # =========================================================================
    # Наложение полного исходного облака сцены вокруг объекта
    # =========================================================================

    def _update_scene_overlay_controls_visibility(self):
        has_scene = self.scene_cloud_path is not None and Path(self.scene_cloud_path).is_file()
        show_radius = has_scene and self.scene_overlay_enabled
        if hasattr(self, "scroll_scene"):
            self.scroll_scene.setVisible(has_scene)
        if hasattr(self, "btn_scene_overlay"):
            self.btn_scene_overlay.setVisible(has_scene)
            self.btn_scene_overlay.updateGeometry()
        if hasattr(self, "lbl_scene_radius"):
            self.lbl_scene_radius.setVisible(show_radius)
        if hasattr(self, "spin_scene_radius"):
            self.spin_scene_radius.setVisible(show_radius)
        if hasattr(self, "lbl_scene_color"):
            self.lbl_scene_color.setVisible(show_radius)
        if hasattr(self, "combo_scene_color"):
            self.combo_scene_color.setVisible(show_radius)
        if hasattr(self, "lbl_scene_info"):
            self.lbl_scene_info.setVisible(has_scene)
        if hasattr(self, "bar_scene"):
            self.bar_scene.adjustSize()

    def set_scene_overlay_radius(self, radius_m: float):
        val = max(0.1, min(20.0, round(float(radius_m), 1)))
        self.scene_overlay_radius = val
        if hasattr(self, "spin_scene_radius"):
            self.spin_scene_radius.blockSignals(True)
            self.spin_scene_radius.setValue(val)
            self.spin_scene_radius.blockSignals(False)

    def set_scene_overlay_color_mode(self, mode: str):
        valid_modes = ("contrast", "rgb", "height", "intensity")
        target = mode if mode in valid_modes else "contrast"
        self.scene_overlay_color_mode = target
        if hasattr(self, "combo_scene_color"):
            idx = self.combo_scene_color.findData(target)
            if idx >= 0:
                self.combo_scene_color.blockSignals(True)
                self.combo_scene_color.setCurrentIndex(idx)
                self.combo_scene_color.blockSignals(False)
        if self.scene_overlay_enabled and self._scene_index is not None:
            self._update_scene_overlay(render=True)

    def _on_scene_color_mode_changed(self, idx: int):
        mode = self.combo_scene_color.itemData(idx) if hasattr(self, "combo_scene_color") else "contrast"
        self.scene_overlay_color_mode = mode if mode in ("contrast", "rgb", "height", "intensity") else "contrast"
        if self.scene_overlay_enabled and self._scene_index is not None:
            self._update_scene_overlay(render=True)

    def shutdown_scene_index(self):
        """Безопасно останавливает фоновую индексацию и закрывает memory-map сцены."""
        if getattr(self, "_scene_radius_timer", None) is not None:
            self._scene_radius_timer.stop()
        worker = getattr(self, "_scene_worker", None)
        self._scene_worker = None
        if worker is not None:
            try:
                worker.cancel()
                try:
                    worker.progress_changed.disconnect(self._on_scene_index_progress)
                except Exception:
                    pass
                try:
                    worker.index_ready.disconnect(self._on_scene_index_ready)
                except Exception:
                    pass
                try:
                    worker.index_failed.disconnect(self._on_scene_index_failed)
                except Exception:
                    pass
                if worker.isRunning():
                    if not worker.wait(2000):
                        # Держим ссылку до естественного завершения, чтобы Qt не уничтожил активный QThread
                        retired = getattr(self, "_retired_scene_workers", None)
                        if retired is None:
                            retired = []
                            self._retired_scene_workers = retired
                        retired.append(worker)
                        worker.setParent(None)
                        worker.finished.connect(
                            lambda w=worker, r=retired: (
                                r.remove(w) if w in r else None,
                                w.deleteLater(),
                            )
                        )
            except Exception:
                pass
        idx = getattr(self, "_scene_index", None)
        self._scene_index = None
        if idx is not None:
            try:
                idx.close()
            except Exception:
                pass

    def set_scene_cloud(self, scene_path: Optional[Path], cache_root: Optional[Path] = None):
        """Подключает полное исходное облако сцены из корня проекта (или отключает, если его нет)."""
        target = Path(scene_path) if scene_path is not None else None
        if target is not None and not target.is_file():
            target = None

        self.shutdown_scene_index()
        self.scene_cloud_path = target
        self._scene_cache_root = cache_root
        self._scene_raw_points = None
        self._scene_raw_rgb = None
        self._scene_raw_intensity = None

        try:
            self.plotter.remove_actor("scene_overlay")
        except Exception:
            pass

        if target is None:
            self.scene_overlay_enabled = False
            if hasattr(self, "btn_scene_overlay"):
                self.btn_scene_overlay.blockSignals(True)
                self.btn_scene_overlay.setChecked(False)
                self.btn_scene_overlay.setText("Наложить исходное облако")
                self.btn_scene_overlay.blockSignals(False)
            self._update_scene_overlay_controls_visibility()
            self._refresh_icons()
            return

        self._update_scene_overlay_controls_visibility()

        index_dir = get_scene_index_dir(target, cache_root=cache_root)
        if is_index_ready(index_dir):
            try:
                self._scene_index = SceneCloudIndex(index_dir)
                if hasattr(self, "lbl_scene_info"):
                    self.lbl_scene_info.setText(f"{target.name} ({self._scene_index.total_points:,} тчк)")
                self.scene_index_status.emit(
                    f"Исходное облако подключено ({target.name}, индекс готов)."
                )
                if hasattr(self, "btn_scene_overlay"):
                    self.btn_scene_overlay.setText("Наложить исходное облако")
                if self.scene_overlay_enabled:
                    self._refresh_scene_query()
                    self._update_scene_overlay(render=True)
                return
            except Exception:
                self._scene_index = None

        # Строим индекс в фоне без блокировки интерфейса
        if hasattr(self, "btn_scene_overlay"):
            self.btn_scene_overlay.setText("Наложить исходное облако (индекс…)")
        if hasattr(self, "lbl_scene_info"):
            self.lbl_scene_info.setText(f"{target.name}: индексация 0%…")
        self.scene_index_status.emit(f"Индексация исходного облака {target.name}: 0%…")
        worker = SceneIndexBuildWorker(target, cache_root=cache_root, parent=self)
        worker.progress_changed.connect(self._on_scene_index_progress)
        worker.index_ready.connect(self._on_scene_index_ready)
        worker.index_failed.connect(self._on_scene_index_failed)
        self._scene_worker = worker
        worker.start()

    def _on_scene_index_progress(self, pct: int):
        if self._scene_worker is None:
            return
        name = self.scene_cloud_path.name if self.scene_cloud_path else ""
        if hasattr(self, "lbl_scene_info"):
            self.lbl_scene_info.setText(f"{name}: индексация {pct}%…")
        self.scene_index_status.emit(f"Индексация исходного облака {name}: {pct}%…")

    def _on_scene_index_ready(self, scene_path: Path, index_dir: Path):
        if self.scene_cloud_path is None or Path(scene_path) != self.scene_cloud_path:
            return
        self._scene_worker = None
        try:
            self._scene_index = SceneCloudIndex(index_dir)
        except Exception as ex:
            self._on_scene_index_failed(scene_path, str(ex))
            return

        if hasattr(self, "btn_scene_overlay"):
            self.btn_scene_overlay.setText("Наложить исходное облако")
        if hasattr(self, "lbl_scene_info"):
            self.lbl_scene_info.setText(
                f"{self.scene_cloud_path.name} ({self._scene_index.total_points:,} тчк)"
            )
        self.scene_index_status.emit(
            f"Исходное облако {self.scene_cloud_path.name} проиндексировано и готово к наложению."
        )
        if self.scene_overlay_enabled:
            self._refresh_scene_query()
            self._update_scene_overlay(render=True)

    def _on_scene_index_failed(self, scene_path: Path, err_msg: str):
        if self.scene_cloud_path is None or Path(scene_path) != self.scene_cloud_path:
            return
        self._scene_worker = None
        if hasattr(self, "btn_scene_overlay"):
            self.btn_scene_overlay.setText("Наложить исходное облако")
        if hasattr(self, "lbl_scene_info"):
            self.lbl_scene_info.setText(f"{self.scene_cloud_path.name}: ошибка индексации")
        self.scene_index_status.emit(f"Не удалось проиндексировать сцену: {err_msg}")

    def _on_scene_overlay_toggled(self, checked: bool):
        self.scene_overlay_enabled = bool(checked)
        self._update_scene_overlay_controls_visibility()
        self._refresh_icons()
        if not self.scene_overlay_enabled:
            self.plotter.remove_actor("scene_overlay")
            if hasattr(self, "lbl_scene_info") and self.scene_cloud_path is not None:
                if self._scene_index is not None:
                    self.lbl_scene_info.setText(f"{self.scene_cloud_path.name} ({self._scene_index.total_points:,} тчк)")
                else:
                    self.lbl_scene_info.setText("")
            self.plotter.render()
            return

        if self._scene_index is None:
            if self._scene_worker is not None and self._scene_worker.isRunning():
                self.scene_index_status.emit("Дождитесь завершения индексации исходного облака…")
            elif self.scene_cloud_path is not None:
                self.set_scene_cloud(self.scene_cloud_path, cache_root=self._scene_cache_root)
            return

        self._refresh_scene_query()
        self._update_scene_overlay(render=True)

    def _on_scene_radius_changed(self, val: float):
        self.scene_overlay_radius = max(0.1, min(20.0, float(val)))
        if not self.scene_overlay_enabled or self._scene_index is None:
            return
        self._scene_radius_timer.start()

    def _apply_scene_radius_query(self):
        if not self.scene_overlay_enabled or self._scene_index is None:
            return
        self._refresh_scene_query()
        self._update_scene_overlay(render=True)

    def _refresh_scene_query(self):
        if (
            self._scene_index is None
            or self._tree_world_center_x is None
            or self._tree_world_center_y is None
            or self._tree_world_z_min is None
        ):
            self._scene_raw_points = None
            self._scene_raw_rgb = None
            self._scene_raw_intensity = None
            return
        pts, rgb_arr, inten_arr = self._scene_index.query_cylinder_with_attrs(
            center_x=self._tree_world_center_x,
            center_y=self._tree_world_center_y,
            z_min=self._tree_world_z_min,
            radius_m=self.scene_overlay_radius,
            include_attrs=True,
        )
        self._scene_raw_points = pts
        self._scene_raw_rgb = rgb_arr
        self._scene_raw_intensity = inten_arr

    def _update_scene_overlay(self, render: bool = True):
        if (
            not self.scene_overlay_enabled
            or self._scene_index is None
            or self._tree_world_center_x is None
        ):
            self.plotter.remove_actor("scene_overlay")
            if render:
                self.plotter.render()
            return

        if getattr(self, "_is_erasing", False) and "scene_overlay" in self.plotter.actors:
            return

        if self._scene_raw_points is None:
            self._refresh_scene_query()

        pts = self._scene_raw_points
        if pts is None or len(pts) == 0:
            self.plotter.remove_actor("scene_overlay")
            if render:
                self.plotter.render()
            return

        rgb_full = self._scene_raw_rgb
        inten_full = self._scene_raw_intensity
        thick = self.slice_thickness
        if self.slice_mode == "horizontal":
            mask = (pts[:, 2] >= self.slice_pos - thick / 2.0) & (pts[:, 2] <= self.slice_pos + thick / 2.0)
        elif self.slice_mode == "vertical_xz":
            mask = (pts[:, 1] >= self.slice_pos - thick / 2.0) & (pts[:, 1] <= self.slice_pos + thick / 2.0)
        elif self.slice_mode == "vertical_yz":
            mask = (pts[:, 0] >= self.slice_pos - thick / 2.0) & (pts[:, 0] <= self.slice_pos + thick / 2.0)
        else:
            mask = None

        if mask is not None:
            pts_view = pts[mask]
            rgb_view = rgb_full[mask] if (rgb_full is not None and len(rgb_full) == len(pts)) else None
            inten_view = inten_full[mask] if (inten_full is not None and len(inten_full) == len(pts)) else None
        else:
            pts_view = pts
            rgb_view = rgb_full if (rgb_full is not None and len(rgb_full) == len(pts)) else None
            inten_view = inten_full if (inten_full is not None and len(inten_full) == len(pts)) else None

        if len(pts_view) == 0:
            self.plotter.remove_actor("scene_overlay")
            if hasattr(self, "lbl_scene_info") and self.scene_cloud_path is not None:
                self.lbl_scene_info.setText("0 тчк")
            if render:
                self.plotter.render()
            return

        overlay_mesh = pv.PolyData(np.ascontiguousarray(pts_view, dtype=np.float32))
        mode = getattr(self, "scene_overlay_color_mode", "contrast")
        scalars = None
        use_rgb = False
        color = None
        cmap = None
        opacity = 0.52
        hint_suffix = ""

        if mode == "rgb":
            if rgb_view is not None and len(rgb_view) == len(pts_view):
                overlay_mesh["RGB"] = np.ascontiguousarray(rgb_view, dtype=np.uint8)
                scalars = "RGB"
                use_rgb = True
                opacity = 0.80
            else:
                color = "#c77dff"
                hint_suffix = " (нет RGB)"
        elif mode == "height":
            overlay_mesh["Height"] = np.ascontiguousarray(pts_view[:, 2], dtype=np.float32)
            scalars = "Height"
            cmap = self.current_cmap
            opacity = 0.68
        elif mode == "intensity":
            if inten_view is not None and len(inten_view) == len(pts_view):
                overlay_mesh["Intensity"] = np.ascontiguousarray(inten_view, dtype=np.float32)
                scalars = "Intensity"
                cmap = "gray"
                opacity = 0.72
            else:
                color = "#c77dff"
                hint_suffix = " (нет инт.)"
        else:
            color = "#c77dff"

        if hasattr(self, "lbl_scene_info") and self.scene_cloud_path is not None:
            self.lbl_scene_info.setText(f"{len(pts_view):,} тчк{hint_suffix}")

        self.plotter.add_mesh(
            overlay_mesh,
            scalars=scalars,
            rgb=use_rgb,
            color=color,
            cmap=cmap,
            opacity=opacity,
            point_size=max(1, self.point_size - 1),
            render_points_as_spheres=False,
            show_scalar_bar=False,
            name="scene_overlay",
            render=False,
        )
        self.plotter.reset_camera_clipping_range()
        if render:
            self.plotter.render()

    # =========================================================================
    # Наложение окружностей ствола из папки Services/ (Auto_Pipeline_Lite)
    # =========================================================================

    def _update_service_rings_controls_visibility(self):
        has_project_svc = bool(getattr(self, "_project_has_service_rings", False))
        has_any_for_obj = bool(self._current_service_ring_paths)
        show_bar = has_project_svc or has_any_for_obj
        if hasattr(self, "scroll_services"):
            self.scroll_services.setVisible(show_bar)
        show_layers = show_bar and self.service_rings_enabled
        chk_map = {
            "best": getattr(self, "chk_ring_best", None),
            "plus2cm": getattr(self, "chk_ring_plus2cm", None),
            "plus4cm": getattr(self, "chk_ring_plus4cm", None),
        }
        for key, chk in chk_map.items():
            if chk is not None:
                chk.setVisible(show_layers)
                chk.setEnabled(show_layers and key in self._current_service_ring_paths)
        if hasattr(self, "btn_focus_service_ring"):
            self.btn_focus_service_ring.setVisible(show_bar)
            self.btn_focus_service_ring.setEnabled(has_any_for_obj and self._best_ring_z_rel is not None)
        if hasattr(self, "lbl_service_rings_info"):
            self.lbl_service_rings_info.setVisible(show_bar)
        if hasattr(self, "bar_services"):
            self.bar_services.adjustSize()

    def set_project_has_service_rings(self, has_services: bool):
        self._project_has_service_rings = bool(has_services)
        self._update_service_rings_controls_visibility()

    def set_service_rings(
        self,
        rings: Optional[Dict[str, Path]],
        has_project_services: Optional[bool] = None,
        ring_counts: Optional[Dict[str, Any]] = None,
    ):
        if has_project_services is not None:
            self._project_has_service_rings = bool(has_project_services)
        self._current_service_ring_paths = {
            k: Path(p) for k, p in (rings or {}).items() if p is not None and Path(p).is_file()
        }
        self._current_service_ring_counts = dict(ring_counts or {})
        self._service_ring_data.clear()
        self._best_ring_z_rel = None
        self._best_ring_diam_cm = None
        self._update_service_rings_overlay(render=True)

    def set_service_rings_prefs(self, enabled: bool, best: bool, plus2cm: bool, plus4cm: bool):
        self.service_rings_enabled = bool(enabled)
        self.service_ring_layers["best"] = bool(best)
        self.service_ring_layers["plus2cm"] = bool(plus2cm)
        self.service_ring_layers["plus4cm"] = bool(plus4cm)
        if hasattr(self, "btn_service_rings"):
            self.btn_service_rings.blockSignals(True)
            self.btn_service_rings.setChecked(self.service_rings_enabled)
            self.btn_service_rings.blockSignals(False)
        for key, attr in (
            ("best", "chk_ring_best"),
            ("plus2cm", "chk_ring_plus2cm"),
            ("plus4cm", "chk_ring_plus4cm"),
        ):
            chk = getattr(self, attr, None)
            if chk is not None:
                chk.blockSignals(True)
                chk.setChecked(self.service_ring_layers[key])
                chk.blockSignals(False)
        self._refresh_icons()
        if self._current_service_ring_paths and self._tree_world_center_x is not None:
            self._update_service_rings_overlay(render=True)
        else:
            self._update_service_rings_controls_visibility()

    def _on_service_rings_toggled(self, checked: bool):
        self.service_rings_enabled = bool(checked)
        self._refresh_icons()
        self._update_service_rings_overlay(render=True)

    def _on_service_ring_layer_toggled(self, key: str, checked: bool):
        self.service_ring_layers[key] = bool(checked)
        self._update_service_rings_overlay(render=True)

    def _load_service_ring_arrays(self, key: str) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        if key in self._service_ring_data:
            return self._service_ring_data[key]
        ring_path = self._current_service_ring_paths.get(key)
        if ring_path is None or not ring_path.is_file() or self._tree_world_center_x is None:
            return None
        try:
            las = laspy.read(str(ring_path))
            if len(las.x) == 0:
                return None
            pts_x = np.asarray(las.x, dtype=np.float64) - self._tree_world_center_x
            pts_y = np.asarray(las.y, dtype=np.float64) - self._tree_world_center_y
            pts_z = np.asarray(las.z, dtype=np.float64) - self._tree_world_z_min
            pts_rel = np.column_stack((pts_x, pts_y, pts_z)).astype(np.float32)

            fallback_rgb = (0, 255, 0)
            for spec in SERVICE_RING_SPECS:
                if spec["key"] == key:
                    fallback_rgb = spec["color_rgb"]
                    break

            rgb_u8 = None
            if hasattr(las, "red") and len(las.red) == len(pts_rel):
                r_raw = np.asarray(las.red, dtype=np.float32)
                g_raw = np.asarray(las.green, dtype=np.float32)
                b_raw = np.asarray(las.blue, dtype=np.float32)
                max_val = max(float(np.max(r_raw)), float(np.max(g_raw)), float(np.max(b_raw)))
                if max_val > 0.0:
                    scale_div = 256.0 if max_val > 255.0 else 1.0
                    rgb_u8 = np.column_stack((
                        np.clip(r_raw / scale_div, 0, 255).astype(np.uint8),
                        np.clip(g_raw / scale_div, 0, 255).astype(np.uint8),
                        np.clip(b_raw / scale_div, 0, 255).astype(np.uint8),
                    ))
            if rgb_u8 is None:
                rgb_u8 = np.tile(np.array(fallback_rgb, dtype=np.uint8), (len(pts_rel), 1))

            self._service_ring_data[key] = (
                np.ascontiguousarray(pts_rel, dtype=np.float32),
                np.ascontiguousarray(rgb_u8, dtype=np.uint8),
            )
            return self._service_ring_data[key]
        except Exception:
            return None

    def _format_service_ring_count(self, val: Any) -> Optional[str]:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return None
        s = str(val).strip()
        if not s or s.lower() in ("nan", "none"):
            return None
        try:
            f = float(s.replace(",", "."))
            if not np.isfinite(f):
                return None
            return str(int(round(f)))
        except (ValueError, TypeError):
            return None

    def _update_service_rings_overlay(self, render: bool = True):
        if getattr(self, "_is_erasing", False):
            return

        self._best_ring_z_rel = None
        self._best_ring_diam_cm = None

        if self._current_service_ring_paths and self._tree_world_center_x is not None:
            ref_key = "best" if "best" in self._current_service_ring_paths else next(iter(self._current_service_ring_paths))
            ref_data = self._load_service_ring_arrays(ref_key)
            if ref_data is not None and len(ref_data[0]) >= 3:
                pts_ref = ref_data[0]
                center = np.mean(pts_ref, axis=0)
                self._best_ring_z_rel = float(center[2])
                self._best_ring_diam_cm = 200.0 * float(np.median(np.linalg.norm(pts_ref - center, axis=1)))

        for spec in SERVICE_RING_SPECS:
            key = spec["key"]
            actor_name = f"service_ring_{key}"
            should_show = (
                self.service_rings_enabled
                and bool(self.service_ring_layers.get(key, False))
                and key in self._current_service_ring_paths
                and self._tree_world_center_x is not None
            )
            if not should_show:
                try:
                    self.plotter.remove_actor(actor_name)
                except Exception:
                    pass
                continue
            loaded = self._load_service_ring_arrays(key)
            if loaded is None or len(loaded[0]) == 0:
                try:
                    self.plotter.remove_actor(actor_name)
                except Exception:
                    pass
                continue
            pts_rel, rgb_u8 = loaded
            ring_mesh = pv.PolyData(pts_rel)
            ring_mesh["RGB"] = rgb_u8
            self.plotter.add_mesh(
                ring_mesh,
                scalars="RGB",
                rgb=True,
                opacity=0.95,
                point_size=max(4, self.point_size + 2),
                render_points_as_spheres=True,
                show_scalar_bar=False,
                name=actor_name,
                render=False,
            )

        if hasattr(self, "lbl_service_rings_info"):
            if not self._current_service_ring_paths:
                self.lbl_service_rings_info.setText(
                    "Нет окружностей для объекта" if self._project_has_service_rings else ""
                )
            else:
                parts: List[str] = []
                if self._best_ring_diam_cm is not None and self._best_ring_z_rel is not None:
                    parts.append(f"D≈{self._best_ring_diam_cm:.1f} см (Z={self._best_ring_z_rel:.2f} м)")
                cnt_parts = [self._format_service_ring_count(self._current_service_ring_counts.get(s["key"])) for s in SERVICE_RING_SPECS]
                if any(c is not None for c in cnt_parts):
                    parts.append("Точек: " + " / ".join(c if c is not None else "—" for c in cnt_parts))
                self.lbl_service_rings_info.setText(" | ".join(parts))

        self._update_service_rings_controls_visibility()
        if render:
            self.plotter.render()

    def _on_focus_service_ring_clicked(self):
        """Переключает горизонтальный срез на высоту лучшей окружности и ориентирует камеру сверху."""
        if self._best_ring_z_rel is None or self.raw_points is None:
            return
        idx_h = self.combo_slice_mode.findData("horizontal")
        if idx_h >= 0:
            self.combo_slice_mode.blockSignals(True)
            self.combo_slice_mode.setCurrentIndex(idx_h)
            self.combo_slice_mode.blockSignals(False)
        self.slice_mode = "horizontal"
        self.slider_slice_pos.setEnabled(True)
        self.spin_slice_pos.setEnabled(True)
        self.btn_slice_dbh.setEnabled(True)
        self.btn_slice_view.setEnabled(True)
        self._update_slice_ui_visibility()
        self._update_slice_controls_range()

        z_min = float(self.tree_bounds[4])
        z_max = float(self.tree_bounds[5])
        target_z = max(z_min, min(z_max, float(self._best_ring_z_rel)))
        self.slice_pos = target_z
        self.spin_slice_pos.blockSignals(True)
        self.slider_slice_pos.blockSignals(True)
        self.spin_slice_pos.setValue(target_z)
        self.slider_slice_pos.setValue(int(round(target_z * 100)))
        self.spin_slice_pos.blockSignals(False)
        self.slider_slice_pos.blockSignals(False)

        self._apply_slice_and_render(reset_camera=False, render=False)
        self.view_top()