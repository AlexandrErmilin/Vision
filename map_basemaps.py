"""
Модуль загрузки, геопривязки и автообнаружения пользовательских картографических подложек
для окна карты объектов Vision: GeoTIFF, растры с файлами привязки (.tfw/.pgw/.jgw/.wld),
автономные базы MBTiles (.mbtiles) и пользовательские адреса XYZ / TMS, а также
безопасная загрузка внешних файлов GeoPackage с сохранением диаметра и высоты.
"""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import numpy as np
from PIL import Image
from PyQt6 import QtCore, QtGui

try:
    import cv2
except ImportError:
    cv2 = None

try:
    import geopandas as gpd
except ImportError:
    gpd = None

try:
    from pyproj import CRS, Transformer
except ImportError:
    CRS = None
    Transformer = None

PROJECT_BASEMAP_DIRS: Tuple[str, ...] = ("basemaps", "maps", "ortho", "подложки")
RASTER_EXTENSIONS: Tuple[str, ...] = (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp")
TIFF_EXTENSIONS: Tuple[str, ...] = (".tif", ".tiff")
WORLD_FILE_EXTENSIONS: Dict[str, Tuple[str, ...]] = {
    ".tif": (".tfw", ".tifw", ".wld"),
    ".tiff": (".tfw", ".tifw", ".wld"),
    ".png": (".pgw", ".pngw", ".wld"),
    ".jpg": (".jgw", ".jpgw", ".jpegw", ".wld"),
    ".jpeg": (".jgw", ".jpgw", ".jpegw", ".wld"),
    ".bmp": (".bpw", ".wld"),
}
MAX_RASTER_PIXELS_SAFE = 300_000_000
MAX_LAT_MERC = 85.05112878


def safe_float(val: Any, default: float = 0.0) -> float:
    """Безопасно преобразует значение (в т.ч. с запятой) в float, отсеивая NaN и бесконечность."""
    if val is None:
        return default
    if isinstance(val, (int, float, np.integer, np.floating)):
        f = float(val)
        return f if math.isfinite(f) else default
    s = str(val).replace(",", ".").strip()
    if not s or s.lower() in ("nan", "none", "null", "inf", "-inf"):
        return default
    try:
        f = float(s)
        return f if math.isfinite(f) else default
    except (ValueError, TypeError):
        return default


def clean_str(val: Any) -> str:
    """Очищает строковое значение поля таблицы от NaN/None и лишних пробелов."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    s = str(val).strip()
    return "" if s.lower() in ("nan", "none", "null") else s


def sanitize_provider_id(raw: str) -> str:
    """Оставляет в идентификаторе поставщика карты только безопасные символы для пути кэша."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    return cleaned or "custom_layer"


def validate_xyz_url_template(url: str) -> Tuple[bool, str]:
    """Проверяет корректность шаблона URL для картографического сервиса XYZ / TMS."""
    raw = str(url or "").strip()
    if not raw:
        return False, "Укажите адрес (URL) шаблона карты."
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return False, "Адрес должен начинаться с http:// или https:// и содержать имя узла."
    if "{z}" not in raw or "{x}" not in raw:
        return False, "Шаблон должен содержать подстановки {z} и {x}."
    if "{y}" not in raw and "{-y}" not in raw:
        return False, "Шаблон должен содержать {y} (XYZ) или {-y} (TMS)."
    return True, ""


def format_xyz_url(url_template: str, z: int, x: int, y: int, tms_y: bool = False) -> str:
    """Подставляет координаты фрагмента (z, x, y) в шаблон URL с поддержкой {-y} и флага TMS."""
    n = 1 << int(z)
    inv_y = (n - 1) - int(y)
    out = str(url_template)
    out = out.replace("{-y}", str(inv_y))
    y_val = inv_y if tms_y else int(y)
    return (
        out.replace("{z}", str(int(z)))
        .replace("{x}", str(int(x)))
        .replace("{y}", str(y_val))
    )


class MissingCrsError(ValueError):
    """Исключение при отсутствии сведений о системе координат (CRS/EPSG) у растрового файла."""

    def __init__(self, message: str, bounds_raw: Optional[Tuple[float, float, float, float]] = None):
        super().__init__(message)
        self.bounds_raw = bounds_raw


@dataclass
class CustomBasemapEntry:
    """Описание пользовательской картографической подложки на карте объектов."""

    id: str
    kind: str  # "raster" | "mbtiles" | "xyz"
    title: str
    source: str
    enabled: bool = True
    opacity: float = 0.85
    bounds_wgs84: Optional[Tuple[float, float, float, float]] = None  # (min_lat, max_lat, min_lon, max_lon)
    corners_wgs84: Optional[List[Tuple[float, float]]] = None        # [(lat, lon), ...] для TL, TR, BR, BL
    min_zoom: int = 0
    max_zoom: int = 20
    tms_y: bool = False
    crs_label: str = ""
    size_label: str = ""
    from_project: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": str(self.id),
            "kind": str(self.kind),
            "title": str(self.title),
            "source": str(self.source),
            "enabled": bool(self.enabled),
            "opacity": float(self.opacity),
            "bounds_wgs84": list(self.bounds_wgs84) if self.bounds_wgs84 else None,
            "corners_wgs84": [list(pt) for pt in self.corners_wgs84] if self.corners_wgs84 else None,
            "min_zoom": int(self.min_zoom),
            "max_zoom": int(self.max_zoom),
            "tms_y": bool(self.tms_y),
            "crs_label": str(self.crs_label or ""),
            "size_label": str(self.size_label or ""),
            "from_project": bool(self.from_project),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["CustomBasemapEntry"]:
        if not isinstance(data, dict):
            return None
        kind = str(data.get("kind", "") or "").strip().lower()
        source = str(data.get("source", "") or "").strip()
        if kind not in ("raster", "mbtiles", "xyz") or not source:
            return None

        raw_bounds = data.get("bounds_wgs84")
        bounds_wgs84: Optional[Tuple[float, float, float, float]] = None
        if isinstance(raw_bounds, (list, tuple)) and len(raw_bounds) == 4:
            vals = [safe_float(v, math.nan) for v in raw_bounds]
            if all(math.isfinite(v) for v in vals):
                bounds_wgs84 = (vals[0], vals[1], vals[2], vals[3])

        raw_corners = data.get("corners_wgs84")
        corners_wgs84: Optional[List[Tuple[float, float]]] = None
        if isinstance(raw_corners, (list, tuple)) and len(raw_corners) == 4:
            pts: List[Tuple[float, float]] = []
            for item in raw_corners:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    la = safe_float(item[0], math.nan)
                    lo = safe_float(item[1], math.nan)
                    if math.isfinite(la) and math.isfinite(lo):
                        pts.append((la, lo))
            if len(pts) == 4:
                corners_wgs84 = pts

        eid = sanitize_provider_id(data.get("id") or hashlib.sha1(f"{kind}:{source}".encode("utf-8")).hexdigest()[:10])
        title = str(data.get("title") or Path(source).name or eid).strip()
        opacity = max(0.1, min(1.0, safe_float(data.get("opacity", 0.85), 0.85)))
        min_z = max(0, min(22, int(safe_float(data.get("min_zoom", 0), 0))))
        max_z = max(min_z, min(22, int(safe_float(data.get("max_zoom", 20), 20))))

        return cls(
            id=eid,
            kind=kind,
            title=title,
            source=source,
            enabled=bool(data.get("enabled", True)),
            opacity=opacity,
            bounds_wgs84=bounds_wgs84,
            corners_wgs84=corners_wgs84,
            min_zoom=min_z,
            max_zoom=max_z,
            tms_y=bool(data.get("tms_y", False)),
            crs_label=str(data.get("crs_label", "") or ""),
            size_label=str(data.get("size_label", "") or ""),
            from_project=bool(data.get("from_project", False)),
        )


def _find_sibling_ci(directory: Path, target_names: Sequence[str]) -> Optional[Path]:
    if not directory.is_dir():
        return None
    wanted = {n.lower(): n for n in target_names}
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    by_lower = {p.name.lower(): p for p in entries if p.is_file()}
    for orig in target_names:
        cand = by_lower.get(orig.lower())
        if cand is not None:
            return cand
    _ = wanted
    return None


def find_world_file(image_path: Path) -> Optional[Path]:
    """Ищет рядом с растром файл координатной привязки (.tfw, .tifw, .pgw, .jgw, .wld)."""
    p = Path(image_path)
    ext = p.suffix.lower()
    exts = WORLD_FILE_EXTENSIONS.get(ext, (".wld",))
    candidates = [f"{p.stem}{we}" for we in exts] + [f"{p.name}w"]
    return _find_sibling_ci(p.parent, candidates)


def find_prj_file(image_path: Path) -> Optional[Path]:
    """Ищет рядом с растром файл описания проекции (.prj)."""
    p = Path(image_path)
    return _find_sibling_ci(p.parent, (f"{p.stem}.prj", f"{p.name}.prj"))


def _read_world_file(world_path: Path) -> Tuple[float, float, float, float, float, float]:
    """Читает world-файл (A, D, B, E, C_ctr, F_ctr) и преобразует к углам верхнего левого пикселя."""
    lines = [
        ln.strip()
        for ln in world_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip()
    ]
    if len(lines) < 6:
        raise ValueError(f"Некорректный world-файл (ожидается 6 строк): {world_path.name}")
    a, d, b, e, cx, fy = (float(lines[i].replace(",", ".")) for i in range(6))
    # В world-файле координаты относятся к центру верхнего левого пикселя (0.5, 0.5)
    c = cx - 0.5 * a - 0.5 * b
    f = fy - 0.5 * d - 0.5 * e
    return a, d, b, e, c, f


def _read_aux_xml(image_path: Path) -> Tuple[Optional[Tuple[float, float, float, float, float, float]], Optional[str]]:
    """Извлекает GeoTransform и SRS из файла-спутника <имя>.aux.xml при наличии."""
    aux_path = _find_sibling_ci(image_path.parent, (f"{image_path.name}.aux.xml", f"{image_path.stem}.aux.xml"))
    if aux_path is None:
        return None, None
    try:
        root = ET.fromstring(aux_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None, None

    affine: Optional[Tuple[float, float, float, float, float, float]] = None
    srs_text: Optional[str] = None
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "GeoTransform" and el.text:
            parts = [p.strip() for p in el.text.replace(";", ",").split(",") if p.strip()]
            if len(parts) == 6:
                try:
                    c, a, b, f, d, e = (float(x) for x in parts)
                    affine = (a, d, b, e, c, f)
                except ValueError:
                    pass
        elif tag == "SRS" and el.text and el.text.strip():
            srs_text = el.text.strip()
    return affine, srs_text


def _parse_geokey_directory(raw_tag: Any) -> Dict[int, Tuple[int, int, int]]:
    """Разбирает GeoTIFF tag 34735 (GeoKeyDirectoryTag) в словарь key_id -> (loc, count, value)."""
    if not raw_tag:
        return {}
    try:
        vals = [int(v) for v in raw_tag]
    except Exception:
        return {}
    if len(vals) < 4:
        return {}
    num_keys = vals[3]
    out: Dict[int, Tuple[int, int, int]] = {}
    max_entries = min(num_keys, (len(vals) - 4) // 4)
    for i in range(max_entries):
        base = 4 + i * 4
        key_id, loc, count, val = vals[base : base + 4]
        out[int(key_id)] = (int(loc), int(count), int(val))
    return out


def _read_geotiff_affine_and_crs(img: Image.Image) -> Tuple[Optional[Tuple[float, float, float, float, float, float]], Optional[str]]:
    """Извлекает аффинную привязку и EPSG-код из GeoTIFF-тегов изображения PIL."""
    tags = getattr(img, "tag_v2", None)
    if tags is None:
        return None, None

    geokeys = _parse_geokey_directory(tags.get(34735))
    crs_epsg: Optional[str] = None
    for gk_id in (3072, 2048):
        entry = geokeys.get(gk_id)
        if entry is not None:
            loc, _cnt, val = entry
            if loc == 0 and 1 <= val < 32767:
                crs_epsg = f"EPSG:{val}"
                break

    raster_type = geokeys.get(1025, (0, 0, 1))[2]  # 1 = PixelIsArea (угол), 2 = PixelIsPoint (центр)

    trans = tags.get(34264)  # ModelTransformationTag (4x4 row-major)
    if trans is not None and len(trans) >= 16:
        try:
            m = [float(v) for v in trans]
            a, b, c = m[0], m[1], m[3]
            d, e, f = m[4], m[5], m[7]
            if raster_type == 2:
                c -= 0.5 * a + 0.5 * b
                f -= 0.5 * d + 0.5 * e
            return (a, d, b, e, c, f), crs_epsg
        except Exception:
            pass

    scale = tags.get(33550)     # ModelPixelScaleTag (ScaleX, ScaleY, ScaleZ)
    tiepoint = tags.get(33922)  # ModelTiepointTag (I, J, K, X, Y, Z, ...)
    if scale is not None and tiepoint is not None and len(scale) >= 2 and len(tiepoint) >= 6:
        try:
            sx, sy = float(scale[0]), float(scale[1])
            px, py = float(tiepoint[0]), float(tiepoint[1])
            mx, my = float(tiepoint[3]), float(tiepoint[4])
            if sx != 0.0 and sy != 0.0:
                a, d, b, e = sx, 0.0, 0.0, -sy
                c = mx - px * sx
                f = my + py * sy
                if raster_type == 2:
                    c -= 0.5 * a
                    f -= 0.5 * e
                return (a, d, b, e, c, f), crs_epsg
        except Exception:
            pass

    return None, crs_epsg


def _resolve_crs_object(crs_spec: Any) -> Optional["CRS"]:
    if CRS is None or crs_spec is None:
        return None
    if isinstance(crs_spec, CRS):
        return crs_spec
    s = str(crs_spec).strip()
    if not s:
        return None
    try:
        return CRS.from_user_input(s)
    except Exception:
        return None


def _crs_short_label(crs_obj: "CRS") -> str:
    try:
        auth = crs_obj.to_authority()
        if auth:
            return f"{auth[0]}:{auth[1]}"
    except Exception:
        pass
    name = getattr(crs_obj, "name", "") or str(crs_obj)
    return str(name)[:48]


def _within_wgs84_range(xs: Sequence[float], ys: Sequence[float]) -> bool:
    return all(-180.5 <= x <= 180.5 for x in xs) and all(-90.5 <= y <= 90.5 for y in ys)


def read_raster_georef(
    path: Path,
    fallback_crs: Any = None,
    explicit_crs: Any = None,
) -> Dict[str, Any]:
    """
    Читает геопривязку растрового файла (.tif/.tiff или изображения с world-файлом)
    и возвращает границы и 4 угла (TL, TR, BR, BL) в WGS84 (EPSG:4326).
    """
    if CRS is None or Transformer is None:
        raise RuntimeError("Модуль pyproj не установлен; перепроецирование растров недоступно.")

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Файл растровой подложки не найден: {p}")

    old_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = None
    affine: Optional[Tuple[float, float, float, float, float, float]] = None
    tiff_crs_str: Optional[str] = None
    width = 0
    height = 0
    try:
        with Image.open(p) as img:
            width, height = img.size
            if p.suffix.lower() in TIFF_EXTENSIONS:
                affine, tiff_crs_str = _read_geotiff_affine_and_crs(img)
    finally:
        Image.MAX_IMAGE_PIXELS = old_limit

    if width <= 0 or height <= 0:
        raise ValueError(f"Некорректные размеры растра {width}×{height}: {p.name}")

    if affine is None:
        wf = find_world_file(p)
        if wf is not None:
            affine = _read_world_file(wf)

    aux_affine, aux_srs = _read_aux_xml(p)
    if affine is None and aux_affine is not None:
        affine = aux_affine

    if affine is None:
        raise ValueError(
            f"У файла «{p.name}» не найдена геопривязка (GeoTIFF-теги или world-файл .tfw/.pgw/.jgw/.wld)."
        )

    a, d, b, e, c, f = affine
    raw_corners = [
        (c, f),                                             # TL (0, 0)
        (a * width + c, d * width + f),                     # TR (W, 0)
        (a * width + b * height + c, d * width + e * height + f),  # BR (W, H)
        (b * height + c, e * height + f),                   # BL (0, H)
    ]
    xs = [pt[0] for pt in raw_corners]
    ys = [pt[1] for pt in raw_corners]
    raw_bounds = (min(ys), max(ys), min(xs), max(xs))

    # Выбор системы координат в порядке приоритета
    src_crs = _resolve_crs_object(explicit_crs)
    if src_crs is None and tiff_crs_str:
        src_crs = _resolve_crs_object(tiff_crs_str)
    if src_crs is None:
        prj_path = find_prj_file(p)
        if prj_path is not None:
            try:
                src_crs = CRS.from_wkt(prj_path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                src_crs = None
    if src_crs is None and aux_srs:
        src_crs = _resolve_crs_object(aux_srs)
    if src_crs is None:
        fb_crs = _resolve_crs_object(fallback_crs)
        looks_wgs = _within_wgs84_range(xs, ys)
        if fb_crs is not None:
            if fb_crs.is_geographic and looks_wgs:
                src_crs = fb_crs
            elif not fb_crs.is_geographic and not looks_wgs:
                src_crs = fb_crs
        if src_crs is None and looks_wgs:
            src_crs = CRS.from_epsg(4326)

    if src_crs is None:
        raise MissingCrsError(
            f"Для растра «{p.name}» не определена система координат (EPSG/PRJ). Укажите её вручную.",
            bounds_raw=raw_bounds,
        )

    transformer = Transformer.from_crs(src_crs, "EPSG:4326", always_xy=True)
    wgs_corners: List[Tuple[float, float]] = []
    for rx, ry in raw_corners:
        lon, lat = transformer.transform(rx, ry)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError(f"Не удалось перепроецировать координаты растра «{p.name}».")
        if abs(lat) > 90.0 or abs(lon) > 180.0:
            raise ValueError(
                f"Координаты после перепроецирования ({lat:.4f}, {lon:.4f}) выходят за пределы WGS84. "
                f"Проверьте выбранную систему координат ({_crs_short_label(src_crs)})."
            )
        wgs_corners.append((float(lat), float(lon)))

    lats = [pt[0] for pt in wgs_corners]
    lons = [pt[1] for pt in wgs_corners]
    rotated = abs(b) > 1e-9 or abs(d) > 1e-9
    return {
        "bounds_wgs84": (min(lats), max(lats), min(lons), max(lons)),
        "corners_wgs84": wgs_corners,
        "crs_label": _crs_short_label(src_crs),
        "width": int(width),
        "height": int(height),
        "rotated": rotated,
    }


def _select_best_tiff_frame(img: Image.Image, target_dim: int) -> None:
    """Если TIFF многостраничный (пирамида обзоров), переходит к оптимальному по размеру кадру."""
    n_frames = getattr(img, "n_frames", 1)
    if n_frames <= 1:
        return
    base_w, base_h = img.size
    if base_w <= 0 or base_h <= 0:
        return
    base_ratio = base_w / float(base_h)
    best_idx = 0
    best_max = max(base_w, base_h)
    for idx in range(n_frames):
        try:
            img.seek(idx)
            fw, fh = img.size
        except Exception:
            continue
        if fw <= 0 or fh <= 0:
            continue
        ratio = fw / float(fh)
        if abs(ratio - base_ratio) > max(0.02, 0.03 * base_ratio):
            continue
        fmax = max(fw, fh)
        if fmax >= target_dim // 2 and fmax < best_max:
            best_max = fmax
            best_idx = idx
    try:
        img.seek(best_idx)
    except Exception:
        img.seek(0)


def _pil_to_qpixmap(img: Image.Image, max_dim: int) -> QtGui.QPixmap:
    """Преобразует изображение PIL (включая 16-бит и float TIFF) в QPixmap с ограничением размера."""
    mode = img.mode
    if mode in ("I;16", "I;16L", "I;16B", "I", "F"):
        arr = np.asarray(img, dtype=np.float32)
        finite_mask = np.isfinite(arr)
        if np.any(finite_mask):
            vals = arr[finite_mask]
            lo, hi = np.percentile(vals, [1.0, 99.0])
            if hi <= lo:
                hi = lo + 1.0
            norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
            u8 = (norm * 255.0).astype(np.uint8)
        else:
            u8 = np.zeros(arr.shape[:2], dtype=np.uint8)
        work = Image.fromarray(u8, mode="L").convert("RGB")
    elif mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in img.info):
        work = img.convert("RGBA")
    else:
        work = img.convert("RGB")

    if max(work.size) > max_dim:
        work.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    if work.mode == "RGBA":
        arr = np.ascontiguousarray(np.asarray(work, dtype=np.uint8))
        h, w, _ = arr.shape
        qimg = QtGui.QImage(arr.data, w, h, w * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
    else:
        arr = np.ascontiguousarray(np.asarray(work, dtype=np.uint8))
        h, w, _ = arr.shape
        qimg = QtGui.QImage(arr.data, w, h, w * 3, QtGui.QImage.Format.Format_RGB888).copy()
    return QtGui.QPixmap.fromImage(qimg)


def load_raster_pixmap(path: Path, max_dim: int = 3072) -> QtGui.QPixmap:
    """Безопасно загружает растровую подложку в QPixmap с защитой от нехватки памяти."""
    p = Path(path)
    old_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = None
    try:
        try:
            with Image.open(p) as img:
                if p.suffix.lower() in TIFF_EXTENSIONS:
                    _select_best_tiff_frame(img, max_dim)
                w, h = img.size
                if w * h > MAX_RASTER_PIXELS_SAFE:
                    raise ValueError(
                        f"Растр «{p.name}» слишком велик ({w}×{h}) и не содержит уменьшенных обзорных уровней."
                    )
                if p.suffix.lower() in (".jpg", ".jpeg") and max(w, h) > max_dim:
                    try:
                        img.draft("RGB", (max_dim, max_dim))
                    except Exception:
                        pass
                return _pil_to_qpixmap(img, max_dim=max_dim)
        except ValueError:
            raise
        except Exception as pil_err:
            if cv2 is None:
                raise ValueError(f"Не удалось декодировать растр «{p.name}»: {pil_err}") from pil_err
            raw_bytes = np.fromfile(str(p), dtype=np.uint8)
            mat = cv2.imdecode(raw_bytes, cv2.IMREAD_UNCHANGED)
            if mat is None or mat.size == 0:
                raise ValueError(f"Не удалось открыть растр «{p.name}»: {pil_err}") from pil_err
            if mat.dtype == np.uint16:
                mat = (mat >> 8).astype(np.uint8)
            elif mat.dtype != np.uint8:
                mat_f = mat.astype(np.float32)
                finite = np.isfinite(mat_f)
                if np.any(finite):
                    vmin = float(np.min(mat_f[finite]))
                    vmax = float(np.max(mat_f[finite]))
                    if vmax > vmin:
                        mat_f = np.where(finite, (mat_f - vmin) * (255.0 / (vmax - vmin)), 0.0)
                    else:
                        mat_f = np.zeros_like(mat_f)
                else:
                    mat_f = np.zeros_like(mat_f)
                mat = np.clip(mat_f, 0, 255).astype(np.uint8)
            if mat.ndim == 2:
                rgb = cv2.cvtColor(mat, cv2.COLOR_GRAY2RGB)
                pil_fallback = Image.fromarray(rgb, mode="RGB")
            elif mat.shape[2] == 4:
                rgba = cv2.cvtColor(mat, cv2.COLOR_BGRA2RGBA)
                pil_fallback = Image.fromarray(rgba, mode="RGBA")
            else:
                rgb = cv2.cvtColor(mat[:, :, :3], cv2.COLOR_BGR2RGB)
                pil_fallback = Image.fromarray(rgb, mode="RGB")
            return _pil_to_qpixmap(pil_fallback, max_dim=max_dim)
    finally:
        Image.MAX_IMAGE_PIXELS = old_limit


def _tile_bounds_wgs84(z: int, x: int, y_xyz: int) -> Tuple[float, float, float, float]:
    """Возвращает (min_lat, max_lat, min_lon, max_lon) для одного фрагмента Web Mercator."""
    n = float(1 << int(z))
    min_lon = x / n * 360.0 - 180.0
    max_lon = (x + 1) / n * 360.0 - 180.0
    lat_top = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y_xyz / n))))
    lat_bot = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y_xyz + 1) / n))))
    return (
        max(-MAX_LAT_MERC, min(MAX_LAT_MERC, lat_bot)),
        max(-MAX_LAT_MERC, min(MAX_LAT_MERC, lat_top)),
        min_lon,
        max_lon,
    )


class MbtilesReader:
    """Потокобезопасное чтение автономных картографических баз MBTiles (.mbtiles) через SQLite."""

    MAX_PIXMAP_CACHE = 128
    MAX_MISSING_CACHE = 512

    def __init__(self, path: Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(f"Файл MBTiles не найден: {self.path}")

        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            try:
                self._conn.execute("PRAGMA query_only = ON;")
            except sqlite3.DatabaseError:
                pass

            cur = self._conn.cursor()
            has_tiles = cur.execute(
                "SELECT name FROM sqlite_master WHERE name='tiles' AND type IN ('table', 'view')"
            ).fetchone()
            if not has_tiles:
                raise ValueError(f"В файле «{self.path.name}» отсутствует таблица или представление tiles.")

            self.metadata: Dict[str, str] = {}
            has_meta = cur.execute(
                "SELECT name FROM sqlite_master WHERE name='metadata' AND type IN ('table', 'view')"
            ).fetchone()
            if has_meta:
                for k, v in cur.execute("SELECT name, value FROM metadata"):
                    if k is not None and v is not None:
                        self.metadata[str(k).lower()] = str(v)

            self.name: str = self.metadata.get("name") or self.path.stem
            self.format: str = self.metadata.get("format", "").lower()
            if self.format in ("pbf", "mvt"):
                raise ValueError(
                    f"Файл «{self.path.name}» содержит векторные тайлы ({self.format}). Поддерживаются только растровые MBTiles (PNG/JPEG/WebP)."
                )

            z_row = cur.execute("SELECT MIN(zoom_level), MAX(zoom_level) FROM tiles").fetchone()
            db_min_z = int(z_row[0]) if z_row and z_row[0] is not None else 0
            db_max_z = int(z_row[1]) if z_row and z_row[1] is not None else 18

            self.min_zoom = max(0, int(safe_float(self.metadata.get("minzoom", db_min_z), db_min_z)))
            self.max_zoom = max(self.min_zoom, min(22, int(safe_float(self.metadata.get("maxzoom", db_max_z), db_max_z))))
        except Exception:
            self.close()
            raise

        self.bounds_wgs84: Optional[Tuple[float, float, float, float]] = None
        raw_bounds = self.metadata.get("bounds", "")
        if raw_bounds:
            parts = [safe_float(p, math.nan) for p in raw_bounds.split(",")]
            if len(parts) == 4 and all(math.isfinite(v) for v in parts):
                # В спецификации MBTiles порядок: west(min_lon), south(min_lat), east(max_lon), north(max_lat)
                west, south, east, north = parts
                self.bounds_wgs84 = (south, north, west, east)

        if self.bounds_wgs84 is None and z_row and z_row[0] is not None:
            row_b = cur.execute(
                "SELECT MIN(tile_column), MAX(tile_column), MIN(tile_row), MAX(tile_row) "
                "FROM tiles WHERE zoom_level = ?",
                (db_min_z,),
            ).fetchone()
            if row_b and all(v is not None for v in row_b):
                min_x, max_x, min_tms_y, max_tms_y = (int(v) for v in row_b)
                n_z = 1 << db_min_z
                y_top = (n_z - 1) - max_tms_y
                y_bot = (n_z - 1) - min_tms_y
                b_tl = _tile_bounds_wgs84(db_min_z, min_x, y_top)
                b_br = _tile_bounds_wgs84(db_min_z, max_x, y_bot)
                self.bounds_wgs84 = (b_br[0], b_tl[1], b_tl[2], b_br[3])

        self._pixmap_cache: "OrderedDict[Tuple[int, int, int], QtGui.QPixmap]" = OrderedDict()
        self._missing_cache: "OrderedDict[Tuple[int, int, int], bool]" = OrderedDict()

    def get_tile(self, z: int, x: int, y_xyz: int) -> Optional[QtGui.QPixmap]:
        if self._conn is None:
            return None
        key = (int(z), int(x), int(y_xyz))
        if key in self._pixmap_cache:
            self._pixmap_cache.move_to_end(key)
            return self._pixmap_cache[key]
        if key in self._missing_cache:
            self._missing_cache.move_to_end(key)
            return None

        tms_y = (1 << int(z)) - 1 - int(y_xyz)
        try:
            row = self._conn.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=? LIMIT 1",
                (int(z), int(x), int(tms_y)),
            ).fetchone()
        except sqlite3.DatabaseError:
            row = None

        if not row or not row[0]:
            self._missing_cache[key] = True
            self._missing_cache.move_to_end(key)
            while len(self._missing_cache) > self.MAX_MISSING_CACHE:
                self._missing_cache.popitem(last=False)
            return None

        pm = QtGui.QPixmap()
        if not pm.loadFromData(bytes(row[0])):
            self._missing_cache[key] = True
            return None

        self._pixmap_cache[key] = pm
        self._pixmap_cache.move_to_end(key)
        while len(self._pixmap_cache) > self.MAX_PIXMAP_CACHE:
            self._pixmap_cache.popitem(last=False)
        return pm

    def close(self) -> None:
        if getattr(self, "_conn", None) is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if hasattr(self, "_pixmap_cache"):
            self._pixmap_cache.clear()
        if hasattr(self, "_missing_cache"):
            self._missing_cache.clear()


def build_entry_from_raster(
    file_path: Path,
    fallback_crs: Any = None,
    explicit_crs: Any = None,
    from_project: bool = False,
    entry_id: Optional[str] = None,
) -> CustomBasemapEntry:
    """Создаёт описание пользовательской растровой подложки по файлу с геопривязкой."""
    p = Path(file_path)
    geo = read_raster_georef(p, fallback_crs=fallback_crs, explicit_crs=explicit_crs)
    raw_id = entry_id or f"rst_{hashlib.sha1(str(p.resolve()).lower().encode('utf-8')).hexdigest()[:10]}"
    return CustomBasemapEntry(
        id=sanitize_provider_id(raw_id),
        kind="raster",
        title=p.stem,
        source=str(p),
        enabled=True,
        opacity=0.85,
        bounds_wgs84=geo["bounds_wgs84"],
        corners_wgs84=geo["corners_wgs84"],
        crs_label=geo["crs_label"],
        size_label=f"{geo['width']}×{geo['height']}",
        from_project=from_project,
    )


def build_entry_from_mbtiles(
    file_path: Path,
    from_project: bool = False,
    entry_id: Optional[str] = None,
) -> CustomBasemapEntry:
    """Читает метаданные MBTiles и создаёт запись пользовательской подложки."""
    p = Path(file_path)
    reader = MbtilesReader(p)
    try:
        raw_id = entry_id or f"mb_{hashlib.sha1(str(p.resolve()).lower().encode('utf-8')).hexdigest()[:10]}"
        return CustomBasemapEntry(
            id=sanitize_provider_id(raw_id),
            kind="mbtiles",
            title=reader.name or p.stem,
            source=str(p),
            enabled=True,
            opacity=0.90,
            bounds_wgs84=reader.bounds_wgs84,
            min_zoom=reader.min_zoom,
            max_zoom=reader.max_zoom,
            tms_y=True,
            crs_label="EPSG:3857 (MBTiles)",
            size_label=f"z{reader.min_zoom}–{reader.max_zoom}",
            from_project=from_project,
        )
    finally:
        reader.close()


def discover_project_basemaps(
    project_dir: Optional[Path],
    fallback_crs: Any = None,
) -> List[CustomBasemapEntry]:
    """Автоматически находит готовые подложки в подпапках проекта (basemaps, maps, ortho, подложки)."""
    if project_dir is None:
        return []
    p_dir = Path(project_dir)
    if not p_dir.is_dir():
        return []

    found: List[CustomBasemapEntry] = []
    seen_resolved = set()
    for sub_name in PROJECT_BASEMAP_DIRS:
        sub_dir = p_dir / sub_name
        if not sub_dir.is_dir():
            continue
        for item in sorted(sub_dir.iterdir(), key=lambda x: x.name.lower()):
            if not item.is_file():
                continue
            try:
                res_key = str(item.resolve()).lower()
            except OSError:
                res_key = str(item).lower()
            if res_key in seen_resolved:
                continue
            ext = item.suffix.lower()
            rel = f"{sub_name}/{item.name}"
            pid = "proj_" + hashlib.sha1(rel.lower().encode("utf-8")).hexdigest()[:10]
            try:
                if ext == ".mbtiles":
                    found.append(build_entry_from_mbtiles(item, from_project=True, entry_id=pid))
                    seen_resolved.add(res_key)
                elif ext in TIFF_EXTENSIONS:
                    found.append(
                        build_entry_from_raster(
                            item, fallback_crs=fallback_crs, from_project=True, entry_id=pid
                        )
                    )
                    seen_resolved.add(res_key)
                elif ext in RASTER_EXTENSIONS and find_world_file(item) is not None:
                    found.append(
                        build_entry_from_raster(
                            item, fallback_crs=fallback_crs, from_project=True, entry_id=pid
                        )
                    )
                    seen_resolved.add(res_key)
            except Exception:
                continue
    return found


def load_external_gpkg_points(
    file_path: Path,
    valid_classes: Sequence[str],
) -> List[Dict[str, Any]]:
    """Загружает точки из произвольного GeoPackage (.gpkg) со всеми атрибутами, включая диаметр и высоту."""
    if gpd is None:
        raise RuntimeError("Модуль GeoPandas не установлен.")
    p = Path(file_path)
    gdf = gpd.read_file(p)
    if gdf.empty or "geometry" not in gdf.columns:
        return []
    if gdf.crs is not None and str(gdf.crs).upper() not in ("EPSG:4326", "WGS84", "OGC:CRS84"):
        gdf = gdf.to_crs("EPSG:4326")

    valid_cls = {str(c).lower() for c in valid_classes}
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
            fn = clean_str(row.get("FileName", ""))
            cls_c = fn.split("_", 1)[0].lower() if "_" in fn else "t"
            pts.append({
                "row_idx": -1,
                "lat": lat,
                "lon": lon,
                "filename": fn or p.stem,
                "class_code": cls_c if cls_c in valid_cls else "t",
                "life_form": clean_str(row.get("LifeForm", "")),
                "species": clean_str(row.get("Species", "")),
                "status": clean_str(row.get("Status", "")),
                "diam_cm": max(0.0, safe_float(row.get("Diam_cm", 0.0), 0.0)),
                "height_m": max(0.0, safe_float(row.get("Height_m", 0.0), 0.0)),
            })
    return pts
