"""
Окно карты объектов проекта (точечные объекты из GeoPackage / таблицы)
с поддержкой стандартных картографических подложек (OSM, OTM, Спутник Esri),
пользовательских слоёв (GeoTIFF, растры с world-файлом, MBTiles, XYZ/TMS),
гибкой настройки цветов и подписей по породам и диаметрам, легенды
и двусторонней синхронизации выбора с таблицей.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from PyQt6 import QtCore, QtGui, QtWidgets

from icons import get_icon
from map_basemaps import (
    CustomBasemapEntry,
    MbtilesReader,
    MissingCrsError,
    build_entry_from_mbtiles,
    build_entry_from_raster,
    discover_project_basemaps,
    format_xyz_url,
    load_external_gpkg_points,
    load_raster_pixmap,
    sanitize_provider_id,
    validate_xyz_url_template,
)
from map_styles import (
    DEFAULT_DIAMETER_BINS,
    LABEL_MODES,
    MapStyleConfig,
    normalize_diameter_bins,
    normalize_species_key,
)
from species_data import COMMON_SPECIES
from ui_common import DARK_STYLESHEET, LIGHT_STYLESHEET, HorizontalScrollArea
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
    "esri": {
        "title": "Спутник (Esri)",
        "urls": [
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        ],
        "max_native_zoom": 19,
        "attribution": "© Esri, Maxar, Earthstar Geographics",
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
    "p": "#e9c46a",  # Часть
}

CLASS_MAP_NAMES: Dict[str, str] = {
    "t": "Деревья",
    "b": "Кустарники",
    "a": "Антропогенные",
    "g": "Газоны",
    "f": "Цветники",
    "m": "Массивы",
    "h": "Живые изгороди",
    "v": "Верт. озеленение",
    "p": "Части деревьев",
}

_COMMON_EPSG_SUGGESTIONS: Tuple[str, ...] = (
    "EPSG:3857",
    "EPSG:4326",
    "EPSG:32635",
    "EPSG:32636",
    "EPSG:32637",
    "EPSG:32638",
    "EPSG:32639",
    "EPSG:32640",
)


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
        stop_event: Optional[threading.Event] = None,
    ):
        super().__init__()
        self.provider = provider
        self.z = z
        self.x = x
        self.y = y
        self.url = url
        self.cache_path = cache_path
        self.emitter = emitter
        self.stop_event = stop_event

    def run(self):
        tmp_path: Optional[Path] = None
        try:
            if self.stop_event is not None and self.stop_event.is_set():
                return
            if self.cache_path.exists() and self.cache_path.stat().st_size > 0:
                self.emitter.loaded.emit(self.provider, self.z, self.x, self.y, str(self.cache_path))
                return

            headers = {
                "User-Agent": f"Vision-Desktop/{APP_VERSION} (+{GITHUB_REPO_URL})",
                "Accept": "image/png,image/webp,image/*,*/*;q=0.8",
            }
            resp = requests.get(self.url, headers=headers, timeout=(3, 6))
            if self.stop_event is not None and self.stop_event.is_set():
                return
            if resp.status_code == 200 and resp.content:
                # Проверяем в рабочем потоке, что с сервера пришло изображение, а не HTML-заглушка
                probe = QtGui.QImage()
                if probe.loadFromData(resp.content) and not probe.isNull():
                    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp_path = self.cache_path.with_name(
                        f"{self.cache_path.name}.tmp_{threading.get_ident()}"
                    )
                    tmp_path.write_bytes(resp.content)
                    os.replace(str(tmp_path), str(self.cache_path))
                    tmp_path = None
                    self.emitter.loaded.emit(self.provider, self.z, self.x, self.y, str(self.cache_path))
                    return
        except Exception:
            pass
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        try:
            self.emitter.failed.emit(self.provider, self.z, self.x, self.y)
        except RuntimeError:
            pass


class TileManager(QtCore.QObject):
    """Кэш и фоновая загрузка картографических фрагментов (встроенных и пользовательских XYZ/TMS)."""

    tile_ready = QtCore.pyqtSignal(str, int, int, int)

    def __init__(self, cache_root: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.cache_root = Path(cache_root) if cache_root else (get_user_data_dir() / "tile_cache")
        self._mem_cache: "OrderedDict[Tuple[str, int, int, int], QtGui.QPixmap]" = OrderedDict()
        self._inflight = set()
        self._failed_until: Dict[Tuple[str, int, int, int], float] = {}
        self._custom_providers: Dict[str, Dict[str, Any]] = {}
        self._shutting_down = False
        self._stop_event = threading.Event()

        self.thread_pool = QtCore.QThreadPool(self)
        self.thread_pool.setMaxThreadCount(4)

        self._emitter = _TileSignalEmitter(self)
        self._emitter.loaded.connect(self._on_worker_loaded)
        self._emitter.failed.connect(self._on_worker_failed)

    def register_provider(
        self,
        provider_id: str,
        urls: List[str],
        max_native_zoom: int = 19,
        tms_y: bool = False,
    ) -> None:
        self._custom_providers[str(provider_id)] = {
            "urls": list(urls),
            "max_native_zoom": int(max_native_zoom),
            "tms_y": bool(tms_y),
        }

    def unregister_provider(self, provider_id: str) -> None:
        self._custom_providers.pop(str(provider_id), None)

    def get_provider_config(self, provider: str) -> Optional[Dict[str, Any]]:
        if provider in BASEMAP_PROVIDERS:
            return BASEMAP_PROVIDERS[provider]
        return self._custom_providers.get(provider)

    def _tile_file_path(self, provider: str, z: int, x: int, y: int) -> Path:
        safe_pid = sanitize_provider_id(provider)
        return self.cache_root / safe_pid / str(z) / str(x) / f"{y}.png"

    def get_tile(self, provider: str, z: int, x: int, y: int) -> Optional[QtGui.QPixmap]:
        cfg = self.get_provider_config(provider)
        if provider == "none" or cfg is None:
            return None
        key = (provider, z, x, y)
        if key in self._mem_cache:
            self._mem_cache.move_to_end(key)
            return self._mem_cache[key]

        disk_path = self._tile_file_path(provider, z, x, y)
        if disk_path.exists():
            if disk_path.stat().st_size > 0:
                pm = QtGui.QPixmap(str(disk_path))
                if not pm.isNull():
                    self._put_mem(key, pm)
                    return pm
            try:
                disk_path.unlink(missing_ok=True)
            except OSError:
                pass

        if os.environ.get("VISION_DISABLE_NETWORK_TILES") == "1" or self._shutting_down:
            return None

        now = time.monotonic()
        if self._failed_until.get(key, 0.0) > now:
            return None
        if key in self._inflight:
            return None

        urls = cfg.get("urls") or []
        if not urls:
            return None
        url_tpl = urls[(x + y) % len(urls)]
        url = format_xyz_url(url_tpl, z=z, x=x, y=y, tms_y=bool(cfg.get("tms_y", False)))

        self._inflight.add(key)
        runnable = _TileFetchRunnable(
            provider, z, x, y, url, disk_path, self._emitter, stop_event=self._stop_event
        )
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
        else:
            try:
                Path(path_str).unlink(missing_ok=True)
            except OSError:
                pass
            self._failed_until[key] = time.monotonic() + 60.0

    def _on_worker_failed(self, provider: str, z: int, x: int, y: int):
        key = (provider, z, x, y)
        self._inflight.discard(key)
        self._failed_until[key] = time.monotonic() + 60.0

    def shutdown(self):
        self._shutting_down = True
        self._stop_event.set()
        self.thread_pool.clear()
        self.thread_pool.waitForDone(500)


class SlippyMapCanvas(QtWidgets.QWidget):
    """Интерактивный холст карты с поддержкой подложек (OSM/OTM/Esri/свои), раскраски и подписей."""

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
        self.color_by: str = "class"  # "class" | "status" | "species" | "diameter"
        self.show_labels: bool = False
        self.label_mode: str = "filename"
        self.show_legend: bool = True
        self.style_config: MapStyleConfig = MapStyleConfig()
        self.is_dark_theme: bool = True

        self.custom_basemaps: List[CustomBasemapEntry] = []
        self._raster_cache: Dict[str, QtGui.QPixmap] = {}
        self._raster_errors: Dict[str, str] = {}
        self._mbtiles_readers: Dict[str, MbtilesReader] = {}
        self.last_drawn_labels: List[Tuple[str, QtCore.QRectF]] = []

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
        m = str(mode or "class").lower()
        self.color_by = m if m in ("class", "status", "species", "diameter") else "class"
        self.update()

    def set_show_labels(self, enabled: bool):
        self.show_labels = bool(enabled)
        self.update()

    def set_label_mode(self, mode: str):
        valid = {k for k, _lbl in LABEL_MODES}
        self.label_mode = mode if mode in valid else "filename"
        self.update()

    def set_show_legend(self, enabled: bool):
        self.show_legend = bool(enabled)
        self.update()

    def set_style_config(self, cfg: MapStyleConfig):
        self.style_config = cfg.clone()
        self.update()

    def set_custom_basemaps(self, entries: List[CustomBasemapEntry]):
        """Применяет список пользовательских подложек, лениво загружая включённые и освобождая неиспользуемые."""
        self.custom_basemaps = list(entries or [])
        active_ids = {e.id for e in self.custom_basemaps if e.enabled}
        active_sources = {e.id: e.source for e in self.custom_basemaps if e.enabled}

        # Закрываем более не используемые MBTiles и растровый кэш
        for eid in list(self._mbtiles_readers.keys()):
            reader = self._mbtiles_readers[eid]
            if eid not in active_ids or str(reader.path) != active_sources.get(eid):
                reader.close()
                self._mbtiles_readers.pop(eid, None)

        for eid in list(self._raster_cache.keys()):
            if eid not in active_ids:
                self._raster_cache.pop(eid, None)
        for eid in list(self._raster_errors.keys()):
            if eid not in active_ids:
                self._raster_errors.pop(eid, None)

        # Регистрируем/удаляем XYZ-провайдеры в TileManager
        for eid in list(self.tile_manager._custom_providers.keys()):
            if eid not in active_ids:
                self.tile_manager.unregister_provider(eid)

        for entry in self.custom_basemaps:
            if not entry.enabled:
                continue
            if entry.kind == "xyz":
                self.tile_manager.register_provider(
                    entry.id,
                    [entry.source],
                    max_native_zoom=entry.max_zoom,
                    tms_y=entry.tms_y,
                )
            elif entry.kind == "mbtiles":
                if entry.id not in self._mbtiles_readers:
                    try:
                        self._mbtiles_readers[entry.id] = MbtilesReader(Path(entry.source))
                        self._raster_errors.pop(entry.id, None)
                    except Exception as ex:
                        self._raster_errors[entry.id] = str(ex)
            elif entry.kind == "raster":
                if entry.id not in self._raster_cache and entry.id not in self._raster_errors:
                    try:
                        self._raster_cache[entry.id] = load_raster_pixmap(Path(entry.source), max_dim=3072)
                    except Exception as ex:
                        self._raster_errors[entry.id] = str(ex)

        self.update()

    def close_resources(self):
        for reader in self._mbtiles_readers.values():
            reader.close()
        self._mbtiles_readers.clear()
        self._raster_cache.clear()
        self._raster_errors.clear()

    def update_point_attributes(self, row_idx: int, **fields: Any):
        """Точечно обновляет атрибуты объекта на карте без сброса масштаба и положения."""
        changed = False
        for pt in self.points:
            if pt.get("row_idx") == row_idx:
                for k in ("species", "status", "life_form", "filename", "class_code"):
                    if k in fields and fields[k] is not None:
                        pt[k] = str(fields[k]).strip()
                for k in ("diam_cm", "height_m"):
                    if k in fields and fields[k] is not None:
                        try:
                            v = float(fields[k])
                            pt[k] = v if math.isfinite(v) else 0.0
                        except (ValueError, TypeError):
                            pass
                changed = True
                break
        if changed:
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

    def fit_bounds_wgs84(self, min_lat: float, max_lat: float, min_lon: float, max_lon: float):
        """Выравнивает камеру карты по заданной прямоугольной области в WGS84."""
        min_la = clamp_lat(min(min_lat, max_lat))
        max_la = clamp_lat(max(min_lat, max_lat))
        min_lo = normalize_lon(min(min_lon, max_lon))
        max_lo = normalize_lon(max(min_lon, max_lon))
        self.center_lat = clamp_lat((min_la + max_la) / 2.0)
        self.center_lon = normalize_lon((min_lo + max_lo) / 2.0)

        if abs(max_la - min_la) < 1e-7 and abs(max_lo - min_lo) < 1e-7:
            self.zoom = 18.0
            self.zoom_changed.emit(self.zoom)
            self.update()
            return

        w = max(120, self.width() - 60)
        h = max(120, self.height() - 60)
        best_z = MIN_ZOOM
        z_test = 19.0
        while z_test >= MIN_ZOOM:
            x1, y1 = latlon_to_world_px(max_la, min_lo, z_test)
            x2, y2 = latlon_to_world_px(min_la, max_lo, z_test)
            if abs(x2 - x1) <= w and abs(y2 - y1) <= h:
                best_z = z_test
                break
            z_test -= 0.5
        self.zoom = best_z
        self.zoom_changed.emit(self.zoom)
        self.update()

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
        self.fit_bounds_wgs84(min(lats), max(lats), min(lons), max(lons))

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
        best_dist2 = float("inf")
        px = pos.x()
        py = pos.y()
        for idx, pt in enumerate(self.points):
            sx, sy = self._point_screen_pos(pt, cx, cy)
            r_pt = max(radius_px, self.style_config.marker_radius(pt.get("diam_cm", 0.0), False) + 4.0)
            d2 = (sx - px) ** 2 + (sy - py) ** 2
            if d2 <= r_pt * r_pt and d2 < best_dist2:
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
        if self.color_by == "species":
            return QtGui.QColor(self.style_config.get_species_color(pt.get("species", "")))
        if self.color_by == "diameter":
            return QtGui.QColor(self.style_config.get_diameter_color(pt.get("diam_cm", 0.0)))
        cls_code = str(pt.get("class_code", "t") or "t").lower()
        return QtGui.QColor(CLASS_MAP_COLORS.get(cls_code, "#52b788"))

    def _on_tile_ready(self, provider: str, _z: int, _x: int, _y: int):
        if provider == self.basemap_id or any(
            e.enabled and e.kind == "xyz" and e.id == provider for e in self.custom_basemaps
        ):
            self.update()

    def _draw_tile_grid_layer(
        self,
        painter: QtGui.QPainter,
        w: int,
        h: int,
        opacity: float,
        max_native: int,
        tile_fetcher,
        draw_placeholder: bool,
    ) -> None:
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

        painter.save()
        painter.setOpacity(opacity)
        placeholder_col = QtGui.QColor("#1c1f2b" if self.is_dark_theme else "#dfe5ec")
        for tx in range(tx_min, tx_max + 1):
            wrapped_tx = tx % n_tiles
            dst_x = (tx * TILE_SIZE - top_left_wx) * tile_scale
            for ty in range(ty_min, ty_max + 1):
                dst_y = (ty * TILE_SIZE - top_left_wy) * tile_scale
                dst_rect = QtCore.QRectF(dst_x, dst_y, screen_tile_sz + 0.5, screen_tile_sz + 0.5)
                req_z, req_x, req_y, src_rect = compute_tile_source(z_int, wrapped_tx, ty, max_native)
                pm = tile_fetcher(req_z, req_x, req_y)
                if pm is not None and not pm.isNull():
                    painter.drawPixmap(dst_rect, pm, src_rect)
                elif draw_placeholder:
                    painter.fillRect(dst_rect, placeholder_col)
        painter.restore()

    def _draw_custom_raster_layer(
        self,
        painter: QtGui.QPainter,
        entry: CustomBasemapEntry,
        cx: float,
        cy: float,
        w: int,
        h: int,
    ) -> None:
        pm = self._raster_cache.get(entry.id)
        if pm is None or pm.isNull() or not entry.bounds_wgs84:
            return
        min_lat, max_lat, min_lon, max_lon = entry.bounds_wgs84
        tl_wx, tl_wy = latlon_to_world_px(max_lat, min_lon, self.zoom)
        br_wx, br_wy = latlon_to_world_px(min_lat, max_lon, self.zoom)
        dx1 = w / 2.0 + (tl_wx - cx)
        dy1 = h / 2.0 + (tl_wy - cy)
        dx2 = w / 2.0 + (br_wx - cx)
        dy2 = h / 2.0 + (br_wy - cy)
        bbox = QtCore.QRectF(min(dx1, dx2), min(dy1, dy2), abs(dx2 - dx1), abs(dy2 - dy1))
        if bbox.right() < -20 or bbox.left() > w + 20 or bbox.bottom() < -20 or bbox.top() > h + 20:
            return

        painter.save()
        painter.setOpacity(max(0.1, min(1.0, float(entry.opacity))))
        corners = entry.corners_wgs84
        drawn_quad = False
        if corners and len(corners) == 4:
            screen_pts: List[QtCore.QPointF] = []
            for cla, clo in corners:
                wx, wy = latlon_to_world_px(cla, clo, self.zoom)
                screen_pts.append(QtCore.QPointF(w / 2.0 + (wx - cx), h / 2.0 + (wy - cy)))
            # Если углы образуют заметный поворот относительно осей, применяем перспективно-аффинный перенос
            if abs(screen_pts[1].y() - screen_pts[0].y()) > 1.0 or abs(screen_pts[3].x() - screen_pts[0].x()) > 1.0:
                src_poly = QtGui.QPolygonF([
                    QtCore.QPointF(0.0, 0.0),
                    QtCore.QPointF(float(pm.width()), 0.0),
                    QtCore.QPointF(float(pm.width()), float(pm.height())),
                    QtCore.QPointF(0.0, float(pm.height())),
                ])
                dst_poly = QtGui.QPolygonF(screen_pts)
                tr = QtGui.QTransform()
                if QtGui.QTransform.quadToQuad(src_poly, dst_poly, tr):
                    painter.setTransform(tr, combine=True)
                    painter.drawPixmap(0, 0, pm)
                    drawn_quad = True

        if not drawn_quad:
            painter.drawPixmap(bbox, pm, QtCore.QRectF(0.0, 0.0, float(pm.width()), float(pm.height())))
        painter.restore()

    def paintEvent(self, event: QtGui.QPaintEvent):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

        w = self.width()
        h = self.height()
        bg_col = QtGui.QColor("#14161f" if self.is_dark_theme else "#eef2f6")
        painter.fillRect(0, 0, w, h, bg_col)

        cx, cy = latlon_to_world_px(self.center_lat, self.center_lon, self.zoom)

        # 1. Базовая подложка или сетка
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
            prov_cfg = BASEMAP_PROVIDERS.get(self.basemap_id, {})
            max_native = int(prov_cfg.get("max_native_zoom", 19))
            self._draw_tile_grid_layer(
                painter,
                w,
                h,
                opacity=self.basemap_opacity,
                max_native=max_native,
                tile_fetcher=lambda rz, rx, ry: self.tile_manager.get_tile(self.basemap_id, rz, rx, ry),
                draw_placeholder=True,
            )

        # 2. Пользовательские подложки (в порядке добавления: растры, MBTiles, XYZ/TMS)
        for entry in self.custom_basemaps:
            if not entry.enabled:
                continue
            if entry.kind == "raster":
                self._draw_custom_raster_layer(painter, entry, cx, cy, w, h)
            elif entry.kind == "mbtiles":
                reader = self._mbtiles_readers.get(entry.id)
                if reader is not None:
                    self._draw_tile_grid_layer(
                        painter,
                        w,
                        h,
                        opacity=max(0.1, min(1.0, float(entry.opacity))),
                        max_native=int(entry.max_zoom),
                        tile_fetcher=reader.get_tile,
                        draw_placeholder=False,
                    )
            elif entry.kind == "xyz":
                self._draw_tile_grid_layer(
                    painter,
                    w,
                    h,
                    opacity=max(0.1, min(1.0, float(entry.opacity))),
                    max_native=int(entry.max_zoom),
                    tile_fetcher=lambda rz, rx, ry, pid=entry.id: self.tile_manager.get_tile(pid, rz, rx, ry),
                    draw_placeholder=False,
                )

        # 3. Точечные объекты из GeoPackage / таблицы
        selected_draw = None
        hovered_draw = None
        regular_labels: List[Tuple[Dict[str, Any], float, float, float]] = []

        for idx, pt in enumerate(self.points):
            sx, sy = self._point_screen_pos(pt, cx, cy)
            if sx < -28 or sx > w + 28 or sy < -28 or sy > h + 28:
                continue
            if pt.get("row_idx") == self.selected_row and self.selected_row >= 0:
                selected_draw = (pt, sx, sy)
                continue

            col = self._color_for_point(pt)
            is_hov = idx == self.hovered_point_idx
            r = self.style_config.marker_radius(pt.get("diam_cm", 0.0), hovered=is_hov)
            painter.setPen(QtGui.QPen(QtGui.QColor("#0b0d12"), 1.4))
            painter.setBrush(QtGui.QBrush(col))
            painter.drawEllipse(QtCore.QPointF(sx, sy), r, r)

            if is_hov:
                hovered_draw = (pt, sx, sy, r)
            elif self.show_labels and self.zoom >= 13.0:
                regular_labels.append((pt, sx, sy, r))

        # Выбранный объект всегда поверх остальных
        if selected_draw is not None:
            pt, sx, sy = selected_draw
            col = self._color_for_point(pt)
            base_r = self.style_config.marker_radius(pt.get("diam_cm", 0.0), hovered=False)
            sel_r = max(7.5, base_r + 2.0)
            painter.setPen(QtGui.QPen(QtGui.QColor("#ffd166"), 2.6))
            painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 209, 102, 55)))
            painter.drawEllipse(QtCore.QPointF(sx, sy), sel_r + 5.0, sel_r + 5.0)

            painter.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 2.0))
            painter.setBrush(QtGui.QBrush(col))
            painter.drawEllipse(QtCore.QPointF(sx, sy), sel_r, sel_r)

        # 4. Предварительно рассчитываем область легенды, чтобы подписи точек не заезжали под неё
        legend_layout = None
        if self.show_legend and self.points:
            legend_layout = self._compute_legend_layout(painter, w, h)

        # 5. Подписи объектов с жадной защитой от взаимного наложения
        self.last_drawn_labels = []
        placed_rects: List[QtCore.QRectF] = []
        if legend_layout is not None:
            placed_rects.append(legend_layout["box_rect"].adjusted(-4.0, -4.0, 4.0, 4.0))
        fm = painter.fontMetrics()

        def _try_place_badge(text: str, bx: float, by: float, highlight: bool = False) -> None:
            if not text:
                return
            tw = fm.horizontalAdvance(text) + 10
            th = fm.height() + 4
            rect = QtCore.QRectF(bx, by - th / 2.0, tw, th)
            if rect.left() < 2 or rect.right() > w - 2 or rect.top() < 2 or rect.bottom() > h - 28:
                if not highlight:
                    return
            padded = rect.adjusted(-3.0, -2.0, 3.0, 2.0)
            if not highlight and any(padded.intersects(prev) for prev in placed_rects):
                return
            self._draw_label_badge(painter, rect, text, highlight=highlight)
            placed_rects.append(padded)
            self.last_drawn_labels.append((text, rect))

        if selected_draw is not None:
            pt, sx, sy = selected_draw
            mode_sel = self.label_mode if self.show_labels else "filename"
            sel_txt = self.style_config.format_point_label(pt, mode_sel)
            if not sel_txt:
                sel_txt = Path(str(pt.get("filename", "") or "")).stem
            _try_place_badge(sel_txt, sx + 14.0, sy - 6.0, highlight=True)

        if hovered_draw is not None and self.show_labels:
            pt, sx, sy, r = hovered_draw
            hov_txt = self.style_config.format_point_label(pt, self.label_mode)
            _try_place_badge(hov_txt, sx + r + 5.0, sy - 4.0, highlight=False)

        if self.show_labels and self.zoom >= 13.0:
            for pt, sx, sy, r in regular_labels:
                lbl_txt = self.style_config.format_point_label(pt, self.label_mode)
                _try_place_badge(lbl_txt, sx + r + 4.0, sy - 4.0, highlight=False)

        if not self.points:
            painter.setPen(QtGui.QColor("#adb5bd" if self.is_dark_theme else "#495057"))
            painter.drawText(
                self.rect(),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "Нет объектов с координатами для отображения на карте.\n"
                "Откройте проект с GeoPackage (.gpkg) или заполненными Широтой/Долготой.",
            )

        # 6. Компактная легенда в правом верхнем углу
        if legend_layout is not None:
            self._draw_legend(painter, legend_layout)

        # 7. Масштабная линейка и подпись источников
        self._draw_scale_and_attribution(painter, w, h)

    def _draw_label_badge(
        self,
        painter: QtGui.QPainter,
        rect: QtCore.QRectF,
        text: str,
        highlight: bool = False,
    ):
        if highlight:
            bg = QtGui.QColor(27, 67, 50, 238)
            border = QtGui.QColor("#ffd166")
            txt_col = QtGui.QColor("#ffffff")
        elif self.is_dark_theme:
            bg = QtGui.QColor(20, 23, 32, 215)
            border = QtGui.QColor("#495057")
            txt_col = QtGui.QColor("#ffffff")
        else:
            bg = QtGui.QColor(255, 255, 255, 232)
            border = QtGui.QColor("#adb5bd")
            txt_col = QtGui.QColor("#212529")
        painter.setPen(QtGui.QPen(border, 1.0))
        painter.setBrush(QtGui.QBrush(bg))
        painter.drawRoundedRect(rect, 3, 3)
        painter.setPen(txt_col)
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)

    def _compute_legend_layout(self, painter: QtGui.QPainter, w: int, h: int) -> Optional[Dict[str, Any]]:
        title, items = self.style_config.build_legend_items(
            self.points, self.color_by, CLASS_MAP_COLORS, CLASS_MAP_NAMES
        )
        if not items or w < 280 or h < 200:
            return None

        max_rows = min(10, max(3, (h - 110) // 20))
        shown = items[:max_rows]
        hidden_cnt = max(0, len(items) - len(shown))

        fm = painter.fontMetrics()
        row_h = max(16, fm.height() + 2)
        lines = [f"{lbl} ({cnt})" for _col, lbl, cnt in shown]
        if hidden_cnt > 0:
            lines.append(f"… и ещё {hidden_cnt}")

        max_text_w = max(
            [fm.horizontalAdvance(title)] + [fm.horizontalAdvance(t) + 18 for t in lines]
        )
        box_w = min(max(145.0, float(max_text_w) + 20.0), float(w) * 0.42)
        box_h = float(14 + row_h + len(lines) * row_h)

        bx = float(w) - box_w - 10.0
        by = 10.0
        return {
            "title": title,
            "shown": shown,
            "hidden_cnt": hidden_cnt,
            "row_h": row_h,
            "box_w": box_w,
            "box_rect": QtCore.QRectF(bx, by, box_w, box_h),
        }

    def _draw_legend(self, painter: QtGui.QPainter, layout_info: Dict[str, Any]) -> None:
        title = layout_info["title"]
        shown = layout_info["shown"]
        hidden_cnt = layout_info["hidden_cnt"]
        row_h = layout_info["row_h"]
        box_w = layout_info["box_w"]
        box_rect = layout_info["box_rect"]
        bx = box_rect.x()
        by = box_rect.y()
        fm = painter.fontMetrics()

        painter.save()
        if self.is_dark_theme:
            bg = QtGui.QColor(22, 24, 33, 215)
            border = QtGui.QColor("#3d405b")
            title_col = QtGui.QColor("#edf2f4")
            txt_col = QtGui.QColor("#dee2e6")
        else:
            bg = QtGui.QColor(255, 255, 255, 228)
            border = QtGui.QColor("#ced4da")
            title_col = QtGui.QColor("#212529")
            txt_col = QtGui.QColor("#343a40")

        painter.setPen(QtGui.QPen(border, 1.0))
        painter.setBrush(QtGui.QBrush(bg))
        painter.drawRoundedRect(box_rect, 6, 6)

        font_bold = QtGui.QFont(painter.font())
        font_bold.setBold(True)
        painter.setFont(font_bold)
        painter.setPen(title_col)
        painter.drawText(
            QtCore.QRectF(bx + 10.0, by + 6.0, box_w - 16.0, float(row_h)),
            QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        font_norm = QtGui.QFont(painter.font())
        font_norm.setBold(False)
        painter.setFont(font_norm)

        cy_row = by + 6.0 + row_h
        for col_hex, lbl, cnt in shown:
            cy_mid = cy_row + row_h / 2.0
            painter.setPen(QtGui.QPen(QtGui.QColor("#0b0d12"), 1.0))
            painter.setBrush(QtGui.QBrush(QtGui.QColor(col_hex)))
            painter.drawEllipse(QtCore.QPointF(bx + 15.0, cy_mid), 4.8, 4.8)

            elided = fm.elidedText(f"{lbl} ({cnt})", QtCore.Qt.TextElideMode.ElideRight, int(box_w - 32))
            painter.setPen(txt_col)
            painter.drawText(
                QtCore.QRectF(bx + 26.0, cy_row, box_w - 34.0, float(row_h)),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                elided,
            )
            cy_row += row_h

        if hidden_cnt > 0:
            painter.setPen(QtGui.QColor("#8d99ae"))
            painter.drawText(
                QtCore.QRectF(bx + 10.0, cy_row, box_w - 16.0, float(row_h)),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                f"… и ещё {hidden_cnt}",
            )
        painter.restore()

    def _draw_scale_and_attribution(self, painter: QtGui.QPainter, w: int, h: int):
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

        parts = []
        base_attr = BASEMAP_PROVIDERS.get(self.basemap_id, {}).get("attribution", "")
        if base_attr:
            parts.append(base_attr)
        active_custom = [e.title for e in self.custom_basemaps if e.enabled]
        if active_custom:
            parts.append("Свои слои: " + ", ".join(active_custom[:2]) + ("…" if len(active_custom) > 2 else ""))
        attr = " | ".join(parts)
        if attr:
            fm = painter.fontMetrics()
            aw = min(float(w - bar_px - 36), float(fm.horizontalAdvance(attr) + 12))
            if aw > 40:
                rect = QtCore.QRectF(w - aw - 8, h - 22, aw, 18)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QColor(15, 17, 24, 165))
                painter.drawRoundedRect(rect, 3, 3)
                painter.setPen(QtGui.QColor("#dee2e6"))
                elided = fm.elidedText(attr, QtCore.Qt.TextElideMode.ElideRight, int(aw - 8))
                painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, elided)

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


def _apply_swatch_button_color(btn: QtWidgets.QPushButton, hex_color: str) -> None:
    col = QtGui.QColor(hex_color)
    lum = (0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()) if col.isValid() else 0.0
    txt_col = "#111111" if lum > 150 else "#ffffff"
    btn.setText(hex_color.upper())
    btn.setStyleSheet(
        f"background-color: {hex_color}; color: {txt_col}; "
        f"border: 1px solid #495057; border-radius: 4px; padding: 3px 8px; font-weight: bold;"
    )


class AddXyzBasemapDialog(QtWidgets.QDialog):
    """Окно добавления сетевой картографической подложки по шаблону адреса XYZ / TMS."""

    def __init__(self, parent=None, is_dark: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Добавить сервис карт (XYZ / TMS)")
        self.resize(520, 210)
        self.setStyleSheet(DARK_STYLESHEET if is_dark else LIGHT_STYLESHEET)

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        form.setSpacing(8)

        self.edit_title = QtWidgets.QLineEdit()
        self.edit_title.setPlaceholderText("Например: Ортофотоплан участка")
        form.addRow("Название слоя:", self.edit_title)

        self.edit_url = QtWidgets.QLineEdit()
        self.edit_url.setPlaceholderText("https://example.org/tiles/{z}/{x}/{y}.png")
        form.addRow("Шаблон адреса (URL):", self.edit_url)

        zoom_row = QtWidgets.QHBoxLayout()
        self.spin_max_zoom = QtWidgets.QSpinBox()
        self.spin_max_zoom.setRange(1, 22)
        self.spin_max_zoom.setValue(19)
        zoom_row.addWidget(self.spin_max_zoom)
        self.chk_tms = QtWidgets.QCheckBox("Инвертировать Y (схема TMS)")
        zoom_row.addWidget(self.chk_tms)
        zoom_row.addStretch()
        form.addRow("Макс. масштаб:", zoom_row)

        layout.addLayout(form)

        hint = QtWidgets.QLabel(
            "Адрес должен начинаться с http:// или https:// и содержать {z}, {x}, а также {y} или {-y}."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8d99ae; font-size: 8.5pt;")
        layout.addWidget(hint)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Добавить")
        btns.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_accept(self):
        ok, err = validate_xyz_url_template(self.edit_url.text())
        if not ok:
            QtWidgets.QMessageBox.warning(self, "Некорректный адрес", err)
            return
        self.accept()

    def build_entry(self) -> CustomBasemapEntry:
        url = self.edit_url.text().strip()
        title = self.edit_title.text().strip() or "Слой XYZ / TMS"
        pid = "xyz_" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        return CustomBasemapEntry(
            id=pid,
            kind="xyz",
            title=title,
            source=url,
            enabled=True,
            opacity=0.85,
            min_zoom=0,
            max_zoom=int(self.spin_max_zoom.value()),
            tms_y=bool(self.chk_tms.isChecked()),
            crs_label="EPSG:3857 (сеть)",
            size_label=f"z0–{int(self.spin_max_zoom.value())}",
            from_project=False,
        )


class CustomBasemapsDialog(QtWidgets.QDialog):
    """Окно управления пользовательскими подложками карты (растры, MBTiles, XYZ/TMS)."""

    basemaps_changed = QtCore.pyqtSignal(list)
    fit_entry_requested = QtCore.pyqtSignal(object)

    def __init__(
        self,
        entries: List[CustomBasemapEntry],
        project_dir: Optional[Path] = None,
        project_crs: Any = None,
        is_dark: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Пользовательские подложки карты")
        self.resize(780, 440)
        self.is_dark = bool(is_dark)
        self.project_dir = Path(project_dir) if project_dir else None
        self.project_crs = project_crs
        self._entries: List[CustomBasemapEntry] = [
            CustomBasemapEntry.from_dict(e.to_dict()) or e for e in entries
        ]
        self._rebuilding = False
        self._init_ui()
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark else LIGHT_STYLESHEET)
        self._rebuild_table()

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        hint = QtWidgets.QLabel(
            "Поддерживаются растры GeoTIFF (.tif/.tiff), изображения с файлом привязки "
            "(.png/.jpg + .pgw/.jgw/.tfw/.wld), автономные базы MBTiles (.mbtiles) и адреса XYZ / TMS.\n"
            "Слои из папок проекта basemaps/, maps/, ortho/ подключаются автоматически."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8d99ae; font-size: 9pt;")
        root.addWidget(hint)

        add_bar = QtWidgets.QHBoxLayout()
        self.btn_add_raster = QtWidgets.QPushButton("Добавить растр / GeoTIFF…")
        self.btn_add_raster.setIcon(get_icon("plus", is_dark=self.is_dark, size=14))
        self.btn_add_raster.clicked.connect(self._on_add_raster)
        add_bar.addWidget(self.btn_add_raster)

        self.btn_add_mbtiles = QtWidgets.QPushButton("Добавить MBTiles…")
        self.btn_add_mbtiles.setIcon(get_icon("layers", is_dark=self.is_dark, size=14))
        self.btn_add_mbtiles.clicked.connect(self._on_add_mbtiles)
        add_bar.addWidget(self.btn_add_mbtiles)

        self.btn_add_xyz = QtWidgets.QPushButton("Добавить адрес XYZ / TMS…")
        self.btn_add_xyz.setIcon(get_icon("map", is_dark=self.is_dark, size=14))
        self.btn_add_xyz.clicked.connect(self._on_add_xyz)
        add_bar.addWidget(self.btn_add_xyz)
        add_bar.addStretch()
        root.addLayout(add_bar)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Вкл.", "Название", "Тип", "Источник и система координат", "Прозрачность"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 180)
        self.table.setColumnWidth(4, 102)
        self.table.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.table, 1)

        ctrl_bar = QtWidgets.QHBoxLayout()
        self.btn_fit = QtWidgets.QPushButton("Перейти к границам")
        self.btn_fit.clicked.connect(self._on_fit_selected)
        ctrl_bar.addWidget(self.btn_fit)

        self.btn_up = QtWidgets.QPushButton("Выше")
        self.btn_up.clicked.connect(lambda: self._move_selected(-1))
        ctrl_bar.addWidget(self.btn_up)

        self.btn_down = QtWidgets.QPushButton("Ниже")
        self.btn_down.clicked.connect(lambda: self._move_selected(1))
        ctrl_bar.addWidget(self.btn_down)

        self.btn_remove = QtWidgets.QPushButton("Удалить")
        self.btn_remove.setIcon(get_icon("trash-2", is_dark=self.is_dark, size=14))
        self.btn_remove.clicked.connect(self._on_remove_selected)
        ctrl_bar.addWidget(self.btn_remove)

        ctrl_bar.addStretch()
        self.btn_close = QtWidgets.QPushButton("Закрыть")
        self.btn_close.clicked.connect(self.accept)
        ctrl_bar.addWidget(self.btn_close)
        root.addLayout(ctrl_bar)

    def _rebuild_table(self):
        self._rebuilding = True
        try:
            self.table.setRowCount(len(self._entries))
            kind_names = {
                "raster": "Растр",
                "mbtiles": "MBTiles",
                "xyz": "XYZ / TMS",
            }
            for row, entry in enumerate(self._entries):
                chk_item = QtWidgets.QTableWidgetItem("")
                chk_item.setFlags(
                    QtCore.Qt.ItemFlag.ItemIsEnabled
                    | QtCore.Qt.ItemFlag.ItemIsSelectable
                    | QtCore.Qt.ItemFlag.ItemIsUserCheckable
                )
                chk_item.setCheckState(
                    QtCore.Qt.CheckState.Checked if entry.enabled else QtCore.Qt.CheckState.Unchecked
                )
                self.table.setItem(row, 0, chk_item)

                title_item = QtWidgets.QTableWidgetItem(entry.title)
                if entry.from_project:
                    title_item.setToolTip("Подложка из папки проекта")
                self.table.setItem(row, 1, title_item)

                k_lbl = kind_names.get(entry.kind, entry.kind)
                if entry.from_project:
                    k_lbl += " (проект)"
                type_item = QtWidgets.QTableWidgetItem(k_lbl)
                type_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(row, 2, type_item)

                src_desc = entry.source
                if entry.kind in ("raster", "mbtiles") and not Path(entry.source).is_file():
                    src_desc = f"[Файл не найден] {entry.source}"
                elif entry.crs_label or entry.size_label:
                    meta = ", ".join(p for p in (entry.crs_label, entry.size_label) if p)
                    src_desc = f"{meta} — {entry.source}"
                src_item = QtWidgets.QTableWidgetItem(src_desc)
                src_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                src_item.setToolTip(entry.source)
                self.table.setItem(row, 3, src_item)

                spin = QtWidgets.QSpinBox()
                spin.setRange(10, 100)
                spin.setSingleStep(5)
                spin.setSuffix("%")
                spin.setValue(int(round(entry.opacity * 100.0)))
                spin.valueChanged.connect(lambda val, r=row: self._on_opacity_changed(r, val))
                self.table.setCellWidget(row, 4, spin)
        finally:
            self._rebuilding = False

    def _emit_changed(self):
        self.basemaps_changed.emit(list(self._entries))

    def _on_item_changed(self, item: QtWidgets.QTableWidgetItem):
        if self._rebuilding:
            return
        row = item.row()
        if not (0 <= row < len(self._entries)):
            return
        col = item.column()
        if col == 0:
            self._entries[row].enabled = item.checkState() == QtCore.Qt.CheckState.Checked
            self._emit_changed()
        elif col == 1:
            txt = item.text().strip()
            if txt:
                self._entries[row].title = txt
                self._emit_changed()

    def _on_opacity_changed(self, row: int, val: int):
        if self._rebuilding or not (0 <= row < len(self._entries)):
            return
        self._entries[row].opacity = max(0.1, min(1.0, val / 100.0))
        self._emit_changed()

    def _ask_epsg_dialog(self, file_name: str) -> Optional[str]:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Выбор системы координат растра")
        dlg.resize(420, 160)
        dlg.setStyleSheet(DARK_STYLESHEET if self.is_dark else LIGHT_STYLESHEET)
        lay = QtWidgets.QVBoxLayout(dlg)
        lbl = QtWidgets.QLabel(
            f"Для файла «{file_name}» не найдена встроенная система координат (.prj / GeoKey).\n"
            f"Выберите или введите код EPSG:"
        )
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        combo = QtWidgets.QComboBox()
        combo.setEditable(True)
        if self.project_crs is not None:
            combo.addItem(str(self.project_crs))
        for code in _COMMON_EPSG_SUGGESTIONS:
            if combo.findText(code) < 0:
                combo.addItem(code)
        lay.addWidget(combo)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Применить")
        btns.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            return combo.currentText().strip() or None
        return None

    def _upsert_entry(self, entry: CustomBasemapEntry):
        for idx, existing in enumerate(self._entries):
            if existing.id == entry.id or (
                existing.kind == entry.kind and existing.source.lower() == entry.source.lower()
            ):
                self._entries[idx] = entry
                self._rebuild_table()
                self.table.selectRow(idx)
                self._emit_changed()
                return
        self._entries.append(entry)
        self._rebuild_table()
        self.table.selectRow(len(self._entries) - 1)
        self._emit_changed()

    def _on_add_raster(self):
        start_dir = str(self.project_dir) if self.project_dir and self.project_dir.is_dir() else ""
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Выберите растровую подложку (GeoTIFF или изображение с привязкой)",
            start_dir,
            "Растры (*.tif *.tiff *.png *.jpg *.jpeg *.bmp);;Все файлы (*)",
        )
        if not file_path:
            return
        p = Path(file_path)
        try:
            entry = build_entry_from_raster(p, fallback_crs=self.project_crs)
        except MissingCrsError:
            epsg = self._ask_epsg_dialog(p.name)
            if not epsg:
                return
            try:
                entry = build_entry_from_raster(p, fallback_crs=self.project_crs, explicit_crs=epsg)
            except Exception as ex2:
                QtWidgets.QMessageBox.critical(self, "Ошибка привязки растра", str(ex2))
                return
        except Exception as ex:
            QtWidgets.QMessageBox.critical(self, "Ошибка загрузки растра", str(ex))
            return

        self._upsert_entry(entry)

    def _on_add_mbtiles(self):
        start_dir = str(self.project_dir) if self.project_dir and self.project_dir.is_dir() else ""
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Выберите автономную карту MBTiles",
            start_dir,
            "Базы карт MBTiles (*.mbtiles)",
        )
        if not file_path:
            return
        try:
            entry = build_entry_from_mbtiles(Path(file_path))
        except Exception as ex:
            QtWidgets.QMessageBox.critical(self, "Ошибка чтения MBTiles", str(ex))
            return
        self._upsert_entry(entry)

    def _on_add_xyz(self):
        dlg = AddXyzBasemapDialog(parent=self, is_dark=self.is_dark)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._upsert_entry(dlg.build_entry())

    def _on_fit_selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            if entry.bounds_wgs84 is None:
                QtWidgets.QMessageBox.information(
                    self, "Границы неизвестны", "Для этого сетевого слоя не заданы географические границы."
                )
                return
            self.fit_entry_requested.emit(entry)

    def _move_selected(self, delta: int):
        row = self.table.currentRow()
        target = row + delta
        if not (0 <= row < len(self._entries)) or not (0 <= target < len(self._entries)):
            return
        self._entries[row], self._entries[target] = self._entries[target], self._entries[row]
        self._rebuild_table()
        self.table.selectRow(target)
        self._emit_changed()

    def _on_remove_selected(self):
        row = self.table.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        entry = self._entries[row]
        if entry.from_project:
            entry.enabled = False
            self._rebuild_table()
            self._emit_changed()
            QtWidgets.QMessageBox.information(
                self,
                "Слой проекта отключён",
                "Подложка из папки проекта отключена (файл на диске не удаляется).",
            )
            return
        self._entries.pop(row)
        self._rebuild_table()
        self._emit_changed()


class MapStyleDialog(QtWidgets.QDialog):
    """Окно настройки цветов и подписей по породам, а также диапазонов диаметров."""

    style_applied = QtCore.pyqtSignal(object)

    def __init__(
        self,
        style_config: MapStyleConfig,
        project_species: List[str],
        initial_tab: int = 0,
        is_dark: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Настройка цветов и подписей карты")
        self.resize(720, 520)
        self.is_dark = bool(is_dark)
        self.cfg = style_config.clone()

        merged: Dict[str, str] = {}
        for sp in list(project_species) + list(COMMON_SPECIES):
            raw = str(sp or "").strip()
            nk = normalize_species_key(raw)
            if nk and nk not in merged:
                merged[nk] = raw
        for nk in list(self.cfg.species_colors.keys()) + list(self.cfg.species_labels.keys()):
            if nk and nk not in merged:
                merged[nk] = nk.capitalize()

        self._species_list: List[str] = sorted(
            merged.values(),
            key=lambda s: (0 if s in project_species else 1, s.lower()),
        )
        self._rebuilding_species = False
        self._rebuilding_bins = False

        self._init_ui(initial_tab=initial_tab)
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark else LIGHT_STYLESHEET)
        self._rebuild_species_table()
        self._rebuild_diam_table()

    def _init_ui(self, initial_tab: int = 0):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(8)

        self.tabs = QtWidgets.QTabWidget()
        root.addWidget(self.tabs, 1)

        # Вкладка 1: Породы
        tab_sp = QtWidgets.QWidget()
        lay_sp = QtWidgets.QVBoxLayout(tab_sp)

        top_sp = QtWidgets.QHBoxLayout()
        self.edit_sp_search = QtWidgets.QLineEdit()
        self.edit_sp_search.setPlaceholderText("Фильтр по названию породы…")
        self.edit_sp_search.textChanged.connect(self._apply_species_filter)
        top_sp.addWidget(self.edit_sp_search, 1)

        self.btn_add_sp = QtWidgets.QPushButton("Добавить породу…")
        self.btn_add_sp.setIcon(get_icon("plus", is_dark=self.is_dark, size=14))
        self.btn_add_sp.clicked.connect(self._on_add_species)
        top_sp.addWidget(self.btn_add_sp)

        self.btn_reset_sp_all = QtWidgets.QPushButton("Сбросить все породы")
        self.btn_reset_sp_all.clicked.connect(self._on_reset_all_species)
        top_sp.addWidget(self.btn_reset_sp_all)
        lay_sp.addLayout(top_sp)

        self.table_species = QtWidgets.QTableWidget(0, 4)
        self.table_species.setHorizontalHeaderLabels(["Порода", "Цвет", "Короткая подпись на карте", "Сброс"])
        self.table_species.verticalHeader().setVisible(False)
        hh_sp = self.table_species.horizontalHeader()
        hh_sp.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hh_sp.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh_sp.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Interactive)
        hh_sp.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_species.setColumnWidth(2, 185)
        self.table_species.itemChanged.connect(self._on_species_item_changed)
        lay_sp.addWidget(self.table_species, 1)

        self.tabs.addTab(tab_sp, "Породы (цвета и подписи)")

        # Вкладка 2: Диаметры
        tab_d = QtWidgets.QWidget()
        lay_d = QtWidgets.QVBoxLayout(tab_d)

        top_d = QtWidgets.QHBoxLayout()
        self.chk_size_by_diam = QtWidgets.QCheckBox("Масштабировать размер маркера по диаметру")
        self.chk_size_by_diam.setChecked(self.cfg.size_by_diameter)
        self.chk_size_by_diam.toggled.connect(lambda c: setattr(self.cfg, "size_by_diameter", bool(c)))
        top_d.addWidget(self.chk_size_by_diam)
        top_d.addStretch()

        top_d.addWidget(QtWidgets.QLabel("Не указан (0 см):"))
        self.btn_empty_diam_col = QtWidgets.QPushButton()
        _apply_swatch_button_color(self.btn_empty_diam_col, self.cfg.diameter_empty_color)
        self.btn_empty_diam_col.clicked.connect(self._on_pick_empty_diam_color)
        top_d.addWidget(self.btn_empty_diam_col)
        lay_d.addLayout(top_d)

        self.table_diam = QtWidgets.QTableWidget(0, 3)
        self.table_diam.setHorizontalHeaderLabels(["Верхняя граница (до см)", "Цвет", "Подпись в легенде"])
        self.table_diam.verticalHeader().setVisible(False)
        hh_d = self.table_diam.horizontalHeader()
        hh_d.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh_d.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh_d.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table_diam.itemChanged.connect(self._on_diam_item_changed)
        lay_d.addWidget(self.table_diam, 1)

        d_btns = QtWidgets.QHBoxLayout()
        self.btn_add_bin = QtWidgets.QPushButton("Добавить диапазон")
        self.btn_add_bin.setIcon(get_icon("plus", is_dark=self.is_dark, size=14))
        self.btn_add_bin.clicked.connect(self._on_add_diam_bin)
        d_btns.addWidget(self.btn_add_bin)

        self.btn_del_bin = QtWidgets.QPushButton("Удалить диапазон")
        self.btn_del_bin.setIcon(get_icon("trash-2", is_dark=self.is_dark, size=14))
        self.btn_del_bin.clicked.connect(self._on_remove_diam_bin)
        d_btns.addWidget(self.btn_del_bin)

        self.btn_reset_bins = QtWidgets.QPushButton("Сбросить по умолчанию")
        self.btn_reset_bins.clicked.connect(self._on_reset_diam_bins)
        d_btns.addWidget(self.btn_reset_bins)
        d_btns.addStretch()
        lay_d.addLayout(d_btns)

        self.tabs.addTab(tab_d, "Диаметры")
        self.tabs.setCurrentIndex(max(0, min(1, int(initial_tab))))

        # Кнопки снизу
        bottom = QtWidgets.QDialogButtonBox()
        btn_apply = bottom.addButton("Применить", QtWidgets.QDialogButtonBox.ButtonRole.ApplyRole)
        btn_ok = bottom.addButton("ОК", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        btn_cancel = bottom.addButton("Отмена", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        btn_apply.clicked.connect(lambda: self.style_applied.emit(self.get_config()))
        btn_ok.clicked.connect(self.accept)
        btn_cancel.clicked.connect(self.reject)
        root.addWidget(bottom)

    def _rebuild_species_table(self):
        self._rebuilding_species = True
        try:
            self.table_species.setRowCount(len(self._species_list))
            for row, sp_name in enumerate(self._species_list):
                item_name = QtWidgets.QTableWidgetItem(sp_name)
                item_name.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                self.table_species.setItem(row, 0, item_name)

                btn_col = QtWidgets.QPushButton()
                col_hex = self.cfg.get_species_color(sp_name)
                _apply_swatch_button_color(btn_col, col_hex)
                btn_col.clicked.connect(lambda _c=False, s=sp_name, r=row: self._on_pick_species_color(s, r))
                self.table_species.setCellWidget(row, 1, btn_col)

                key = normalize_species_key(sp_name)
                custom_lbl = self.cfg.species_labels.get(key, "")
                item_lbl = QtWidgets.QTableWidgetItem(custom_lbl)
                self.table_species.setItem(row, 2, item_lbl)

                btn_rst = QtWidgets.QPushButton("Сбросить")
                btn_rst.clicked.connect(lambda _c=False, s=sp_name, r=row: self._on_reset_species_row(s, r))
                self.table_species.setCellWidget(row, 3, btn_rst)
        finally:
            self._rebuilding_species = False
        self._apply_species_filter(self.edit_sp_search.text())

    def _apply_species_filter(self, text: str):
        needle = normalize_species_key(text)
        for row, sp in enumerate(self._species_list):
            hide = bool(needle and needle not in normalize_species_key(sp))
            self.table_species.setRowHidden(row, hide)

    def _on_pick_species_color(self, sp_name: str, row: int):
        cur = QtGui.QColor(self.cfg.get_species_color(sp_name))
        picked = QtWidgets.QColorDialog.getColor(cur, self, f"Цвет для породы «{sp_name}»")
        if picked.isValid():
            self.cfg.set_species_color(sp_name, picked.name())
            btn = self.table_species.cellWidget(row, 1)
            if isinstance(btn, QtWidgets.QPushButton):
                _apply_swatch_button_color(btn, picked.name())

    def _on_species_item_changed(self, item: QtWidgets.QTableWidgetItem):
        if self._rebuilding_species or item.column() != 2:
            return
        row = item.row()
        if 0 <= row < len(self._species_list):
            self.cfg.set_species_label(self._species_list[row], item.text().strip())

    def _on_reset_species_row(self, sp_name: str, row: int):
        self.cfg.set_species_color(sp_name, None)
        self.cfg.set_species_label(sp_name, None)
        self._rebuilding_species = True
        try:
            btn = self.table_species.cellWidget(row, 1)
            if isinstance(btn, QtWidgets.QPushButton):
                _apply_swatch_button_color(btn, self.cfg.get_species_color(sp_name))
            item = self.table_species.item(row, 2)
            if item is not None:
                item.setText("")
        finally:
            self._rebuilding_species = False

    def _on_reset_all_species(self):
        self.cfg.species_colors.clear()
        self.cfg.species_labels.clear()
        self._rebuild_species_table()

    def _on_add_species(self):
        text, ok = QtWidgets.QInputDialog.getText(
            self, "Добавить породу", "Введите название породы для настройки цвета и подписи:"
        )
        if not ok or not text.strip():
            return
        nk = normalize_species_key(text)
        for idx, existing in enumerate(self._species_list):
            if normalize_species_key(existing) == nk:
                self.table_species.selectRow(idx)
                return
        self._species_list.insert(0, text.strip())
        self._rebuild_species_table()
        self.table_species.selectRow(0)

    def _rebuild_diam_table(self):
        self._rebuilding_bins = True
        try:
            bins = self.cfg.diameter_bins
            self.table_diam.setRowCount(len(bins))
            for row, b in enumerate(bins):
                mv = b.get("max_cm")
                if mv is None:
                    lim_item = QtWidgets.QTableWidgetItem("∞ (все свыше)")
                    lim_item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                    self.table_diam.setItem(row, 0, lim_item)
                else:
                    self.table_diam.setItem(row, 0, QtWidgets.QTableWidgetItem(""))
                    spin = QtWidgets.QDoubleSpinBox()
                    spin.setRange(1.0, 500.0)
                    spin.setDecimals(1)
                    spin.setSuffix(" см")
                    spin.setValue(float(mv))
                    spin.valueChanged.connect(lambda val, r=row: self._on_diam_limit_changed(r, val))
                    spin.editingFinished.connect(self._on_diam_limit_finished)
                    self.table_diam.setCellWidget(row, 0, spin)

                btn_col = QtWidgets.QPushButton()
                _apply_swatch_button_color(btn_col, str(b["color"]))
                btn_col.clicked.connect(lambda _c=False, r=row: self._on_pick_diam_color(r))
                self.table_diam.setCellWidget(row, 1, btn_col)

                self.table_diam.setItem(row, 2, QtWidgets.QTableWidgetItem(str(b["label"])))
        finally:
            self._rebuilding_bins = False

    def _on_pick_empty_diam_color(self):
        picked = QtWidgets.QColorDialog.getColor(
            QtGui.QColor(self.cfg.diameter_empty_color), self, "Цвет при неуказанном диаметре"
        )
        if picked.isValid():
            self.cfg.diameter_empty_color = picked.name()
            _apply_swatch_button_color(self.btn_empty_diam_col, picked.name())

    def _on_pick_diam_color(self, row: int):
        if not (0 <= row < len(self.cfg.diameter_bins)):
            return
        cur = QtGui.QColor(str(self.cfg.diameter_bins[row]["color"]))
        picked = QtWidgets.QColorDialog.getColor(cur, self, "Цвет диапазона диаметров")
        if picked.isValid():
            self.cfg.diameter_bins[row]["color"] = picked.name()
            btn = self.table_diam.cellWidget(row, 1)
            if isinstance(btn, QtWidgets.QPushButton):
                _apply_swatch_button_color(btn, picked.name())

    def _on_diam_limit_changed(self, row: int, val: float):
        if self._rebuilding_bins or not (0 <= row < len(self.cfg.diameter_bins)):
            return
        self.cfg.diameter_bins[row]["max_cm"] = round(float(val), 1)

    def _on_diam_limit_finished(self):
        if self._rebuilding_bins:
            return
        self.cfg.diameter_bins = normalize_diameter_bins(self.cfg.diameter_bins)
        QtCore.QTimer.singleShot(0, self._rebuild_diam_table)

    def _on_diam_item_changed(self, item: QtWidgets.QTableWidgetItem):
        if self._rebuilding_bins or item.column() != 2:
            return
        row = item.row()
        if 0 <= row < len(self.cfg.diameter_bins):
            self.cfg.diameter_bins[row]["label"] = item.text().strip()

    def _on_add_diam_bin(self):
        finite_vals = [float(b["max_cm"]) for b in self.cfg.diameter_bins if b.get("max_cm") is not None]
        next_val = (max(finite_vals) + 15.0) if finite_vals else 15.0
        self.cfg.diameter_bins.insert(
            max(0, len(self.cfg.diameter_bins) - 1),
            {"max_cm": next_val, "color": "#9b5de5", "label": ""},
        )
        self.cfg.diameter_bins = normalize_diameter_bins(self.cfg.diameter_bins)
        self._rebuild_diam_table()

    def _on_remove_diam_bin(self):
        row = self.table_diam.currentRow()
        if not (0 <= row < len(self.cfg.diameter_bins)):
            return
        if self.cfg.diameter_bins[row].get("max_cm") is None or len(self.cfg.diameter_bins) <= 2:
            QtWidgets.QMessageBox.information(
                self, "Удаление невозможно", "Должен оставаться минимум один порог и верхний открытый диапазон."
            )
            return
        self.cfg.diameter_bins.pop(row)
        self.cfg.diameter_bins = normalize_diameter_bins(self.cfg.diameter_bins)
        self._rebuild_diam_table()

    def _on_reset_diam_bins(self):
        self.cfg.diameter_bins = [dict(b) for b in DEFAULT_DIAMETER_BINS]
        self.cfg.diameter_empty_color = "#6c757d"
        self.cfg.size_by_diameter = False
        self.chk_size_by_diam.setChecked(False)
        _apply_swatch_button_color(self.btn_empty_diam_col, self.cfg.diameter_empty_color)
        self._rebuild_diam_table()

    def get_config(self) -> MapStyleConfig:
        res = self.cfg.clone()
        res.diameter_bins = normalize_diameter_bins(res.diameter_bins)
        return res


class MiniMapWindow(QtWidgets.QWidget):
    """Отдельное опциональное окно карты объектов с пользовательскими подложками и стилями."""

    object_selected = QtCore.pyqtSignal(int)
    window_closed = QtCore.pyqtSignal()

    def __init__(self, parent=None, is_dark: bool = True):
        super().__init__(parent, QtCore.Qt.WindowType.Window)
        self.setObjectName("minimap_window")
        self.setWindowTitle("Карта объектов (GeoPackage)")
        self.resize(940, 640)
        self.setMinimumSize(480, 360)

        self.is_dark = bool(is_dark)
        self.follow_selected = True
        self.source_label = "Нет данных"
        self.project_dir: Optional[Path] = None
        self.project_crs: Any = None
        self._user_basemaps: List[CustomBasemapEntry] = []
        self._project_basemaps: List[CustomBasemapEntry] = []
        self.style_config = MapStyleConfig()

        self.tile_manager = TileManager(parent=self)
        self._init_ui()
        self.set_dark_theme(self.is_dark)

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(4)

        # Строка 1: Подложка, прозрачность, свои слои, GPKG, навигация
        self.scroll_bar1 = HorizontalScrollArea()
        w1 = QtWidgets.QWidget()
        bar1 = QtWidgets.QHBoxLayout(w1)
        bar1.setContentsMargins(0, 0, 0, 0)
        bar1.setSpacing(6)

        bar1.addWidget(QtWidgets.QLabel("Подложка:"))
        self.combo_basemap = QtWidgets.QComboBox()
        for pid in ("osm", "otm", "esri", "none"):
            self.combo_basemap.addItem(BASEMAP_PROVIDERS[pid]["title"], pid)
        self.combo_basemap.currentIndexChanged.connect(self._on_basemap_changed)
        bar1.addWidget(self.combo_basemap)

        bar1.addWidget(QtWidgets.QLabel("Яркость:"))
        self.slider_opacity = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider_opacity.setRange(25, 100)
        self.slider_opacity.setValue(100)
        self.slider_opacity.setMinimumWidth(65)
        self.slider_opacity.setMaximumWidth(95)
        self.slider_opacity.valueChanged.connect(
            lambda v: self.canvas.set_basemap_opacity(v / 100.0)
        )
        bar1.addWidget(self.slider_opacity)

        self.btn_custom_basemaps = QtWidgets.QPushButton("Подложки…")
        self.btn_custom_basemaps.setToolTip(
            "Подключить свои подложки: GeoTIFF, растр с файлом привязки, MBTiles или адрес карты XYZ / TMS"
        )
        self.btn_custom_basemaps.clicked.connect(self._on_manage_custom_basemaps)
        bar1.addWidget(self.btn_custom_basemaps)

        self.btn_open_gpkg = QtWidgets.QPushButton("GPKG…")
        self.btn_open_gpkg.setToolTip("Загрузить произвольный файл GeoPackage (.gpkg) на карту")
        self.btn_open_gpkg.clicked.connect(self._on_open_custom_gpkg)
        bar1.addWidget(self.btn_open_gpkg)

        bar1.addStretch()

        self.btn_zoom_in = QtWidgets.QPushButton("+")
        self.btn_zoom_in.setFixedWidth(28)
        self.btn_zoom_in.setToolTip("Приблизить карту")
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.adjust_zoom(1.0))
        bar1.addWidget(self.btn_zoom_in)

        self.btn_zoom_out = QtWidgets.QPushButton("−")
        self.btn_zoom_out.setFixedWidth(28)
        self.btn_zoom_out.setToolTip("Отдалить карту")
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.adjust_zoom(-1.0))
        bar1.addWidget(self.btn_zoom_out)

        self.btn_fit_all = QtWidgets.QPushButton("Все")
        self.btn_fit_all.setToolTip("Показать все объекты проекта на карте")
        self.btn_fit_all.clicked.connect(lambda: self.canvas.fit_all_points())
        bar1.addWidget(self.btn_fit_all)

        self.btn_center_sel = QtWidgets.QPushButton("К точке")
        self.btn_center_sel.setToolTip("Центрировать карту на выбранном объекте")
        self.btn_center_sel.clicked.connect(lambda: self.canvas.center_on_selected())
        bar1.addWidget(self.btn_center_sel)

        self.scroll_bar1.setWidget(w1)
        root.addWidget(self.scroll_bar1)

        # Строка 2: Раскраска, настройка пород/диаметров, подписи, легенда, слежение
        self.scroll_bar2 = HorizontalScrollArea()
        w2 = QtWidgets.QWidget()
        bar2 = QtWidgets.QHBoxLayout(w2)
        bar2.setContentsMargins(0, 0, 0, 0)
        bar2.setSpacing(6)

        bar2.addWidget(QtWidgets.QLabel("Цвет:"))
        self.combo_color_by = QtWidgets.QComboBox()
        self.combo_color_by.addItem("По классу", "class")
        self.combo_color_by.addItem("По состоянию", "status")
        self.combo_color_by.addItem("По породе", "species")
        self.combo_color_by.addItem("По диаметру", "diameter")
        self.combo_color_by.currentIndexChanged.connect(self._on_color_by_changed)
        bar2.addWidget(self.combo_color_by)

        self.btn_style_settings = QtWidgets.QPushButton("Стиль…")
        self.btn_style_settings.setToolTip("Настроить цвета и короткие подписи пород, а также диапазоны диаметров")
        self.btn_style_settings.clicked.connect(self._on_open_style_dialog)
        bar2.addWidget(self.btn_style_settings)

        self.chk_labels = QtWidgets.QCheckBox("Подписи")
        self.chk_labels.toggled.connect(self._on_labels_toggled)
        bar2.addWidget(self.chk_labels)

        self.combo_label_mode = QtWidgets.QComboBox()
        for code, title in LABEL_MODES:
            self.combo_label_mode.addItem(title, code)
        self.combo_label_mode.setEnabled(False)
        self.combo_label_mode.currentIndexChanged.connect(
            lambda _i: self.canvas.set_label_mode(self.combo_label_mode.currentData() or "filename")
        )
        bar2.addWidget(self.combo_label_mode)

        self.chk_legend = QtWidgets.QCheckBox("Легенда")
        self.chk_legend.setChecked(True)
        self.chk_legend.toggled.connect(lambda c: self.canvas.set_show_legend(c))
        bar2.addWidget(self.chk_legend)

        self.chk_follow = QtWidgets.QCheckBox("Следить")
        self.chk_follow.setToolTip("Автоматически центрировать карту при выборе объекта в таблице")
        self.chk_follow.setChecked(self.follow_selected)
        self.chk_follow.toggled.connect(self._on_follow_toggled)
        bar2.addWidget(self.chk_follow)

        bar2.addStretch()
        self.scroll_bar2.setWidget(w2)
        root.addWidget(self.scroll_bar2)

        self.canvas = SlippyMapCanvas(self.tile_manager, parent=self)
        self.canvas.point_clicked.connect(self.object_selected.emit)
        self.canvas.cursor_latlon_changed.connect(self._on_cursor_latlon)
        self.canvas.zoom_changed.connect(lambda _z: self._update_status())
        root.addWidget(self.canvas, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.lbl_source = QtWidgets.QLabel("Источник: нет данных")
        self.lbl_source.setMinimumWidth(80)
        self.lbl_source.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred
        )
        self.lbl_coords = QtWidgets.QLabel("Широта: — | Долгота: — | Масштаб: 16.0")
        bottom.addWidget(self.lbl_source, 1)
        bottom.addWidget(self.lbl_coords)
        root.addLayout(bottom)

    def _on_basemap_changed(self, _idx: int):
        pid = self.combo_basemap.currentData() or "none"
        self.canvas.set_basemap(pid)

    def _on_color_by_changed(self, _idx: int):
        self.canvas.set_color_by(self.combo_color_by.currentData() or "class")

    def _on_labels_toggled(self, checked: bool):
        self.combo_label_mode.setEnabled(bool(checked))
        self.canvas.set_show_labels(bool(checked))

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
        full_src = f"Объектов на карте: {cnt} | Источник: {self.source_label}"
        self.lbl_source.setToolTip(full_src)
        fm = self.lbl_source.fontMetrics()
        avail = max(80, self.lbl_source.width())
        self.lbl_source.setText(fm.elidedText(full_src, QtCore.Qt.TextElideMode.ElideRight, avail))
        self.lbl_coords.setText(
            f"Широта: {self.canvas.center_lat:.6f} | Долгота: {self.canvas.center_lon:.6f} | "
            f"Масштаб: {self.canvas.zoom:.1f}"
        )

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self._update_status)

    def _all_custom_basemaps(self) -> List[CustomBasemapEntry]:
        combined = list(self._project_basemaps) + list(self._user_basemaps)
        order = getattr(self, "_basemap_order", None)
        if not order:
            return combined
        by_id = {e.id: e for e in combined}
        ordered = [by_id.pop(eid) for eid in order if eid in by_id]
        ordered.extend(by_id.values())
        return ordered

    def _sync_custom_basemaps(self):
        combined = self._all_custom_basemaps()
        self.canvas.set_custom_basemaps(combined)
        active_cnt = sum(1 for e in combined if e.enabled)
        if active_cnt > 0:
            self.btn_custom_basemaps.setText(f"Подложки ({active_cnt})…")
        else:
            self.btn_custom_basemaps.setText("Подложки…")
        errs = getattr(self.canvas, "_raster_errors", {}) or {}
        if errs:
            first_msg = next(iter(errs.values()))
            self.btn_custom_basemaps.setToolTip(
                f"Ошибки загрузки подложек ({len(errs)}): {first_msg}"
            )
            self.lbl_source.setToolTip(
                f"Ошибки загрузки подложек ({len(errs)}): {first_msg}"
            )
        else:
            self.btn_custom_basemaps.setToolTip(
                "Управление пользовательскими подложками (GeoTIFF, MBTiles, XYZ)"
            )

    def set_project_context(self, project_dir: Optional[Path], project_crs: Any = None):
        """Устанавливает контекст текущего проекта и подхватывает подложки из basemaps/, maps/, ortho/."""
        self.project_dir = Path(project_dir) if project_dir else None
        self.project_crs = project_crs
        self._project_basemaps = discover_project_basemaps(self.project_dir, fallback_crs=self.project_crs)
        self._sync_custom_basemaps()

    def add_custom_basemap(self, entry: CustomBasemapEntry):
        """Добавляет или обновляет пользовательскую подложку и перерисовывает карту."""
        if entry.from_project:
            target = self._project_basemaps
        else:
            target = self._user_basemaps
        for idx, ex in enumerate(target):
            if ex.id == entry.id or (ex.kind == entry.kind and ex.source.lower() == entry.source.lower()):
                target[idx] = entry
                self._sync_custom_basemaps()
                return
        target.append(entry)
        self._sync_custom_basemaps()

    def remove_custom_basemap(self, entry_id: str) -> bool:
        before = len(self._user_basemaps)
        self._user_basemaps = [e for e in self._user_basemaps if e.id != entry_id]
        if len(self._user_basemaps) != before:
            self._sync_custom_basemaps()
            return True
        return False

    def set_style_config(self, cfg: MapStyleConfig):
        self.style_config = cfg.clone()
        self.canvas.set_style_config(self.style_config)

    def update_row_attributes(self, row_idx: int, **fields: Any):
        self.canvas.update_point_attributes(row_idx, **fields)

    def _on_manage_custom_basemaps(self):
        dlg = CustomBasemapsDialog(
            entries=self._all_custom_basemaps(),
            project_dir=self.project_dir,
            project_crs=self.project_crs,
            is_dark=self.is_dark,
            parent=self,
        )

        def _apply_list(entries: List[CustomBasemapEntry]):
            self._basemap_order = [e.id for e in entries]
            self._project_basemaps = [e for e in entries if e.from_project]
            self._user_basemaps = [e for e in entries if not e.from_project]
            self._sync_custom_basemaps()

        def _fit_entry(entry: CustomBasemapEntry):
            if entry.bounds_wgs84:
                self.canvas.fit_bounds_wgs84(*entry.bounds_wgs84)

        dlg.basemaps_changed.connect(_apply_list)
        dlg.fit_entry_requested.connect(_fit_entry)
        dlg.exec()

    def _on_open_style_dialog(self):
        project_sp = sorted(
            {
                str(pt.get("species", "") or "").strip()
                for pt in self.canvas.points
                if str(pt.get("species", "") or "").strip()
            },
            key=str.lower,
        )
        initial_tab = 1 if (self.combo_color_by.currentData() == "diameter") else 0
        dlg = MapStyleDialog(
            style_config=self.style_config,
            project_species=project_sp,
            initial_tab=initial_tab,
            is_dark=self.is_dark,
            parent=self,
        )
        dlg.style_applied.connect(self.set_style_config)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.set_style_config(dlg.get_config())

    def _on_open_custom_gpkg(self):
        if gpd is None:
            QtWidgets.QMessageBox.warning(
                self, "Библиотека недоступна", "Модуль GeoPandas не установлен."
            )
            return
        start_dir = str(self.project_dir) if self.project_dir and self.project_dir.is_dir() else ""
        file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Выберите файл GeoPackage для отображения",
            start_dir,
            "Файлы GeoPackage (*.gpkg)",
        )
        if not file_path:
            return
        try:
            pts = load_external_gpkg_points(Path(file_path), list(CLASS_MAP_COLORS.keys()))
            if not pts:
                QtWidgets.QMessageBox.information(
                    self, "Пустой файл", "В выбранном файле GeoPackage отсутствуют точки с координатами."
                )
                return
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
        base_qss = DARK_STYLESHEET if self.is_dark else LIGHT_STYLESHEET
        self.setStyleSheet(base_qss)
        if hasattr(self, "scroll_bar1"):
            self.scroll_bar1.set_dark_theme(self.is_dark)
        if hasattr(self, "scroll_bar2"):
            self.scroll_bar2.set_dark_theme(self.is_dark)
        if hasattr(self, "btn_custom_basemaps"):
            self.btn_custom_basemaps.setIcon(get_icon("layers", is_dark=self.is_dark, size=14))
        if hasattr(self, "btn_open_gpkg"):
            self.btn_open_gpkg.setIcon(get_icon("folder-open", is_dark=self.is_dark, size=14))
        if hasattr(self, "btn_style_settings"):
            self.btn_style_settings.setIcon(get_icon("palette", is_dark=self.is_dark, size=14))
        self.canvas.set_dark_theme(self.is_dark)

    def save_settings(self, settings: QtCore.QSettings):
        settings.setValue("minimap_geometry", self.saveGeometry())
        settings.setValue("minimap_basemap", self.combo_basemap.currentData() or "osm")
        settings.setValue("minimap_opacity", int(self.slider_opacity.value()))
        settings.setValue("minimap_color_by", self.combo_color_by.currentData() or "class")
        settings.setValue("minimap_labels", bool(self.chk_labels.isChecked()))
        settings.setValue("minimap_label_mode", self.combo_label_mode.currentData() or "filename")
        settings.setValue("minimap_show_legend", bool(self.chk_legend.isChecked()))
        settings.setValue("minimap_follow", bool(self.chk_follow.isChecked()))
        settings.setValue("minimap_visible", bool(self.isVisible()))
        settings.setValue("minimap_style_json", self.style_config.to_json())
        settings.setValue(
            "minimap_custom_basemaps_json",
            json.dumps([e.to_dict() for e in self._user_basemaps], ensure_ascii=False),
        )

    def restore_settings(self, settings: QtCore.QSettings):
        geom = settings.value("minimap_geometry")
        if isinstance(geom, QtCore.QByteArray) and not geom.isEmpty():
            if self.restoreGeometry(geom):
                screens = QtGui.QGuiApplication.screens()
                if screens:
                    fg = self.frameGeometry()
                    if not any(s.availableGeometry().intersects(fg) for s in screens):
                        self.resize(940, 640)
                        center = screens[0].availableGeometry().center()
                        self.move(center.x() - 470, center.y() - 320)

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

        lbl_mode = str(settings.value("minimap_label_mode", "filename") or "filename")
        idx_lm = self.combo_label_mode.findData(lbl_mode)
        if idx_lm >= 0:
            self.combo_label_mode.setCurrentIndex(idx_lm)

        lbl_val = str(settings.value("minimap_labels", "false")).lower() in ("true", "1", "yes")
        self.chk_labels.setChecked(lbl_val)

        leg_val = str(settings.value("minimap_show_legend", "true")).lower() in ("true", "1", "yes")
        self.chk_legend.setChecked(leg_val)

        fol_val = str(settings.value("minimap_follow", "true")).lower() in ("true", "1", "yes")
        self.chk_follow.setChecked(fol_val)

        raw_style = str(settings.value("minimap_style_json", "") or "")
        if raw_style.strip():
            self.set_style_config(MapStyleConfig.from_json(raw_style))

        raw_bm = str(settings.value("minimap_custom_basemaps_json", "") or "")
        if raw_bm.strip():
            try:
                parsed = json.loads(raw_bm)
                if isinstance(parsed, list):
                    loaded: List[CustomBasemapEntry] = []
                    for item in parsed:
                        entry = CustomBasemapEntry.from_dict(item)
                        if entry is not None and not entry.from_project:
                            loaded.append(entry)
                    self._user_basemaps = loaded
                    self._sync_custom_basemaps()
            except Exception:
                pass
        self._reset_toolbar_scroll()

    def _reset_toolbar_scroll(self):
        for attr in ("scroll_bar1", "scroll_bar2"):
            sb_area = getattr(self, attr, None)
            if sb_area is not None:
                sb_area.horizontalScrollBar().setValue(0)

    def showEvent(self, event: QtGui.QShowEvent):
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._reset_toolbar_scroll)

    def closeEvent(self, event: QtGui.QCloseEvent):
        self.window_closed.emit()
        event.accept()

    def shutdown(self):
        self.canvas.close_resources()
        self.tile_manager.shutdown()
