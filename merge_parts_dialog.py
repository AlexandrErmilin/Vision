"""
Диалог визуального объединения частей деревьев из раздела «Часть (p/)» в один объект
с прореженным двухоконным предпросмотром (вид сверху XY и поворотный вид сбоку),
автоподбором ближайших фрагментов по расстоянию, выбором основной части,
целевого раздела и настройкой объединения фотографий.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import laspy
import numpy as np
from PyQt6 import QtCore, QtGui, QtWidgets

from attribute_model import CLASS_CONFIG, ProjectDataManager, _safe_float
from icons import get_icon
from ui_common import DARK_STYLESHEET, LIGHT_STYLESHEET

MERGE_PREVIEW_PALETTE: Tuple[str, ...] = (
    "#06d6a0",
    "#ffd166",
    "#3a86ff",
    "#ef476f",
    "#9b5de5",
    "#f77f00",
    "#4cc9f0",
    "#a7c957",
    "#f15bb5",
    "#00bbf9",
    "#ff9f1c",
    "#e9c46a",
)


@dataclass
class PartPreviewItem:
    """Сводные данные и прореженное облако точек одной части из папки p/."""

    row_idx: int
    filename: str
    las_path: Optional[Path]
    point_count: int
    species: str
    diam_cm: float
    photo_count: int
    centroid_xy: Optional[Tuple[float, float]] = None
    z_range: Optional[Tuple[float, float]] = None
    bbox_xy: Optional[Tuple[float, float, float, float]] = None  # min_x, max_x, min_y, max_y
    sample_xyz: Optional[np.ndarray] = None
    distance_m: Optional[float] = None
    color_hex: str = MERGE_PREVIEW_PALETTE[0]
    load_error: Optional[str] = None


def compute_xy_gap_m(a: PartPreviewItem, b: PartPreviewItem) -> Optional[float]:
    """
    Возвращает минимальное горизонтальное расстояние (в метрах) между габаритами XY
    двух частей (0.0 при пересечении прямоугольников), либо расстояние между центроидами.
    """
    if a.bbox_xy is not None and b.bbox_xy is not None:
        ax0, ax1, ay0, ay1 = a.bbox_xy
        bx0, bx1, by0, by1 = b.bbox_xy
        dx = max(0.0, ax0 - bx1, bx0 - ax1)
        dy = max(0.0, ay0 - by1, by0 - ay1)
        return float(math.hypot(dx, dy))
    if a.centroid_xy is not None and b.centroid_xy is not None:
        return float(math.hypot(a.centroid_xy[0] - b.centroid_xy[0], a.centroid_xy[1] - b.centroid_xy[1]))
    return None


def _load_part_preview(
    row_idx: int,
    row_dict: Dict[str, Any],
    pm: ProjectDataManager,
    max_sample_points: int = 4000,
) -> PartPreviewItem:
    fn = str(row_dict.get("FileName", "") or "").strip()
    sp = str(row_dict.get("Species", "") or "").strip()
    if sp.lower() in ("nan", "none"):
        sp = ""
    diam = max(0.0, _safe_float(row_dict.get("Diam_cm", 0.0), 0.0))
    photos = pm.get_photos_for_row(row_dict)
    las_p = pm.get_las_path_for_row(row_dict)

    item = PartPreviewItem(
        row_idx=int(row_idx),
        filename=fn or f"Строка {row_idx + 1}",
        las_path=las_p if (las_p is not None and las_p.is_file()) else None,
        point_count=0,
        species=sp,
        diam_cm=diam,
        photo_count=len(photos),
    )

    if item.las_path is None:
        item.load_error = "Файл .las/.laz не найден"
        return item

    try:
        with laspy.open(str(item.las_path)) as reader:
            total_n = int(reader.header.point_count)
            item.point_count = total_n
            if total_n <= 0:
                item.load_error = "Облако не содержит точек"
                return item

            stride = max(1, math.ceil(total_n / max(100, int(max_sample_points))))
            chunks: List[np.ndarray] = []
            for chunk in reader.chunk_iterator(250_000):
                if len(chunk) == 0:
                    continue
                xs = np.asarray(chunk.x[::stride], dtype=np.float64)
                ys = np.asarray(chunk.y[::stride], dtype=np.float64)
                zs = np.asarray(chunk.z[::stride], dtype=np.float64)
                finite_mask = np.isfinite(xs) & np.isfinite(ys) & np.isfinite(zs)
                if np.any(finite_mask):
                    chunks.append(np.column_stack((xs[finite_mask], ys[finite_mask], zs[finite_mask])))
            if not chunks:
                item.point_count = 0
                item.load_error = "Не удалось прочитать корректные точки (NaN/Inf)"
                return item
            pts = np.vstack(chunks) if len(chunks) > 1 else chunks[0]
            if len(pts) > max_sample_points:
                step = max(2, math.ceil(len(pts) / max_sample_points))
                pts = pts[::step]
            pts = np.ascontiguousarray(pts, dtype=np.float64)
            min_x, min_y, min_z = np.min(pts, axis=0)
            max_x, max_y, max_z = np.max(pts, axis=0)
            cx, cy = float(np.mean(pts[:, 0])), float(np.mean(pts[:, 1]))
            item.sample_xyz = pts
            item.bbox_xy = (float(min_x), float(max_x), float(min_y), float(max_y))
            item.centroid_xy = (cx, cy)
            item.z_range = (float(min_z), float(max_z))
    except Exception as ex:
        item.point_count = 0
        item.sample_xyz = None
        item.bbox_xy = None
        item.centroid_xy = None
        item.z_range = None
        item.load_error = f"Ошибка чтения: {ex}"

    return item


class PartsPreviewCanvas(QtWidgets.QWidget):
    """Двухоконный предпросмотр объединяемых частей: вид сверху (XY) и поворотный вид сбоку."""

    def __init__(self, parent=None, is_dark: bool = True):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self.is_dark = bool(is_dark)

        self._selected_items: List[PartPreviewItem] = []
        self._neighbor_items: List[PartPreviewItem] = []
        self._primary_row: int = -1
        self._show_neighbors: bool = True

        self._yaw_deg: float = 0.0
        self._pitch_deg: float = 12.0
        self._dragging: bool = False
        self._last_pos: Optional[QtCore.QPointF] = None

    def set_dark_theme(self, is_dark: bool):
        self.is_dark = bool(is_dark)
        self.update()

    def set_show_neighbors(self, enabled: bool):
        self._show_neighbors = bool(enabled)
        self.update()

    def reset_rotation(self):
        self._yaw_deg = 0.0
        self._pitch_deg = 12.0
        self.update()

    def set_items(
        self,
        selected_items: List[PartPreviewItem],
        neighbor_items: Optional[List[PartPreviewItem]] = None,
        primary_row: int = -1,
    ):
        self._selected_items = [it for it in (selected_items or []) if it.sample_xyz is not None and len(it.sample_xyz) > 0]
        self._neighbor_items = [it for it in (neighbor_items or []) if it.sample_xyz is not None and len(it.sample_xyz) > 0]
        self._primary_row = int(primary_row)
        self.update()

    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._dragging = True
            self._last_pos = event.position()
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        if self._dragging and self._last_pos is not None:
            pos = event.position()
            dx = pos.x() - self._last_pos.x()
            dy = pos.y() - self._last_pos.y()
            self._last_pos = pos
            self._yaw_deg = (self._yaw_deg + dx * 0.6) % 360.0
            self._pitch_deg = max(-45.0, min(45.0, self._pitch_deg + dy * 0.35))
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._last_pos = None
            self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor if self._selected_items else QtCore.Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.reset_rotation()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event: QtGui.QPaintEvent):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()
        gap = 8
        half_w = max(80, (w - gap) // 2)
        left_rect = QtCore.QRectF(0, 0, half_w, h)
        right_rect = QtCore.QRectF(half_w + gap, 0, w - half_w - gap, h)

        bg = QtGui.QColor("#14161f" if self.is_dark else "#f8f9fa")
        border = QtGui.QColor("#2b2d3c" if self.is_dark else "#ced4da")
        title_bg = QtGui.QColor(25, 28, 38, 210) if self.is_dark else QtGui.QColor(255, 255, 255, 225)
        txt_col = QtGui.QColor("#edf2f4" if self.is_dark else "#212529")
        muted_col = QtGui.QColor("#8d99ae" if self.is_dark else "#6c757d")
        neighbor_col = QtGui.QColor(150, 156, 170, 95) if self.is_dark else QtGui.QColor(110, 118, 130, 110)

        for r in (left_rect, right_rect):
            painter.setPen(QtGui.QPen(border, 1.0))
            painter.setBrush(QtGui.QBrush(bg))
            painter.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)

        if not self._selected_items:
            painter.setPen(muted_col)
            painter.drawText(
                self.rect(),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "Отметьте минимум две части в таблице выше для предварительного просмотра.",
            )
            return

        # Общий центр и габариты выбранных частей
        all_pts = np.vstack([it.sample_xyz for it in self._selected_items if it.sample_xyz is not None])
        center_xyz = np.mean(all_pts, axis=0)
        rel_all = all_pts - center_xyz

        # Левая панель: Сверху (XY)
        rx0, ry0 = float(np.min(rel_all[:, 0])), float(np.min(rel_all[:, 1]))
        rx1, ry1 = float(np.max(rel_all[:, 0])), float(np.max(rel_all[:, 1]))
        span_xy = max(0.5, float(max(rx1 - rx0, ry1 - ry0)))
        cx_xy = 0.5 * (rx0 + rx1)
        cy_xy = 0.5 * (ry0 + ry1)
        pad = 24.0
        scale_xy = min(max(10.0, (left_rect.width() - pad * 2) / span_xy), max(10.0, (left_rect.height() - pad * 2) / span_xy))
        lcx = left_rect.center().x()
        lcy = left_rect.center().y() + 6.0

        def _draw_points_in_rect(clip_r: QtCore.QRectF, pts_2d: np.ndarray, color: QtGui.QColor, pt_size: float):
            if len(pts_2d) == 0:
                return
            painter.save()
            painter.setClipRect(clip_r.adjusted(2, 2, -2, -2))
            painter.setPen(QtGui.QPen(color, pt_size))
            poly = QtGui.QPolygonF([QtCore.QPointF(float(x), float(y)) for x, y in pts_2d])
            painter.drawPoints(poly)
            painter.restore()

        if self._show_neighbors:
            for nb in self._neighbor_items:
                if nb.sample_xyz is None:
                    continue
                rel = nb.sample_xyz - center_xyz
                px = lcx + (rel[:, 0] - cx_xy) * scale_xy
                py = lcy - (rel[:, 1] - cy_xy) * scale_xy
                _draw_points_in_rect(left_rect, np.column_stack((px, py)), neighbor_col, 1.8)

        for it in self._selected_items:
            if it.sample_xyz is None:
                continue
            rel = it.sample_xyz - center_xyz
            px = lcx + (rel[:, 0] - cx_xy) * scale_xy
            py = lcy - (rel[:, 1] - cy_xy) * scale_xy
            _draw_points_in_rect(left_rect, np.column_stack((px, py)), QtGui.QColor(it.color_hex), 2.3)

        # Правая панель: Сбоку с вращением
        yaw = math.radians(self._yaw_deg)
        pitch = math.radians(self._pitch_deg)
        cy_a, sy_a = math.cos(yaw), math.sin(yaw)
        cp_a, sp_a = math.cos(pitch), math.sin(pitch)

        def _project_side(xyz: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
            rel = xyz - center_xyz
            u = rel[:, 0] * cy_a + rel[:, 1] * sy_a
            depth = -rel[:, 0] * sy_a + rel[:, 1] * cy_a
            v = rel[:, 2] * cp_a - depth * sp_a
            return u, v

        u_all, v_all = _project_side(all_pts)
        u0, u1 = float(np.min(u_all)), float(np.max(u_all))
        v0, v1 = float(np.min(v_all)), float(np.max(v_all))
        span_side = max(0.5, float(max(u1 - u0, v1 - v0)))
        cu = 0.5 * (u0 + u1)
        cv = 0.5 * (v0 + v1)
        scale_side = min(max(10.0, (right_rect.width() - pad * 2) / span_side), max(10.0, (right_rect.height() - pad * 2) / span_side))
        rcx = right_rect.center().x()
        rcy = right_rect.center().y() + 6.0

        if self._show_neighbors:
            for nb in self._neighbor_items:
                if nb.sample_xyz is None:
                    continue
                nu, nv = _project_side(nb.sample_xyz)
                px = rcx + (nu - cu) * scale_side
                py = rcy - (nv - cv) * scale_side
                _draw_points_in_rect(right_rect, np.column_stack((px, py)), neighbor_col, 1.8)

        for it in self._selected_items:
            if it.sample_xyz is None:
                continue
            su, sv = _project_side(it.sample_xyz)
            px = rcx + (su - cu) * scale_side
            py = rcy - (sv - cv) * scale_side
            _draw_points_in_rect(right_rect, np.column_stack((px, py)), QtGui.QColor(it.color_hex), 2.3)

        # Заголовки и метрики углов
        z_min = float(np.min(all_pts[:, 2]))
        z_max = float(np.max(all_pts[:, 2]))
        span_x_m = rx1 - rx0
        span_y_m = ry1 - ry0

        def _draw_corner_tag(rect: QtCore.QRectF, text: str, align_bottom: bool = False):
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(text) + 12
            th = fm.height() + 4
            tx = rect.left() + 8
            ty = (rect.bottom() - th - 6) if align_bottom else (rect.top() + 6)
            tag_r = QtCore.QRectF(tx, ty, min(tw, rect.width() - 16), th)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QBrush(title_bg))
            painter.drawRoundedRect(tag_r, 3, 3)
            painter.setPen(txt_col if not align_bottom else muted_col)
            painter.drawText(tag_r, QtCore.Qt.AlignmentFlag.AlignCenter, text)

        _draw_corner_tag(left_rect, "Сверху (XY)", align_bottom=False)
        _draw_corner_tag(left_rect, f"Размер: {span_x_m:.1f} × {span_y_m:.1f} м", align_bottom=True)
        _draw_corner_tag(right_rect, "Сбоку (поворот мышью)", align_bottom=False)
        _draw_corner_tag(right_rect, f"Высота: {z_max - z_min:.1f} м | Угол: {int(round(self._yaw_deg))}°", align_bottom=True)


class MergePartsDialog(QtWidgets.QDialog):
    """Окно выбора и объединения частей деревьев из раздела «Часть (p/)» в один объект."""

    def __init__(
        self,
        project_manager: ProjectDataManager,
        df,
        initial_primary_row: Optional[int] = None,
        is_dark: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Объединить части деревьев (раздел p/)")
        self.resize(1000, 700)
        self.setMinimumSize(760, 540)
        self.is_dark = bool(is_dark)
        self.project_manager = project_manager

        self._items: List[PartPreviewItem] = []
        self._checked_rows: set[int] = set()
        self._primary_row: int = -1
        self._rebuilding_table = False

        self._load_items(df, initial_primary_row)
        self._init_ui()
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark else LIGHT_STYLESHEET)
        self._recalculate_distances_and_sort()
        self._rebuild_table()
        self._sync_preview_and_summary()

    def _load_items(self, df, initial_primary_row: Optional[int]) -> None:
        if df is None or df.empty:
            return
        part_rows = []
        for r in range(len(df)):
            row_dict = df.iloc[r].to_dict()
            if self.project_manager.get_class_of_row(row_dict) == "p":
                part_rows.append((r, row_dict))

        p_items: List[PartPreviewItem] = []
        progress = None
        if len(part_rows) >= 8:
            progress = QtWidgets.QProgressDialog(
                "Загрузка предпросмотра частей...", "Отмена", 0, len(part_rows), self
            )
            progress.setWindowTitle("Объединение частей")
            progress.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(0)
            progress.setValue(0)

        try:
            for i, (r, row_dict) in enumerate(part_rows):
                if progress is not None:
                    progress.setValue(i)
                    QtWidgets.QApplication.processEvents()
                    if progress.wasCanceled():
                        break
                p_items.append(_load_part_preview(r, row_dict, self.project_manager))
            if progress is not None:
                progress.setValue(len(part_rows))
        finally:
            if progress is not None:
                progress.close()

        self._items = p_items
        for idx, it in enumerate(self._items):
            it.color_hex = MERGE_PREVIEW_PALETTE[idx % len(MERGE_PREVIEW_PALETTE)]

        p_row_ids = [it.row_idx for it in self._items]
        if initial_primary_row is not None and int(initial_primary_row) in p_row_ids:
            self._primary_row = int(initial_primary_row)
        elif p_row_ids:
            self._primary_row = p_row_ids[0]

        if self._primary_row >= 0:
            self._checked_rows.add(self._primary_row)

    def _recalculate_distances_and_sort(self) -> None:
        primary_item = next((it for it in self._items if it.row_idx == self._primary_row), None)
        for it in self._items:
            if it.row_idx == self._primary_row:
                it.distance_m = 0.0
            elif primary_item is not None:
                it.distance_m = compute_xy_gap_m(primary_item, it)
            else:
                it.distance_m = None

        self._items.sort(
            key=lambda it: (
                0 if it.row_idx == self._primary_row else 1,
                it.distance_m if it.distance_m is not None else 1e9,
                it.filename.lower(),
            )
        )

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        # Панель быстрого подбора ближайших частей
        top_bar = QtWidgets.QHBoxLayout()
        top_bar.addWidget(QtWidgets.QLabel("Радиус подбора:"))
        self.spin_near_radius = QtWidgets.QDoubleSpinBox()
        self.spin_near_radius.setRange(0.5, 50.0)
        self.spin_near_radius.setSingleStep(0.5)
        self.spin_near_radius.setDecimals(1)
        self.spin_near_radius.setSuffix(" м")
        self.spin_near_radius.setValue(5.0)
        top_bar.addWidget(self.spin_near_radius)

        self.btn_select_nearby = QtWidgets.QPushButton("Отметить рядом")
        self.btn_select_nearby.setToolTip("Отметить все части в заданном радиусе вокруг основной")
        self.btn_select_nearby.clicked.connect(self._on_select_nearby)
        top_bar.addWidget(self.btn_select_nearby)

        self.btn_clear_extra = QtWidgets.QPushButton("Снять лишние")
        self.btn_clear_extra.setToolTip("Оставить отмеченной только основную часть")
        self.btn_clear_extra.clicked.connect(self._on_clear_extra)
        top_bar.addWidget(self.btn_clear_extra)

        self.btn_make_primary = QtWidgets.QPushButton("Сделать основной")
        self.btn_make_primary.setToolTip("Назначить выделенную в таблице строку основной частью")
        self.btn_make_primary.clicked.connect(self._on_make_selected_primary)
        top_bar.addWidget(self.btn_make_primary)

        top_bar.addStretch()
        lbl_hint = QtWidgets.QLabel("Двойной клик по строке — назначить основной")
        lbl_hint.setStyleSheet("color: #8d99ae; font-size: 8.5pt;")
        top_bar.addWidget(lbl_hint)
        root.addLayout(top_bar)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        root.addWidget(splitter, 1)

        # Таблица частей
        self.table = QtWidgets.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "Вкл.", "Цвет", "Файл", "Точек", "Высота Z", "Расстояние", "Порода", "Фото",
        ])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(7, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(2, 160)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.cellDoubleClicked.connect(self._on_table_double_clicked)
        splitter.addWidget(self.table)

        # Блок предпросмотра
        preview_box = QtWidgets.QWidget()
        preview_lay = QtWidgets.QVBoxLayout(preview_box)
        preview_lay.setContentsMargins(0, 4, 0, 0)
        preview_lay.setSpacing(4)

        p_ctrl = QtWidgets.QHBoxLayout()
        self.chk_show_neighbors = QtWidgets.QCheckBox("Показать соседние части рядом (до 15 м)")
        self.chk_show_neighbors.setChecked(True)
        self.chk_show_neighbors.toggled.connect(self._on_neighbors_toggled)
        p_ctrl.addWidget(self.chk_show_neighbors)
        p_ctrl.addStretch()

        self.btn_reset_view = QtWidgets.QPushButton("Сбросить поворот")
        self.btn_reset_view.clicked.connect(lambda: self.preview_canvas.reset_rotation())
        p_ctrl.addWidget(self.btn_reset_view)
        preview_lay.addLayout(p_ctrl)

        self.preview_canvas = PartsPreviewCanvas(self, is_dark=self.is_dark)
        preview_lay.addWidget(self.preview_canvas, 1)
        splitter.addWidget(preview_box)
        splitter.setSizes([250, 270])

        # Параметры итогового объекта
        opt_row = QtWidgets.QHBoxLayout()
        opt_row.setSpacing(10)

        opt_row.addWidget(QtWidgets.QLabel("Итоговый раздел:"))
        self.combo_target_class = QtWidgets.QComboBox()
        for c_code, c_info in CLASS_CONFIG.items():
            self.combo_target_class.addItem(c_info["label"], c_code)
        idx_t = self.combo_target_class.findData("t")
        if idx_t >= 0:
            self.combo_target_class.setCurrentIndex(idx_t)
        self.combo_target_class.currentIndexChanged.connect(lambda _i: self._sync_preview_and_summary())
        opt_row.addWidget(self.combo_target_class)

        opt_row.addWidget(QtWidgets.QLabel("Основная часть (атрибуты):"))
        self.combo_primary = QtWidgets.QComboBox()
        self.combo_primary.setToolTip(
            "Атрибуты берутся из основной части; пустые поля и нулевой диаметр дополняются из остальных"
        )
        self.combo_primary.currentIndexChanged.connect(self._on_primary_combo_changed)
        opt_row.addWidget(self.combo_primary)

        self.chk_keep_photos = QtWidgets.QCheckBox("Сохранить фото всех частей")
        self.chk_keep_photos.setToolTip("При отключении на диске останутся только фотографии основной части (остальные уйдут в резервную папку)")
        self.chk_keep_photos.setChecked(True)
        self.chk_keep_photos.toggled.connect(lambda _c: self._sync_preview_and_summary())
        opt_row.addWidget(self.chk_keep_photos)
        opt_row.addStretch()
        root.addLayout(opt_row)

        # Строка предупреждения и итог
        self.lbl_warning = QtWidgets.QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setStyleSheet("color: #ffb703; font-weight: bold;")
        self.lbl_warning.hide()
        root.addWidget(self.lbl_warning)

        bottom = QtWidgets.QHBoxLayout()
        self.lbl_summary = QtWidgets.QLabel("")
        bottom.addWidget(self.lbl_summary, 1)

        self.btn_merge = QtWidgets.QPushButton("Объединить")
        self.btn_merge.setIcon(get_icon("merge", is_dark=self.is_dark, size=16))
        self.btn_merge.clicked.connect(self.accept)
        bottom.addWidget(self.btn_merge)

        self.btn_cancel = QtWidgets.QPushButton("Отмена")
        self.btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(self.btn_cancel)
        root.addLayout(bottom)

    @staticmethod
    def _make_color_icon(hex_color: str, is_primary: bool) -> QtGui.QIcon:
        pm = QtGui.QPixmap(18, 18)
        pm.fill(QtCore.Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        p.setPen(QtGui.QPen(QtGui.QColor("#ffd166" if is_primary else "#1b1d24"), 2.0 if is_primary else 1.0))
        p.setBrush(QtGui.QBrush(QtGui.QColor(hex_color)))
        p.drawEllipse(QtCore.QRectF(2, 2, 14, 14))
        p.end()
        return QtGui.QIcon(pm)

    def _rebuild_table(self):
        self._rebuilding_table = True
        try:
            self.table.setRowCount(len(self._items))
            for r, it in enumerate(self._items):
                is_prim = it.row_idx == self._primary_row
                is_chk = it.row_idx in self._checked_rows

                chk_item = QtWidgets.QTableWidgetItem("")
                chk_item.setFlags(
                    QtCore.Qt.ItemFlag.ItemIsEnabled
                    | QtCore.Qt.ItemFlag.ItemIsSelectable
                    | QtCore.Qt.ItemFlag.ItemIsUserCheckable
                )
                chk_item.setCheckState(
                    QtCore.Qt.CheckState.Checked if is_chk else QtCore.Qt.CheckState.Unchecked
                )
                self.table.setItem(r, 0, chk_item)

                col_item = QtWidgets.QTableWidgetItem("★" if is_prim else "")
                col_item.setIcon(self._make_color_icon(it.color_hex, is_prim))
                col_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, 1, col_item)

                fn_text = f"{it.filename} [основная]" if is_prim else it.filename
                fn_item = QtWidgets.QTableWidgetItem(fn_text)
                fn_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                if it.load_error:
                    fn_item.setToolTip(it.load_error)
                    fn_item.setForeground(QtGui.QColor("#ef476f"))
                self.table.setItem(r, 2, fn_item)

                pts_txt = f"{it.point_count:,}".replace(",", " ") if it.point_count > 0 else "0"
                pts_item = QtWidgets.QTableWidgetItem(pts_txt)
                pts_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                pts_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, 3, pts_item)

                z_txt = f"{it.z_range[1] - it.z_range[0]:.1f} м" if it.z_range is not None else "—"
                z_item = QtWidgets.QTableWidgetItem(z_txt)
                z_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, 4, z_item)

                if is_prim:
                    dist_txt = "основная"
                elif it.distance_m is not None:
                    dist_txt = f"{it.distance_m:.1f} м"
                else:
                    dist_txt = "—"
                dist_item = QtWidgets.QTableWidgetItem(dist_txt)
                dist_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, 5, dist_item)

                sp_item = QtWidgets.QTableWidgetItem(it.species or "—")
                sp_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, 6, sp_item)

                ph_item = QtWidgets.QTableWidgetItem(str(it.photo_count))
                ph_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                ph_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, 7, ph_item)

            # Синхронизируем выпадающий список основной части среди отмеченных строк
            self.combo_primary.blockSignals(True)
            self.combo_primary.clear()
            for it in self._items:
                if it.row_idx in self._checked_rows:
                    self.combo_primary.addItem(it.filename, it.row_idx)
            idx_p = self.combo_primary.findData(self._primary_row)
            if idx_p >= 0:
                self.combo_primary.setCurrentIndex(idx_p)
            self.combo_primary.blockSignals(False)
        finally:
            self._rebuilding_table = False

    def _sync_preview_and_summary(self):
        selected_items = [it for it in self._items if it.row_idx in self._checked_rows]
        neighbor_items = [
            it for it in self._items
            if it.row_idx not in self._checked_rows
            and it.distance_m is not None
            and it.distance_m <= 15.0
        ]
        self.preview_canvas.set_items(selected_items, neighbor_items, primary_row=self._primary_row)

        total_pts = sum(it.point_count for it in selected_items)
        if self.chk_keep_photos.isChecked():
            total_photos = sum(it.photo_count for it in selected_items)
        else:
            prim_it = next((it for it in selected_items if it.row_idx == self._primary_row), None)
            total_photos = prim_it.photo_count if prim_it is not None else 0

        t_code = self.combo_target_class.currentData() or "t"
        t_info = CLASS_CONFIG.get(t_code, CLASS_CONFIG["t"])
        self.lbl_summary.setText(
            f"Выбрано частей: {len(selected_items)} | Точек: {total_pts:,} | "
            f"Фото: {total_photos} | Итог: {t_info['name']} ({t_info['folder']}/)".replace(",", " ")
        )

        # Проверка ошибок файлов и большого разброса расстояний
        missing_files = [
            it.filename for it in selected_items
            if it.las_path is None or it.point_count <= 0 or bool(it.load_error)
        ]
        max_gap = 0.0
        if len(selected_items) >= 2:
            for i in range(len(selected_items)):
                for j in range(i + 1, len(selected_items)):
                    g = compute_xy_gap_m(selected_items[i], selected_items[j])
                    if g is not None and g > max_gap:
                        max_gap = g

        warnings: List[str] = []
        if missing_files:
            warnings.append(f"Отсутствует или пусто облако точек: {', '.join(missing_files)}.")
        if max_gap > 15.0:
            warnings.append(
                f"Внимание: между отмеченными частями до {max_gap:.1f} м — убедитесь, что они относятся к одному объекту."
            )

        if warnings:
            self.lbl_warning.setText(" ".join(warnings))
            self.lbl_warning.show()
        else:
            self.lbl_warning.hide()

        self.btn_merge.setEnabled(len(selected_items) >= 2 and not missing_files)

    def _set_primary_row(self, new_primary: int):
        if new_primary < 0:
            return
        self._primary_row = int(new_primary)
        self._checked_rows.add(self._primary_row)
        self._recalculate_distances_and_sort()
        self._rebuild_table()
        self._sync_preview_and_summary()

    def _on_table_item_changed(self, item: QtWidgets.QTableWidgetItem):
        if self._rebuilding_table or item.column() != 0:
            return
        r = item.row()
        if not (0 <= r < len(self._items)):
            return
        target = self._items[r]
        checked = item.checkState() == QtCore.Qt.CheckState.Checked
        if checked:
            self._checked_rows.add(target.row_idx)
        else:
            if target.row_idx == self._primary_row:
                # Основную часть нельзя выключить без смены основной — если есть другая отмеченная, переключим
                others = [it.row_idx for it in self._items if it.row_idx in self._checked_rows and it.row_idx != target.row_idx]
                if not others:
                    self._rebuild_table()
                    return
                self._checked_rows.discard(target.row_idx)
                self._set_primary_row(others[0])
                return
            self._checked_rows.discard(target.row_idx)
        self._rebuild_table()
        self._sync_preview_and_summary()

    def _on_table_double_clicked(self, row: int, _col: int):
        if 0 <= row < len(self._items):
            self._set_primary_row(self._items[row].row_idx)

    def _on_make_selected_primary(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._items):
            self._set_primary_row(self._items[row].row_idx)

    def _on_primary_combo_changed(self, _idx: int):
        val = self.combo_primary.currentData()
        if val is not None and int(val) != self._primary_row:
            self._set_primary_row(int(val))

    def _on_select_nearby(self):
        rad = float(self.spin_near_radius.value())
        for it in self._items:
            if it.row_idx == self._primary_row:
                self._checked_rows.add(it.row_idx)
            elif it.distance_m is not None and it.distance_m <= rad:
                self._checked_rows.add(it.row_idx)
        self._rebuild_table()
        self._sync_preview_and_summary()

    def _on_clear_extra(self):
        self._checked_rows = {self._primary_row} if self._primary_row >= 0 else set()
        self._rebuild_table()
        self._sync_preview_and_summary()

    def _on_neighbors_toggled(self, checked: bool):
        self.preview_canvas.set_show_neighbors(checked)

    def get_merge_params(self) -> Dict[str, Any]:
        """Возвращает параметры для вызова ProjectDataManager.merge_parts()."""
        row_indices = [it.row_idx for it in self._items if it.row_idx in self._checked_rows]
        return {
            "row_indices": row_indices,
            "primary_row": self._primary_row,
            "target_class": str(self.combo_target_class.currentData() or "t"),
            "keep_all_photos": bool(self.chk_keep_photos.isChecked()),
        }
