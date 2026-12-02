"""
Опциональное окно мини-карты объектов проекта (точечные объекты из GeoPackage / таблицы)
с возможностью включения картографической подложки OpenStreetMap (OSM) или OpenTopoMap (OTM),
дисковым кэшированием фрагментов карты и двусторонней синхронизацией выбора с таблицей.
"""

from __future__ import annotations

import math
import os
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from PyQt6 import QtCore, QtGui, QtWidgets

from version import APP_VERSION, GITHUB_REPO_URL, get_user_data_dir

try:
    import geopandas as gpd
except ImportError:
    gpd = None

TILE_SIZE = 256
MIN_LAT = -85.05112878
MAX_LAT = 85.05112878
MIN_ZOOM = 2.0
MAX_ZOOM = 22.0
MAX_MEMORY_TILES = 256

BASEMAP_PROVIDERS: Dict[str, Dict[str, Any]] = {
    "none": {
        "title": "Без подложки",
        "urls": [],
        "max_native_zoom": 22,
        "attribution": "",
    },
    "osm": {
        "title": "OSM (OpenStreetMap)",
        "urls": [
            "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        ],
        "max_native_zoom": 19,
        "attribution": "© Участники OpenStreetMap",
    },
    "otm": {
        "title": "OTM (OpenTopoMap)",
        "urls": [
            "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
            "https://b.tile.opentopomap.org/{z}/{x}/{y}.png",
            "https://c.tile.opentopomap.org/{z}/{x}/{y}.png",
        ],
        "max_native_zoom": 17,
        "attribution": "© OpenTopoMap (CC-BY-SA) / OpenStreetMap",
    },
}

CLASS_MAP_COLORS: Dict[str, str] = {
    "t": "#52b788",  # Дерево
    "b": "#2ec4b6",  # Кустарник
    "a": "#f4a261",  # Антропоген
    "g": "#a7c957",  # Газон
    "f": "#e5989b",  # Цветник
    "m": "#4ea8de",  # Растительный массив
    "h": "#74c69d",  # Живая изгородь
    "v": "#b5838d",  # Верт. озеленение
}


def clamp_lat(lat: float) -> float:
    return max(MIN_LAT, min(MAX_LAT, float(lat)))


def normalize_lon(lon: float) -> float:
    return max(-180.0, min(180.0, float(lon)))


def latlon_to_world_px(lat: float, lon: float, zoom: float) -> Tuple[float, float]:
    """Преобразует WGS84 (широта, долгота) в мировые пиксели Web Mercator для масштаба zoom."""
    lat_c = clamp_lat(lat)
    lon_c = normalize_lon(lon)
    scale = TILE_SIZE * (2.0 ** float(zoom))
    x = (lon_c + 180.0) / 360.0 * scale
    sin_lat = math.sin(math.radians(lat_c))
    sin_lat = max(-0.999999, min(0.999999, sin_lat))
    y = (0.5 - math.log((1.0 + sin_lat) / (1.0 - sin_lat)) / (4.0 * math.pi)) * scale
    return x, y


def world_px_to_latlon(wx: float, wy: float, zoom: float) -> Tuple[float, float]:
    """Преобразует мировые пиксели Web Mercator обратно в (широта, долгота) WGS84."""
    scale = TILE_SIZE * (2.0 ** float(zoom))
    lon = (float(wx) / scale) * 360.0 - 180.0
    n = math.pi - 2.0 * math.pi * (float(wy) / scale)
    lat = math.degrees(math.atan(math.sinh(n)))
    return clamp_lat(lat), normalize_lon(lon)


def compute_tile_source(
    z_int: int,
    tx: int,
    ty: int,
    max_native_zoom: int,
) -> Tuple[int, int, int, QtCore.QRectF]:
    """
    Возвращает координаты загружаемого фрагмента карты и область вырезки внутри 256×256.
    При z_int > max_native_zoom выполняет перемасштабирование родительского фрагмента.
    """
    if z_int <= max_native_zoom:
        return z_int, tx, ty, QtCore.QRectF(0.0, 0.0, float(TILE_SIZE), float(TILE_SIZE))

    diff = z_int - max_native_zoom
    factor = 1 << diff
    px = tx >> diff
    py = ty >> diff
    sub_x = tx & (factor - 1)
    sub_y = ty & (factor - 1)
    sub_size = float(TILE_SIZE) / float(factor)
    return (
        max_native_zoom,
        px,
        py,
        QtCore.QRectF(sub_x * sub_size, sub_y * sub_size, sub_size, sub_size),
    )


class _TileSignalEmitter(QtCore.QObject):
    loaded = QtCore.pyqtSignal(str, int, int, int, str)
    failed = QtCore.pyqtSignal(str, int, int, int)


class _TileFetchRunnable(QtCore.QRunnable):
    def __init__(
        self,
        provider: str,
        z: int,
        x: int,
        y: int,
        url: str,
        cache_path: Path,
        emitter: _TileSignalEmitter,
    ):
        super().__init__()
        self.provider = provider
        self.z = z
        self.x = x
        self.y = y
        self.url = url
        self.cache_path = cache_path
        self.emitter = emitter

    def run(self):
        try:
            if self.cache_path.exists() and self.cache_path.stat().st_size > 0:
                self.emitter.loaded.emit(self.provider, self.z, self.x, self.y, str(self.cache_path))
                return

            headers = {
                "User-Agent": f"Vision-Desktop/{APP_VERSION} (+{GITHUB_REPO_URL})",
                "Accept": "image/png,image/webp,image/*,*/*;q=0.8",
            }
            resp = requests.get(self.url, headers=headers, timeout=8)
            if resp.status_code == 200 and resp.content:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.cache_path.with_suffix(".tmp")
                tmp_path.write_bytes(resp.content)
                os.replace(str(tmp_path), str(self.cache_path))
                self.emitter.loaded.emit(self.provider, self.z, self.x, self.y, str(self.cache_path))
                return
        except Exception:
            pass
        try:
            self.emitter.failed.emit(self.provider, self.z, self.x, self.y)
        except RuntimeError:
            pass


class TileManager(QtCore.QObject):
    """Кэш и фоновая загрузка картографических фрагментов (OSM / OTM)."""

    tile_ready = QtCore.pyqtSignal(str, int, int, int)

    def __init__(self, cache_root: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.cache_root = Path(cache_root) if cache_root else (get_user_data_dir() / "tile_cache")
        self._mem_cache: "OrderedDict[Tuple[str, int, int, int], QtGui.QPixmap]" = OrderedDict()
        self._inflight = set()
        self._failed_until: Dict[Tuple[str, int, int, int], float] = {}
        self._shutting_down = False

        self.thread_pool = QtCore.QThreadPool(self)
        self.thread_pool.setMaxThreadCount(3)

        self._emitter = _TileSignalEmitter(self)
        self._emitter.loaded.connect(self._on_worker_loaded)
        self._emitter.failed.connect(self._on_worker_failed)

    def _tile_file_path(self, provider: str, z: int, x: int, y: int) -> Path:
        return self.cache_root / provider / str(z) / str(x) / f"{y}.png"

    def get_tile(self, provider: str, z: int, x: int, y: int) -> Optional[QtGui.QPixmap]:
        if provider == "none" or provider not in BASEMAP_PROVIDERS:
            return None
        key = (provider, z, x, y)
        if key in self._mem_cache:
            self._mem_cache.move_to_end(key)
            return self._mem_cache[key]

        disk_path = self._tile_file_path(provider, z, x, y)
        if disk_path.exists() and disk_path.stat().st_size > 0:
            pm = QtGui.QPixmap(str(disk_path))
            if not pm.isNull():
                self._put_mem(key, pm)
                return pm

        if os.environ.get("VISION_DISABLE_NETWORK_TILES") == "1" or self._shutting_down:
            return None

        now = time.monotonic()
        if self._failed_until.get(key, 0.0) > now:
            return None
        if key in self._inflight:
            return None

        urls = BASEMAP_PROVIDERS[provider].get("urls") or []
        if not urls:
            return None
        url_tpl = urls[(x + y) % len(urls)]
        url = url_tpl.format(z=z, x=x, y=y)

        self._inflight.add(key)
        runnable = _TileFetchRunnable(provider, z, x, y, url, disk_path, self._emitter)
        self.thread_pool.start(runnable)
        return None

    def _put_mem(self, key: Tuple[str, int, int, int], pm: QtGui.QPixmap) -> None:
        self._mem_cache[key] = pm
        self._mem_cache.move_to_end(key)
        while len(self._mem_cache) > MAX_MEMORY_TILES:
            self._mem_cache.popitem(last=False)

    def _on_worker_loaded(self, provider: str, z: int, x: int, y: int, path_str: str):
        key = (provider, z, x, y)
        self._inflight.discard(key)
        self._failed_until.pop(key, None)
        if self._shutting_down:
            return
        pm = QtGui.QPixmap(path_str)
        if not pm.isNull():
            self._put_mem(key, pm)
            self.tile_ready.emit(provider, z, x, y)

    def _on_worker_failed(self, provider: str, z: int, x: int, y: int):
        key = (provider, z, x, y)
        self._inflight.discard(key)
        self._failed_until[key] = time.monotonic() + 60.0

    def shutdown(self):
        self._shutting_down = True
        self.thread_pool.clear()
        self.thread_pool.waitForDone(500)


class SlippyMapCanvas(QtWidgets.QWidget):
    """Интерактивный холст мини-карты с поддержкой подложек OSM/OTM и точек GeoPackage."""

    point_clicked = QtCore.pyqtSignal(int)
    cursor_latlon_changed = QtCore.pyqtSignal(float, float)
    zoom_changed = QtCore.pyqtSignal(float)

    def __init__(self, tile_manager: TileManager, parent=None):
        super().__init__(parent)
        self.tile_manager = tile_manager
        self.tile_manager.tile_ready.connect(self._on_tile_ready)

        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        self.points: List[Dict[str, Any]] = []
        self.selected_row: int = -1
        self.hovered_point_idx: Optional[int] = None

        self.center_lat: float = 55.751244
        self.center_lon: float = 37.618423
        self.zoom: float = 16.0

        self.basemap_id: str = "osm"
        self.basemap_opacity: float = 1.0
        self.color_by: str = "class"  # "class" | "status"
        self.show_labels: bool = False
        self.is_dark_theme: bool = True

        self._dragging = False
        self._drag_start_pos: Optional[QtCore.QPointF] = None
        self._last_drag_pos: Optional[QtCore.QPointF] = None
        self._drag_moved = False

    def set_dark_theme(self, is_dark: bool):
        self.is_dark_theme = bool(is_dark)
        self.update()

    def set_basemap(self, provider_id: str):
        if provider_id in BASEMAP_PROVIDERS:
            self.basemap_id = provider_id
            self.update()

    def set_basemap_opacity(self, opacity: float):
        self.basemap_opacity = max(0.2, min(1.0, float(opacity)))
        self.update()

    def set_color_by(self, mode: str):
        self.color_by = "status" if mode == "status" else "class"
        self.update()

    def set_show_labels(self, enabled: bool):
        self.show_labels = bool(enabled)
        self.update()

    def set_points(self, points: List[Dict[str, Any]], auto_fit: bool = False):
        self.points = list(points or [])
        self.hovered_point_idx = None
        if auto_fit and self.points:
            self.fit_all_points()
        else:
            self.update()

    def set_selected_row(self, row_idx: int, follow: bool = False):
        self.selected_row = int(row_idx)
        if follow:
            self.center_on_selected()
        else:
            self.update()

    def center_on_selected(self):
        for pt in self.points:
            if pt.get("row_idx") == self.selected_row:
                self.center_lat = clamp_lat(pt["lat"])
                self.center_lon = normalize_lon(pt["lon"])
                self.update()
                return

    def fit_all_points(self):
        if not self.points:
            self.update()
            return
        if len(self.points) == 1:
            self.center_lat = clamp_lat(self.points[0]["lat"])
            self.center_lon = normalize_lon(self.points[0]["lon"])
            self.zoom = 18.0
            self.zoom_changed.emit(self.zoom)
            self.update()
            return

        lats = [p["lat"] for p in self.points]
        lons = [p["lon"] for p in self.points]
        min_lat, max_lat = min(lats), max(lats)
        min_lon, max_lon = min(lons), max(lons)

        self.center_lat = clamp_lat((min_lat + max_lat) / 2.0)
        self.center_lon = normalize_lon((min_lon + max_lon) / 2.0)

        w = max(120, self.width() - 60)
        h = max(120, self.height() - 60)
        # Подбираем масштаб в диапазоне [MIN_ZOOM, 19.0]
        best_z = MIN_ZOOM
        z_test = 19.0
        while z_test >= MIN_ZOOM:
            x1, y1 = latlon_to_world_px(max_lat, min_lon, z_test)
            x2, y2 = latlon_to_world_px(min_lat, max_lon, z_test)
            if abs(x2 - x1) <= w and abs(y2 - y1) <= h:
                best_z = z_test
                break
            z_test -= 0.5
        self.zoom = best_z
        self.zoom_changed.emit(self.zoom)
        self.update()

    def adjust_zoom(self, delta: float, anchor: Optional[QtCore.QPointF] = None):
        old_z = self.zoom
        new_z = max(MIN_ZOOM, min(MAX_ZOOM, round((old_z + delta) * 2.0) / 2.0))
        if abs(new_z - old_z) < 1e-6:
            return

        if anchor is None:
            anchor = QtCore.QPointF(self.width() / 2.0, self.height() / 2.0)

        cx_old, cy_old = latlon_to_world_px(self.center_lat, self.center_lon, old_z)
        anchor_wx_old = cx_old + (anchor.x() - self.width() / 2.0)
        anchor_wy_old = cy_old + (anchor.y() - self.height() / 2.0)
        a_lat, a_lon = world_px_to_latlon(anchor_wx_old, anchor_wy_old, old_z)

        anchor_wx_new, anchor_wy_new = latlon_to_world_px(a_lat, a_lon, new_z)
        cx_new = anchor_wx_new - (anchor.x() - self.width() / 2.0)
        cy_new = anchor_wy_new - (anchor.y() - self.height() / 2.0)
        self.center_lat, self.center_lon = world_px_to_latlon(cx_new, cy_new, new_z)
        self.zoom = new_z
        self.zoom_changed.emit(self.zoom)
        self.update()

    def _point_screen_pos(self, pt: Dict[str, Any], cx: float, cy: float) -> Tuple[float, float]:
        wx, wy = latlon_to_world_px(pt["lat"], pt["lon"], self.zoom)
        sx = self.width() / 2.0 + (wx - cx)
        sy = self.height() / 2.0 + (wy - cy)
        return sx, sy

    def hit_test(self, pos: QtCore.QPointF, radius_px: float = 12.0) -> Optional[int]:
        """Возвращает индекс элемента self.points, ближайшего к точке экрана pos."""
        if not self.points:
            return None
        cx, cy = latlon_to_world_px(self.center_lat, self.center_lon, self.zoom)
        best_idx = None
        best_dist2 = radius_px * radius_px
        px = pos.x()
        py = pos.y()
        for idx, pt in enumerate(self.points):
            sx, sy = self._point_screen_pos(pt, cx, cy)
            d2 = (sx - px) ** 2 + (sy - py) ** 2
            if d2 <= best_dist2:
                best_dist2 = d2
                best_idx = idx
        return best_idx

    def _color_for_point(self, pt: Dict[str, Any]) -> QtGui.QColor:
        if self.color_by == "status":
            st = str(pt.get("status", "") or "").lower()
            if "аварий" in st or "сухост" in st or "опас" in st:
                return QtGui.QColor("#ef476f")
            if "неудовлетвор" in st or "плох" in st or "ослаб" in st:
                return QtGui.QColor("#f77f00")
            if "удовлетвор" in st:
                return QtGui.QColor("#ffd166")
            return QtGui.QColor("#06d6a0")
        cls_code = str(pt.get("class_code", "t") or "t").lower()
        return QtGui.QColor(CLASS_MAP_COLORS.get(cls_code, "#52b788"))

    def _on_tile_ready(self, provider: str, _z: int, _x: int, _y: int):
        if provider == self.basemap_id:
            self.update()

    def paintEvent(self, event: QtGui.QPaintEvent):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

        w = self.width()
        h = self.height()
        bg_col = QtGui.QColor("#14161f" if self.is_dark_theme else "#eef2f6")
        painter.fillRect(0, 0, w, h, bg_col)

        cx, cy = latlon_to_world_px(self.center_lat, self.center_lon, self.zoom)

        # 1. Сетка на режиме «Без подложки»
        if self.basemap_id == "none":
            grid_pen = QtGui.QPen(
                QtGui.QColor("#232736" if self.is_dark_theme else "#d5dce4"), 1.0
            )
            painter.setPen(grid_pen)
            step = 64
            for gx in range(0, w, step):
                painter.drawLine(gx, 0, gx, h)
            for gy in range(0, h, step):
                painter.drawLine(0, gy, w, gy)
        else:
            # 2. Фрагменты картографической подложки (с перемасштабированием на больших зумах)
            z_int = max(int(MIN_ZOOM), min(int(MAX_ZOOM), int(math.floor(self.zoom))))
            tile_scale = 2.0 ** (self.zoom - z_int)
            screen_tile_sz = TILE_SIZE * tile_scale

            cx_int, cy_int = latlon_to_world_px(self.center_lat, self.center_lon, z_int)
            top_left_wx = cx_int - (w / 2.0) / tile_scale
            top_left_wy = cy_int - (h / 2.0) / tile_scale
            bot_right_wx = cx_int + (w / 2.0) / tile_scale
            bot_right_wy = cy_int + (h / 2.0) / tile_scale

            n_tiles = 1 << z_int
            tx_min = int(math.floor(top_left_wx / TILE_SIZE))
            tx_max = int(math.floor(bot_right_wx / TILE_SIZE))
            ty_min = max(0, int(math.floor(top_left_wy / TILE_SIZE)))
            ty_max = min(n_tiles - 1, int(math.floor(bot_right_wy / TILE_SIZE)))

            prov_cfg = BASEMAP_PROVIDERS.get(self.basemap_id, {})
            max_native = int(prov_cfg.get("max_native_zoom", 19))

            painter.save()
            painter.setOpacity(self.basemap_opacity)
            for tx in range(tx_min, tx_max + 1):
                wrapped_tx = tx % n_tiles
                dst_x = (tx * TILE_SIZE - top_left_wx) * tile_scale
                for ty in range(ty_min, ty_max + 1):
                    dst_y = (ty * TILE_SIZE - top_left_wy) * tile_scale
                    dst_rect = QtCore.QRectF(dst_x, dst_y, screen_tile_sz + 0.5, screen_tile_sz + 0.5)
                    req_z, req_x, req_y, src_rect = compute_tile_source(z_int, wrapped_tx, ty, max_native)
                    pm = self.tile_manager.get_tile(self.basemap_id, req_z, req_x, req_y)
                    if pm is not None and not pm.isNull():
                        painter.drawPixmap(dst_rect, pm, src_rect)
                    else:
                        placeholder_col = QtGui.QColor("#1c1f2b" if self.is_dark_theme else "#dfe5ec")
                        painter.fillRect(dst_rect, placeholder_col)
            painter.restore()

        # 3. Точечные объекты из GeoPackage / таблицы
        selected_draw = None
        for idx, pt in enumerate(self.points):
            sx, sy = self._point_screen_pos(pt, cx, cy)
            if sx < -24 or sx > w + 24 or sy < -24 or sy > h + 24:
                continue
            if pt.get("row_idx") == self.selected_row and self.selected_row >= 0:
                selected_draw = (pt, sx, sy)
                continue

            col = self._color_for_point(pt)
            is_hov = (idx == self.hovered_point_idx)
            r = 7.0 if is_hov else 5.0
            painter.setPen(QtGui.QPen(QtGui.QColor("#0b0d12"), 1.4))
            painter.setBrush(QtGui.QBrush(col))
            painter.drawEllipse(QtCore.QPointF(sx, sy), r, r)

            if self.show_labels and self.zoom >= 15.0:
                label = Path(pt.get("filename", "")).stem
                if label:
                    self._draw_label_badge(painter, sx + 8, sy - 4, label)

        # Выбранный объект всегда поверх остальных
        if selected_draw is not None:
            pt, sx, sy = selected_draw
            col = self._color_for_point(pt)
            painter.setPen(QtGui.QPen(QtGui.QColor("#ffd166"), 2.6))
            painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 209, 102, 55)))
            painter.drawEllipse(QtCore.QPointF(sx, sy), 12.5, 12.5)

            painter.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 2.0))
            painter.setBrush(QtGui.QBrush(col))
            painter.drawEllipse(QtCore.QPointF(sx, sy), 7.5, 7.5)

            label = Path(pt.get("filename", "")).stem
            if label:
                self._draw_label_badge(painter, sx + 14, sy - 6, label, highlight=True)

        if not self.points:
            painter.setPen(QtGui.QColor("#adb5bd" if self.is_dark_theme else "#495057"))
            painter.drawText(
                self.rect(),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "Нет объектов с координатами для отображения на карте.\n"
                "Откройте проект с GeoPackage (.gpkg) или заполненными Широтой/Долготой.",
            )

        # 4. Масштабная линейка и подпись авторских прав подложки
        self._draw_scale_and_attribution(painter, w, h)

    def _draw_label_badge(
        self, painter: QtGui.QPainter, x: float, y: float, text: str, highlight: bool = False
    ):
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 8
        th = fm.height() + 2
        rect = QtCore.QRectF(x, y - th / 2.0, tw, th)
        bg = QtGui.QColor(20, 23, 32, 210) if not highlight else QtGui.QColor(27, 67, 50, 235)
        border = QtGui.QColor("#ffd166" if highlight else "#495057")
        painter.setPen(QtGui.QPen(border, 1.0))
        painter.setBrush(QtGui.QBrush(bg))
        painter.drawRoundedRect(rect, 3, 3)
        painter.setPen(QtGui.QColor("#ffffff"))
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)

    def _draw_scale_and_attribution(self, painter: QtGui.QPainter, w: int, h: int):
        # Масштаб в метрах на пиксель на текущей широте
        meters_per_px = (
            156543.03392 * math.cos(math.radians(clamp_lat(self.center_lat))) / (2.0 ** self.zoom)
        )
        target_m = max(0.5, meters_per_px * 100.0)
        nice_steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
        chosen_m = min(nice_steps, key=lambda v: abs(v - target_m))
        bar_px = max(24.0, min(160.0, chosen_m / max(1e-6, meters_per_px)))
        label = f"{chosen_m} м" if chosen_m < 1000 else f"{chosen_m // 1000} км"

        sx = 12
        sy = h - 14
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(15, 17, 24, 175))
        painter.drawRoundedRect(QtCore.QRectF(sx - 4, sy - 20, bar_px + 12, 24), 4, 4)

        painter.setPen(QtGui.QPen(QtGui.QColor("#edf2f4"), 2.0))
        painter.drawLine(int(sx), int(sy), int(sx + bar_px), int(sy))
        painter.drawLine(int(sx), int(sy - 5), int(sx), int(sy))
        painter.drawLine(int(sx + bar_px), int(sy - 5), int(sx + bar_px), int(sy))
        painter.drawText(QtCore.QRectF(sx, sy - 19, bar_px + 4, 16), QtCore.Qt.AlignmentFlag.AlignLeft, label)

        attr = BASEMAP_PROVIDERS.get(self.basemap_id, {}).get("attribution", "")
        if attr:
            fm = painter.fontMetrics()
            aw = fm.horizontalAdvance(attr) + 12
            rect = QtCore.QRectF(w - aw - 8, h - 22, aw, 18)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(15, 17, 24, 165))
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QtGui.QColor("#dee2e6"))
            painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, attr)

    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start_pos = event.position()
            self._last_drag_pos = event.position()
            self._drag_moved = False
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        pos = event.position()
        cx, cy = latlon_to_world_px(self.center_lat, self.center_lon, self.zoom)
        cur_wx = cx + (pos.x() - self.width() / 2.0)
        cur_wy = cy + (pos.y() - self.height() / 2.0)
        c_lat, c_lon = world_px_to_latlon(cur_wx, cur_wy, self.zoom)
        self.cursor_latlon_changed.emit(c_lat, c_lon)

        if self._dragging and self._last_drag_pos is not None:
            dx = pos.x() - self._last_drag_pos.x()
            dy = pos.y() - self._last_drag_pos.y()
            if self._drag_start_pos is not None:
                if math.hypot(pos.x() - self._drag_start_pos.x(), pos.y() - self._drag_start_pos.y()) >= 5.0:
                    self._drag_moved = True
            self._last_drag_pos = pos
            self.center_lat, self.center_lon = world_px_to_latlon(cx - dx, cy - dy, self.zoom)
            self.update()
            event.accept()
            return

        hit = self.hit_test(pos)
        if hit != self.hovered_point_idx:
            self.hovered_point_idx = hit
            if hit is not None:
                pt = self.points[hit]
                sp = pt.get("species") or "не указана"
                st = pt.get("status") or "не указано"
                tip = (
                    f"{pt.get('filename', '')}\n"
                    f"Порода: {sp}\n"
                    f"Диаметр: {pt.get('diam_cm', 0):.1f} см | Высота: {pt.get('height_m', 0):.1f} м\n"
                    f"Состояние: {st}"
                )
                self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                QtWidgets.QToolTip.showText(self.mapToGlobal(pos.toPoint()), tip, self)
            else:
                self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
                QtWidgets.QToolTip.hideText()
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self._dragging:
            was_click = not self._drag_moved
            self._dragging = False
            self._drag_start_pos = None
            self._last_drag_pos = None
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
            if was_click:
                hit = self.hit_test(event.position())
                if hit is not None:
                    row_idx = int(self.points[hit].get("row_idx", -1))
                    if row_idx >= 0:
                        self.point_clicked.emit(row_idx)
                    else:
                        # Внешний файл без привязки к таблице: подсвечиваем локально по индексу
                        self.hovered_point_idx = hit
                        self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self.hit_test(event.position()) is None:
                self.adjust_zoom(1.0, anchor=event.position())
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QtGui.QWheelEvent):
        delta_y = event.angleDelta().y()
        if delta_y != 0:
            step = 0.5 if delta_y > 0 else -0.5
            self.adjust_zoom(step, anchor=event.position())
            event.accept()
            return
        super().wheelEvent(event)


class MiniMapWindow(QtWidgets.QWidget):
    """Отдельное опциональное окно мини-карты объектов проекта с подложками OSM / OTM."""

    object_selected = QtCore.pyqtSignal(int)
    window_closed = QtCore.pyqtSignal()

    def __init__(self, parent=None, is_dark: bool = True):
        super().__init__(parent, QtCore.Qt.WindowType.Window)
        self.setObjectName("minimap_window")
        self.setWindowTitle("Мини-карта объектов (GeoPackage)")
        self.resize(740, 560)

        self.is_dark = bool(is_dark)
        self.follow_selected = True
        self.source_label = "Нет данных"
        self.tile_manager = TileManager(parent=self)
        self._init_ui()
        self.set_dark_theme(self.is_dark)

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)

        bar.addWidget(QtWidgets.QLabel("Подложка:"))
        self.combo_basemap = QtWidgets.QComboBox()
        for pid in ("osm", "otm", "none"):
            self.combo_basemap.addItem(BASEMAP_PROVIDERS[pid]["title"], pid)
        self.combo_basemap.currentIndexChanged.connect(self._on_basemap_changed)
        bar.addWidget(self.combo_basemap)

        bar.addWidget(QtWidgets.QLabel("Яркость:"))
        self.slider_opacity = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider_opacity.setRange(25, 100)
        self.slider_opacity.setValue(100)
        self.slider_opacity.setMaximumWidth(90)
        self.slider_opacity.valueChanged.connect(
            lambda v: self.canvas.set_basemap_opacity(v / 100.0)
        )
        bar.addWidget(self.slider_opacity)

        bar.addWidget(QtWidgets.QLabel("Цвет:"))
        self.combo_color_by = QtWidgets.QComboBox()
        self.combo_color_by.addItem("По классу", "class")
        self.combo_color_by.addItem("По состоянию", "status")
        self.combo_color_by.currentIndexChanged.connect(
            lambda _i: self.canvas.set_color_by(self.combo_color_by.currentData())
        )
        bar.addWidget(self.combo_color_by)

        self.chk_labels = QtWidgets.QCheckBox("Подписи")
        self.chk_labels.toggled.connect(lambda c: self.canvas.set_show_labels(c))
        bar.addWidget(self.chk_labels)

        self.chk_follow = QtWidgets.QCheckBox("Следить за выбором")
        self.chk_follow.setChecked(self.follow_selected)
        self.chk_follow.toggled.connect(self._on_follow_toggled)
        bar.addWidget(self.chk_follow)

        bar.addStretch()

        self.btn_zoom_in = QtWidgets.QPushButton("+")
        self.btn_zoom_in.setFixedWidth(28)
        self.btn_zoom_in.setToolTip("Приблизить карту")
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.adjust_zoom(1.0))
        bar.addWidget(self.btn_zoom_in)

        self.btn_zoom_out = QtWidgets.QPushButton("−")
        self.btn_zoom_out.setFixedWidth(28)
        self.btn_zoom_out.setToolTip("Отдалить карту")
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.adjust_zoom(-1.0))
        bar.addWidget(self.btn_zoom_out)

        self.btn_fit_all = QtWidgets.QPushButton("Показать все")
        self.btn_fit_all.clicked.connect(lambda: self.canvas.fit_all_points())
        bar.addWidget(self.btn_fit_all)

        self.btn_center_sel = QtWidgets.QPushButton("К выбранному")
        self.btn_center_sel.clicked.connect(lambda: self.canvas.center_on_selected())
        bar.addWidget(self.btn_center_sel)

        self.btn_open_gpkg = QtWidgets.QPushButton("Открыть GPKG...")
        self.btn_open_gpkg.setToolTip("Загрузить произвольный файл GeoPackage (.gpkg) на карту")
        self.btn_open_gpkg.clicked.connect(self._on_open_custom_gpkg)
        bar.addWidget(self.btn_open_gpkg)

        root.addLayout(bar)

        self.canvas = SlippyMapCanvas(self.tile_manager, parent=self)
        self.canvas.point_clicked.connect(self.object_selected.emit)
        self.canvas.cursor_latlon_changed.connect(self._on_cursor_latlon)
        self.canvas.zoom_changed.connect(lambda _z: self._update_status())
        root.addWidget(self.canvas, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.lbl_source = QtWidgets.QLabel("Источник: нет данных")
        self.lbl_coords = QtWidgets.QLabel("Широта: — | Долгота: — | Масштаб: 16.0")
        bottom.addWidget(self.lbl_source, 1)
        bottom.addWidget(self.lbl_coords)
        root.addLayout(bottom)

    def _on_basemap_changed(self, _idx: int):
        pid = self.combo_basemap.currentData() or "none"
        self.canvas.set_basemap(pid)

    def _on_follow_toggled(self, checked: bool):
        self.follow_selected = bool(checked)
        if self.follow_selected:
            self.canvas.center_on_selected()

    def _on_cursor_latlon(self, lat: float, lon: float):
        self.lbl_coords.setText(
            f"Широта: {lat:.6f} | Долгота: {lon:.6f} | Масштаб: {self.canvas.zoom:.1f}"
        )

    def _update_status(self):
        cnt = len(self.canvas.points)
        self.lbl_source.setText(f"Объектов на карте: {cnt} | Источник: {self.source_label}")
        self.lbl_coords.setText(
            f"Широта: {self.canvas.center_lat:.6f} | Долгота: {self.canvas.center_lon:.6f} | "
            f"Масштаб: {self.canvas.zoom:.1f}"
        )

    def _on_open_custom_gpkg(self):
        if gpd is None:
            QtWidgets.QMessageBox.warning(
                self, "Библиотека недоступна", "Модуль GeoPandas не установлен."
            )
            return
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Выберите файл GeoPackage для отображения",
            "",
            "Файлы GeoPackage (*.gpkg)",
        )
        if not file_path:
            return
        try:
            gdf = gpd.read_file(file_path)
            if gdf.empty or "geometry" not in gdf.columns:
                QtWidgets.QMessageBox.information(
                    self, "Пустой файл", "В выбранном файле GeoPackage отсутствуют геометрические объекты."
                )
                return
            if gdf.crs is not None and str(gdf.crs).upper() not in ("EPSG:4326", "WGS84", "OGC:CRS84"):
                gdf = gdf.to_crs("EPSG:4326")
            pts: List[Dict[str, Any]] = []
            for _idx, row in gdf.iterrows():
                geom = row.get("geometry")
                if geom is None or getattr(geom, "is_empty", True):
                    continue
                pt = geom if geom.geom_type == "Point" else geom.centroid
                lat, lon = float(pt.y), float(pt.x)
                if not (math.isfinite(lat) and math.isfinite(lon)):
                    continue
                if abs(lat) <= 90.0 and abs(lon) <= 180.0 and not (abs(lat) < 1e-9 and abs(lon) < 1e-9):
                    fn = str(row.get("FileName", "") or "").strip()
                    cls_c = fn.split("_", 1)[0].lower() if "_" in fn else "t"
                    pts.append({
                        "row_idx": -1,
                        "lat": lat,
                        "lon": lon,
                        "filename": fn or Path(file_path).stem,
                        "class_code": cls_c if cls_c in CLASS_MAP_COLORS else "t",
                        "life_form": str(row.get("LifeForm", "") or ""),
                        "species": str(row.get("Species", "") or ""),
                        "status": str(row.get("Status", "") or ""),
                        "diam_cm": 0.0,
                        "height_m": 0.0,
                    })
            self.set_points(pts, f"Внешний GeoPackage ({Path(file_path).name})", auto_fit=True)
        except Exception as e:
            QtWidgets.QMessageBox.critical(
                self, "Ошибка чтения GeoPackage", f"Не удалось загрузить файл:\n{e}"
            )

    def set_points(self, points: List[Dict[str, Any]], source_label: str, auto_fit: bool = False):
        self.source_label = source_label or "Нет данных"
        self.canvas.set_points(points, auto_fit=auto_fit)
        self._update_status()

    def set_selected_row(self, row_idx: int):
        self.canvas.set_selected_row(row_idx, follow=self.follow_selected)

    def set_dark_theme(self, is_dark: bool):
        self.is_dark = bool(is_dark)
        if self.is_dark:
            self.setStyleSheet(
                """
                QWidget { background-color: #16171d; color: #edf2f4; }
                QComboBox, QPushButton {
                    background-color: #262936; color: #edf2f4;
                    border: 1px solid #3a3f52; border-radius: 4px; padding: 4px 8px;
                }
                QPushButton:hover { background-color: #323646; }
                """
            )
        else:
            self.setStyleSheet(
                """
                QWidget { background-color: #f8f9fa; color: #212529; }
                QComboBox, QPushButton {
                    background-color: #ffffff; color: #212529;
                    border: 1px solid #ced4da; border-radius: 4px; padding: 4px 8px;
                }
                QPushButton:hover { background-color: #e9ecef; }
                """
            )
        self.canvas.set_dark_theme(self.is_dark)

    def save_settings(self, settings: QtCore.QSettings):
        settings.setValue("minimap_geometry", self.saveGeometry())
        settings.setValue("minimap_basemap", self.combo_basemap.currentData() or "osm")
        settings.setValue("minimap_opacity", int(self.slider_opacity.value()))
        settings.setValue("minimap_color_by", self.combo_color_by.currentData() or "class")
        settings.setValue("minimap_labels", bool(self.chk_labels.isChecked()))
        settings.setValue("minimap_follow", bool(self.chk_follow.isChecked()))
        settings.setValue("minimap_visible", bool(self.isVisible()))

    def restore_settings(self, settings: QtCore.QSettings):
        geom = settings.value("minimap_geometry")
        if isinstance(geom, QtCore.QByteArray) and not geom.isEmpty():
            self.restoreGeometry(geom)

        bm = str(settings.value("minimap_basemap", "osm") or "osm")
        idx_bm = self.combo_basemap.findData(bm)
        if idx_bm >= 0:
            self.combo_basemap.setCurrentIndex(idx_bm)

        try:
            op = int(settings.value("minimap_opacity", 100))
        except Exception:
            op = 100
        self.slider_opacity.setValue(max(25, min(100, op)))

        cb = str(settings.value("minimap_color_by", "class") or "class")
        idx_cb = self.combo_color_by.findData(cb)
        if idx_cb >= 0:
            self.combo_color_by.setCurrentIndex(idx_cb)

        lbl_val = str(settings.value("minimap_labels", "false")).lower() in ("true", "1", "yes")
        self.chk_labels.setChecked(lbl_val)

        fol_val = str(settings.value("minimap_follow", "true")).lower() in ("true", "1", "yes")
        self.chk_follow.setChecked(fol_val)

    def closeEvent(self, event: QtGui.QCloseEvent):
        self.window_closed.emit()
        event.accept()

    def shutdown(self):
        self.tile_manager.shutdown()
