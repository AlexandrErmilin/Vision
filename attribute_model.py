import os
import re
import copy
import json
import time
import uuid
import shutil
import warnings
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from collections import OrderedDict
import numpy as np
import pandas as pd

from PyQt6 import QtCore, QtGui

try:
    import geopandas as gpd
except ImportError:
    gpd = None

try:
    import openpyxl
except ImportError:
    openpyxl = None


MAX_MASK_CACHE = 32
MAX_MASK_CACHE_BYTES = 128 * 1024 * 1024


DEFAULT_COLUMNS = [
    'FileName',
    'LifeForm',
    'Species',
    'Diam_cm',
    'Height_m',
    'Crown_Area_m2',
    'Status',
    'Habitus',
    'Crown_Defects',
    'Stem_Defects',
    'Comment',
    'X',
    'Y',
    'Lat',
    'Lon',
    'photos'
]

NUMERIC_STANDARD_COLUMNS = (
    'Diam_cm',
    'Height_m',
    'Crown_Area_m2',
    'X',
    'Y',
    'Lat',
    'Lon',
)

COLUMN_HEADERS_RU = {
    'FileName': 'Имя файла',
    'LifeForm': 'Жизненная форма',
    'Species': 'Порода',
    'Diam_cm': 'Диаметр (см)',
    'Height_m': 'Высота (м)',
    'Crown_Area_m2': 'Крона (м²)',
    'Slant_Angle_deg': 'Угол наклона (°)',
    'Point_Quantity': 'Точек (лучш.)',
    'Point_Quantity_Plus2cm': 'Точек (+2 см)',
    'Point_Quantity_Plus4cm': 'Точек (+4 см)',
    'Status': 'Состояние',
    'Habitus': 'Габитус',
    'Crown_Defects': 'Дефекты кроны',
    'Stem_Defects': 'Дефекты ствола',
    'Comment': 'Примечание',
    'X': 'X',
    'Y': 'Y',
    'Lat': 'Широта',
    'Lon': 'Долгота',
    'photos': 'Фотографии'
}

SERVICE_DIR_NAME = "Services"
SERVICE_RING_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "key": "best",
        "subdir": "01_Best_Ring",
        "suffix": "best",
        "label": "Лучшая",
        "color_rgb": (0, 255, 0),
        "col_name": "Point_Quantity",
    },
    {
        "key": "plus2cm",
        "subdir": "02_Ring_Plus2cm",
        "suffix": "plus2cm",
        "label": "+2 см",
        "color_rgb": (255, 215, 0),
        "col_name": "Point_Quantity_Plus2cm",
    },
    {
        "key": "plus4cm",
        "subdir": "03_Ring_Plus4cm",
        "suffix": "plus4cm",
        "label": "+4 см",
        "color_rgb": (255, 50, 50),
        "col_name": "Point_Quantity_Plus4cm",
    },
)
_SERVICE_RING_BY_KEY: Dict[str, Dict[str, Any]] = {s["key"]: s for s in SERVICE_RING_SPECS}
_SERVICE_RING_BY_SUBDIR: Dict[str, Dict[str, Any]] = {s["subdir"].lower(): s for s in SERVICE_RING_SPECS}
_SERVICE_RING_SUFFIX_RE = re.compile(r"^(.+?)_(best|plus2cm|plus4cm)$", re.IGNORECASE)

CLASS_CONFIG = {
    't': {'name': 'Дерево', 'folder': 't', 'prefix': 't', 'label': '🌳 Дерево (папка t/)'},
    'b': {'name': 'Кустарник', 'folder': 'b', 'prefix': 'b', 'label': '🌿 Кустарник (папка b/)'},
    'a': {'name': 'Антропоген', 'folder': 'a', 'prefix': 'a', 'label': '🏛 Антропоген (папка a/)'},
    'g': {'name': 'Газон', 'folder': 'g', 'prefix': 'g', 'label': '🌱 Газон / Прочее (папка g/)'},
    'f': {'name': 'Цветник', 'folder': 'f', 'prefix': 'f', 'label': '🌸 Цветник (папка f/)'},
    'm': {'name': 'Растительный массив', 'folder': 'm', 'prefix': 'm', 'label': '🌲 Растительный массив (папка m/)'},
    'h': {'name': 'Живая изгородь', 'folder': 'h', 'prefix': 'h', 'label': '🎋 Живая изгородь (папка h/)'},
    'v': {'name': 'Вертикальное озеленение', 'folder': 'v', 'prefix': 'v', 'label': '🍃 Вертикальное озеленение (папка v/)'},
    'p': {'name': 'Часть', 'folder': 'p', 'prefix': 'p', 'label': '🧩 Часть (папка p/)'},
}

LIFEFORM_TO_CLASS = {
    'дерево': 't',
    'деревья': 't',
    'кустарник': 'b',
    'куст': 'b',
    'кустарники': 'b',
    'антропоген': 'a',
    'антропогенный': 'a',
    'строение': 'a',
    'сооружение': 'a',
    'здание': 'a',
    'маф': 'a',
    'столб': 'a',
    'газон': 'g',
    'поросль': 'g',
    'прочее': 'g',
    'цветник': 'f',
    'цветники': 'f',
    'растительный массив': 'm',
    'массив': 'm',
    'живая изгородь': 'h',
    'изгородь': 'h',
    'вертикальное озеленение': 'v',
    'часть дерева': 'p',
    'часть': 'p',
    'фрагмент': 'p',
}


def detect_class_from_string(val: str) -> Optional[str]:
    """Определяет код класса по строке жизненной формы (на русском)."""
    s = str(val or '').strip().lower()
    for k in sorted(LIFEFORM_TO_CLASS.keys(), key=len, reverse=True):
        if k in s:
            return LIFEFORM_TO_CLASS[k]
    return None


def detect_class_from_filename(fn: str, default: Optional[str] = 't') -> Optional[str]:
    """Извлекает префикс класса из имени файла или пути (t_0001 -> t, b_0002 -> b, a_0003 -> a)."""
    p = Path(fn)
    stem = p.stem.lower()
    m = re.match(r'^([a-zA-Z]+)[_-]?\d*', stem)
    if m:
        pfx = m.group(1).lower()
        if pfx in CLASS_CONFIG:
            return pfx
        if pfx.startswith('tree'):
            return 't'
        if pfx.startswith('bush'):
            return 'b'
        if pfx.startswith(('anthro', 'antrop')):
            return 'a'
        if pfx.startswith('part'):
            return 'p'
    for part in reversed(p.parts[:-1]):
        part_lower = part.lower()
        if part_lower in CLASS_CONFIG:
            return part_lower
        if part_lower.startswith('tree'):
            return 't'
        if part_lower.startswith('bush'):
            return 'b'
        if part_lower.startswith(('anthro', 'antrop')):
            return 'a'
        if part_lower.startswith('part'):
            return 'p'
    return default


def get_lifeform_name_for_filename(fn: str) -> str:
    """Возвращает русское наименование жизненной формы по имени файла (.las/.laz)."""
    cls_code = detect_class_from_filename(fn) or 't'
    return CLASS_CONFIG.get(cls_code, CLASS_CONFIG['t'])['name']


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Безопасно преобразует значение (включая NaN, None, запятую) к конечному float."""
    if val is None or pd.isna(val):
        return default
    try:
        res = float(str(val).replace(',', '.').strip())
        return res if np.isfinite(res) else default
    except (ValueError, TypeError):
        return default


def merge_las_files(las_paths: List[Path], out_path: Path) -> int:
    """
    Объединяет несколько облаков точек (.las / .laz) в один файл с сохранением
    мировых координат, цвета RGB, интенсивности и дополнительных полей заголовка
    (включая пользовательские атрибуты вроде treeID). Возвращает число точек.
    """
    import laspy

    paths = [Path(p) for p in (las_paths or [])]
    if len(paths) < 2:
        raise ValueError("Для объединения необходимо минимум два файла облаков точек.")
    for p in paths:
        if not p.is_file():
            raise FileNotFoundError(f"Файл облака точек не найден: {p}")

    clouds = [laspy.read(str(p)) for p in paths]
    counts = [len(c.x) for c in clouds]
    total_n = int(sum(counts))
    if total_n <= 0:
        raise ValueError("Выбранные облака точек не содержат ни одной точки.")

    xs_parts = [np.asarray(c.x, dtype=np.float64) for c in clouds if len(c.x) > 0]
    ys_parts = [np.asarray(c.y, dtype=np.float64) for c in clouds if len(c.x) > 0]
    zs_parts = [np.asarray(c.z, dtype=np.float64) for c in clouds if len(c.x) > 0]
    all_x = np.concatenate(xs_parts)
    all_y = np.concatenate(ys_parts)
    all_z = np.concatenate(zs_parts)

    out_header = clouds[0].header.copy()
    out_header.point_count = 0
    try:
        out_header.number_of_points_by_return[:] = 0
    except Exception:
        pass

    base_offsets = np.asarray(clouds[0].header.offsets, dtype=np.float64)
    base_scales = np.asarray(clouds[0].header.scales, dtype=np.float64)
    base_scales = np.where(base_scales > 0.0, base_scales, 0.001)

    same_transform = all(
        np.allclose(np.asarray(c.header.offsets, dtype=np.float64), base_offsets, atol=1e-12, rtol=0.0)
        and np.allclose(np.asarray(c.header.scales, dtype=np.float64), base_scales, atol=1e-12, rtol=0.0)
        for c in clouds[1:]
    )

    mins_xyz = np.array([float(np.min(all_x)), float(np.min(all_y)), float(np.min(all_z))], dtype=np.float64)
    maxs_xyz = np.array([float(np.max(all_x)), float(np.max(all_y)), float(np.max(all_z))], dtype=np.float64)

    fits_base = False
    if same_transform:
        fits_base = all(
            max(abs(mins_xyz[ax] - base_offsets[ax]), abs(maxs_xyz[ax] - base_offsets[ax])) / base_scales[ax] < 1.9e9
            for ax in range(3)
        )

    if fits_base:
        out_header.offsets = base_offsets
        out_header.scales = base_scales
    else:
        scales_list = []
        for c in clouds:
            sc = np.asarray(c.header.scales, dtype=np.float64)
            scales_list.append(np.where(sc > 0.0, sc, 0.001))
        chosen_scales = np.minimum.reduce(scales_list)
        spans = np.maximum(0.0, maxs_xyz - mins_xyz)
        for ax in range(3):
            if spans[ax] / chosen_scales[ax] > 1.9e9:
                chosen_scales[ax] = spans[ax] / 1.0e9
        out_header.offsets = mins_xyz
        out_header.scales = chosen_scales

    out_las = laspy.LasData(out_header)
    out_las.points = laspy.ScaleAwarePointRecord.zeros(total_n, header=out_header)
    out_las.x = all_x
    out_las.y = all_y
    out_las.z = all_z

    out_dims = list(out_las.point_format.dimension_names)
    for dn in out_dims:
        if dn in ("X", "Y", "Z"):
            continue
        cursor = 0
        for c, n_c in zip(clouds, counts):
            if n_c <= 0:
                continue
            if dn in c.point_format.dimension_names:
                try:
                    out_las[dn][cursor : cursor + n_c] = c[dn]
                except Exception:
                    try:
                        out_las[dn][cursor : cursor + n_c] = np.asarray(c[dn])
                    except Exception:
                        pass
            cursor += n_c

    out_las.update_header()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    out_las.write(str(out_path))
    return total_n


class TreeTableModel(QtCore.QAbstractTableModel):
    """
    Табличная модель Qt для синхронизации и быстрого редактирования атрибутов
    деревьев с автоматическим отслеживанием изменений и валидацией типов данных.
    Гарантирует точную привязку данных к именам колонок независимо от их порядка в файле.
    """
    data_changed_signal = QtCore.pyqtSignal()
    cell_edited = QtCore.pyqtSignal(int, str, object)

    def __init__(self, df: pd.DataFrame, parent=None):
        super().__init__(parent)
        self._columns = [c for c in DEFAULT_COLUMNS if c in df.columns] + [
            c for c in df.columns if c not in DEFAULT_COLUMNS and c != 'geometry'
        ]
        self._df = df[self._columns].copy()
        self._geometry = df['geometry'].copy() if 'geometry' in df.columns else None
        self.is_dirty = False
        self.is_dark_theme = True
        self._row_style_cache: Dict[int, Tuple[QtGui.QColor, Optional[QtGui.QColor]]] = {}

    def set_dark_theme(self, is_dark: bool):
        """Переключает цветовую схему таблицы (светлая/тёмная) и обновляет отображение."""
        self.is_dark_theme = is_dark
        self._row_style_cache.clear()
        if len(self._df) > 0 and len(self._columns) > 0:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._df) - 1, len(self._columns) - 1)
            self.dataChanged.emit(top_left, bottom_right, [QtCore.Qt.ItemDataRole.ForegroundRole, QtCore.Qt.ItemDataRole.BackgroundRole])

    def rowCount(self, parent=QtCore.QModelIndex()) -> int:
        return len(self._df)

    def columnCount(self, parent=QtCore.QModelIndex()) -> int:
        return len(self._columns)

    def data(self, index: QtCore.QModelIndex, role=QtCore.Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None

        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._df) or col < 0 or col >= len(self._columns):
            return None

        col_name = self._columns[col]
        row_idx = self._df.index[row]
        val = self._df.at[row_idx, col_name] if col_name in self._df.columns else None

        if role == QtCore.Qt.ItemDataRole.EditRole:
            if col_name in ['Diam_cm', 'Height_m', 'Crown_Area_m2', 'X', 'Y', 'Lat', 'Lon']:
                try:
                    return float(val) if not pd.isna(val) and val is not None else 0.0
                except (ValueError, TypeError):
                    return 0.0
            if col_name == 'Status':
                if pd.isna(val) or val is None or not str(val).strip() or str(val).strip().lower() in ['nan', 'none']:
                    return "Хорошее"
            if col_name == 'LifeForm':
                s_lf = str(val or '').strip()
                if not s_lf or s_lf.lower() in ['nan', 'none'] or '\ufffd' in s_lf or '?' in s_lf or not any('\u0400' <= ch <= '\u04FF' for ch in s_lf):
                    fn = str(self._df.at[row_idx, 'FileName'] if 'FileName' in self._df.columns else '').lower()
                    return get_lifeform_name_for_filename(fn)
            if pd.isna(val) or val is None:
                return ""
            return str(val)

        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            if col_name == 'Status':
                if pd.isna(val) or val is None or not str(val).strip() or str(val).strip().lower() in ['nan', 'none']:
                    return "Хорошее"
            if col_name == 'LifeForm':
                s_lf = str(val or '').strip()
                if not s_lf or s_lf.lower() in ['nan', 'none'] or '\ufffd' in s_lf or '?' in s_lf or not any('\u0400' <= ch <= '\u04FF' for ch in s_lf):
                    fn = str(self._df.at[row_idx, 'FileName'] if 'FileName' in self._df.columns else '').lower()
                    return get_lifeform_name_for_filename(fn)

            if pd.isna(val) or val is None:
                return ""
            if isinstance(val, (float, np.floating)):
                if col_name in ['Diam_cm', 'Height_m', 'Crown_Area_m2']:
                    return f"{val:.1f}"
                if col_name in ['Lat', 'Lon']:
                    return f"{val:.6f}"
                if col_name in ['X', 'Y']:
                    return f"{val:.3f}"
            return str(val)

        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole:
            if col_name in ['Diam_cm', 'Height_m', 'Crown_Area_m2', 'X', 'Y', 'Lat', 'Lon']:
                return QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter
            return QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter

        if role in (QtCore.Qt.ItemDataRole.ForegroundRole, QtCore.Qt.ItemDataRole.BackgroundRole):
            cached_style = self._row_style_cache.get(row)
            if cached_style is None:
                raw_status = self._df.at[row_idx, 'Status'] if 'Status' in self._df.columns else ''
                status_str = str(raw_status).strip() if not pd.isna(raw_status) and raw_status is not None else ''
                if not status_str or status_str.lower() in ['nan', 'none']:
                    status_str = 'Хорошее'
                status_val = status_str.lower()

                if 'хор' in status_val:
                    fg = QtGui.QColor('#2b9348' if not self.is_dark_theme else '#74c69d')
                elif 'удовл' in status_val:
                    fg = QtGui.QColor('#d48b00' if not self.is_dark_theme else '#ffd166')
                elif 'неуд' in status_val:
                    fg = QtGui.QColor('#e76f51' if not self.is_dark_theme else '#f4a261')
                elif 'авар' in status_val or 'сухостой' in status_val:
                    fg = QtGui.QColor('#d90429' if not self.is_dark_theme else '#ff6b6b')
                else:
                    fg = QtGui.QColor('#212529' if not self.is_dark_theme else '#e0e1dd')

                if 'авар' in status_val or 'сухостой' in status_val:
                    bg = QtGui.QColor(255, 200, 200, 110) if not self.is_dark_theme else QtGui.QColor(90, 30, 30, 80)
                else:
                    bg = None

                cached_style = (fg, bg)
                self._row_style_cache[row] = cached_style

            fg_status, bg_alert = cached_style

            if role == QtCore.Qt.ItemDataRole.ForegroundRole:
                if col_name == 'Status':
                    return fg_status
                return QtGui.QColor('#212529' if not self.is_dark_theme else '#e0e1dd')

            if role == QtCore.Qt.ItemDataRole.BackgroundRole:
                if bg_alert is not None:
                    return bg_alert
                if not self.is_dark_theme:
                    return QtGui.QColor(245, 247, 250) if row % 2 == 1 else QtGui.QColor(255, 255, 255)
                return QtGui.QColor(30, 32, 40) if row % 2 == 1 else QtGui.QColor(24, 25, 32)

        return None

    def headerData(self, section: int, orientation: QtCore.Qt.Orientation, role=QtCore.Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == QtCore.Qt.Orientation.Horizontal and role == QtCore.Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self._columns):
                col_name = self._columns[section]
                return COLUMN_HEADERS_RU.get(col_name, col_name)
        if orientation == QtCore.Qt.Orientation.Vertical and role == QtCore.Qt.ItemDataRole.DisplayRole:
            return str(section + 1)
        return None

    def flags(self, index: QtCore.QModelIndex) -> QtCore.Qt.ItemFlag:
        if not index.isValid():
            return QtCore.Qt.ItemFlag.NoItemFlags

        col = index.column()
        if 0 <= col < len(self._columns):
            col_name = self._columns[col]
            # Имя файла и координаты только для чтения в таблице (редактируются через функции или инспектор)
            if col_name in ['FileName', 'X', 'Y', 'Lat', 'Lon']:
                return QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable

        return QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable | QtCore.Qt.ItemFlag.ItemIsEditable

    def setData(self, index: QtCore.QModelIndex, value: Any, role=QtCore.Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or role != QtCore.Qt.ItemDataRole.EditRole:
            return False

        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._df) or col < 0 or col >= len(self._columns):
            return False

        col_name = self._columns[col]
        row_idx = self._df.index[row]

        # Преобразование типов
        try:
            col_dtype = self._df[col_name].dtype
            if col_name in ['Diam_cm', 'Height_m', 'Crown_Area_m2']:
                clean_val = str(value).replace(',', '.').strip()
                val = float(clean_val) if clean_val else 0.0
                if not np.isfinite(val) or val < 0.0:
                    return False
            elif pd.api.types.is_bool_dtype(col_dtype):
                val = str(value).strip().lower() in ('1', 'true', 'yes', 'да')
            elif pd.api.types.is_integer_dtype(col_dtype):
                clean_val = str(value).replace(',', '.').strip()
                if not clean_val:
                    return False
                f_val = float(clean_val)
                if not np.isfinite(f_val) or not f_val.is_integer():
                    return False
                val = int(f_val)
            elif pd.api.types.is_float_dtype(col_dtype):
                clean_val = str(value).replace(',', '.').strip()
                if not clean_val:
                    val = np.nan
                else:
                    val = float(clean_val)
                    if not np.isfinite(val):
                        return False
            else:
                val = str(value).strip()

            self._ensure_column_accepts_value(col_name, val)
            self._df.at[row_idx, col_name] = val
            self.is_dirty = True
            if col_name == 'Status':
                self._row_style_cache.pop(row, None)
                top_left = self.index(row, 0)
                bottom_right = self.index(row, len(self._columns) - 1)
                self.dataChanged.emit(top_left, bottom_right, [
                    QtCore.Qt.ItemDataRole.DisplayRole,
                    QtCore.Qt.ItemDataRole.EditRole,
                    QtCore.Qt.ItemDataRole.ForegroundRole,
                    QtCore.Qt.ItemDataRole.BackgroundRole
                ])
            else:
                self.dataChanged.emit(index, index, [QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.EditRole])
            self.data_changed_signal.emit()
            self.cell_edited.emit(row, col_name, val)
            return True
        except (ValueError, TypeError):
            return False

    def _ensure_column_accepts_value(self, col_name: str, val: Any) -> None:
        """Приводит dtype столбца DataFrame в pandas 3.x к совместимому с записываемым значением."""
        if col_name not in self._df.columns:
            return
        col_dtype = self._df[col_name].dtype
        if col_name in NUMERIC_STANDARD_COLUMNS:
            if not pd.api.types.is_float_dtype(col_dtype):
                series = self._df[col_name].astype(str).str.replace(',', '.', regex=False).str.strip()
                self._df[col_name] = pd.to_numeric(series, errors='coerce').astype('float64')
            return
        if isinstance(val, (float, np.floating)) or pd.isna(val):
            if not pd.api.types.is_float_dtype(col_dtype) and col_dtype != object:
                if pd.api.types.is_integer_dtype(col_dtype):
                    self._df[col_name] = self._df[col_name].astype('float64')
                else:
                    raw = self._df[col_name]
                    parsed = pd.to_numeric(raw.astype(str).str.replace(',', '.', regex=False).str.strip(), errors='coerce')
                    non_empty = raw.notna() & (raw.astype(str).str.strip() != '')
                    if bool((non_empty & parsed.isna()).any()):
                        self._df[col_name] = raw.astype(object)
                    else:
                        self._df[col_name] = parsed.astype('float64')
            return
        if isinstance(val, str):
            if col_dtype != object and not pd.api.types.is_string_dtype(col_dtype):
                self._df[col_name] = self._df[col_name].astype(object)

    def get_row_dict(self, row: int) -> Dict[str, Any]:
        if 0 <= row < len(self._df):
            return self._df.iloc[row].to_dict()
        return {}

    def update_row_dict(self, row: int, data_dict: Dict[str, Any]):
        if 0 <= row < len(self._df):
            row_idx = self._df.index[row]
            changed = False
            for k, v in data_dict.items():
                if k in self._df.columns:
                    old_v = self._df.at[row_idx, k]
                    is_same = False
                    if pd.isna(old_v) and pd.isna(v):
                        is_same = True
                    else:
                        try:
                            is_same = bool(old_v == v)
                        except Exception:
                            is_same = False
                    if not is_same:
                        self._ensure_column_accepts_value(k, v)
                        try:
                            self._df.at[row_idx, k] = v
                        except (TypeError, ValueError):
                            self._df[k] = self._df[k].astype(object)
                            self._df.at[row_idx, k] = v
                        changed = True
            if changed:
                self.is_dirty = True
                if 'Status' in data_dict:
                    self._row_style_cache.pop(row, None)
                start_idx = self.index(row, 0)
                end_idx = self.index(row, len(self._columns) - 1)
                self.dataChanged.emit(start_idx, end_idx)
                self.data_changed_signal.emit()

    def reload_dataframe(self, new_df: pd.DataFrame):
        """Безопасная перезагрузка DataFrame в модель без потери структуры колонок."""
        self.beginResetModel()
        self._columns = [c for c in DEFAULT_COLUMNS if c in new_df.columns] + [
            c for c in new_df.columns if c not in DEFAULT_COLUMNS and c != 'geometry'
        ]
        self._df = new_df[self._columns].copy()
        self._geometry = new_df['geometry'].copy() if 'geometry' in new_df.columns else None
        self.is_dirty = False
        self._row_style_cache.clear()
        self.endResetModel()

    def get_dataframe(self) -> pd.DataFrame:
        df_out = self._df.copy()
        if self._geometry is not None and len(self._geometry) == len(df_out) and self._geometry.index.equals(df_out.index):
            df_out['geometry'] = self._geometry.copy()
        return df_out


class ProjectDataManager:
    """
    Менеджер файловой структуры проекта: связывает облака .las/.laz,
    фотографии и таблицы атрибутов (.csv, .xlsx, .gpkg).
    Обеспечивает синхронное переименование, смену классов и перенумерацию файлов на диске.
    """
    def __init__(self, project_dir: Path):
        self.project_dir = Path(project_dir)
        self.csv_path: Optional[Path] = None
        self.xlsx_path: Optional[Path] = None
        self.gpkg_path: Optional[Path] = None
        self.gpkg_layer_name: str = 'Tree'
        self.photos_dir: Optional[Path] = None
        self.services_dir: Optional[Path] = None
        self.crs = None

        self.df: pd.DataFrame = pd.DataFrame()
        self.las_index: Dict[str, Path] = {}          # stem / filename -> Path to .las
        self.photo_index: Dict[str, List[Path]] = {}   # stem / filename -> List of photo Paths
        self.mask_index: Dict[str, Path] = {}          # stem / filename -> Path to _mask.png
        self.service_rings_index: Dict[str, Dict[str, Path]] = {}  # base_stem_lower -> {ring_key: Path}
        self.scene_cloud_path: Optional[Path] = None   # Полное исходное облако сцены в корне проекта
        self._root_cloud_candidates: List[Path] = []
        self.camera_meta: Dict[str, Any] = {}          # photo_path -> camera intrinsics, T, yaw
        self.camera_meta_path: Optional[Path] = None   # Path to camera_meta.json
        self._mask_cache: OrderedDict[str, Tuple[QtGui.QPixmap, int]] = OrderedDict()
        self._mask_cache_bytes: int = 0
        self.merge_undo_stack: List[Dict[str, Any]] = []
        self.last_renumber_moves: List[Tuple[Path, Path]] = []
        self.last_renumber_orphans: List[Tuple[Path, Path]] = []
        self.last_renumber_orphan_dir: Optional[Path] = None

        self._scan_and_load()

    def _rebuild_indexes(self):
        """Полная переиндексация файлов .las, фотографий, масок и исходного облака сцены на диске."""
        self.las_index.clear()
        self.photo_index.clear()
        self.mask_index.clear()
        self.service_rings_index.clear()
        self._mask_cache.clear()
        self._mask_cache_bytes = 0
        self._root_cloud_candidates = []
        self.scene_cloud_path = None
        self.services_dir = None

        # Поиск папки photos
        candidate_photos = self.project_dir / "photos"
        if candidate_photos.is_dir():
            self.photos_dir = candidate_photos
        else:
            self.photos_dir = None

        # Поиск папки Services (окружности ствола из Auto_Pipeline_Lite)
        try:
            for child in self.project_dir.iterdir():
                if child.is_dir() and child.name.lower() == SERVICE_DIR_NAME.lower():
                    self.services_dir = child
                    break
        except OSError:
            self.services_dir = None

        # Индексация всех .las / .laz файлов (исключая photos, Services и служебные каталоги)
        _skip_prefixes = ('_tmp_ren_', '_tmp_undo_merge_', '_orphans_backup_', '.vision_')
        for root, dirs, files in os.walk(self.project_dir):
            root_path = Path(root)
            rel_parts = [p.lower() for p in root_path.relative_to(self.project_dir).parts]
            dirs[:] = [
                d for d in dirs
                if d.lower() not in ('photos', 'services', '__macosx')
                and not d.startswith('.')
                and not d.lower().startswith(_skip_prefixes)
            ]
            if any(
                p in ('photos', 'services', '__macosx') or p.startswith('.') or p.startswith(_skip_prefixes)
                for p in rel_parts
            ):
                continue
            is_project_root = (root_path == self.project_dir)
            for f in files:
                if f.startswith('.'):
                    continue
                if f.lower().endswith(('.las', '.laz')):
                    fp = root_path / f
                    if is_project_root:
                        self._root_cloud_candidates.append(fp)
                    self.las_index[f] = fp
                    self.las_index[f.lower()] = fp
                    self.las_index[fp.stem] = fp
                    self.las_index[fp.stem.lower()] = fp

        # Индексация окружностей ствола в папке Services/ (01_Best_Ring, 02_Ring_Plus2cm, 03_Ring_Plus4cm)
        if self.services_dir is not None and self.services_dir.is_dir():
            for root, dirs, files in os.walk(self.services_dir):
                root_path = Path(root)
                dirs[:] = [
                    d for d in dirs
                    if d.lower() != '__macosx'
                    and not d.lower().startswith(('_tmp_ren_', '_orphans_backup_', '.vision_'))
                ]
                parent_spec = _SERVICE_RING_BY_SUBDIR.get(root_path.name.lower())
                for f in sorted(files):
                    if f.startswith('.') or not f.lower().endswith(('.laz', '.las')):
                        continue
                    fp = root_path / f
                    m_suf = _SERVICE_RING_SUFFIX_RE.match(fp.stem)
                    if m_suf:
                        base_key = m_suf.group(1).strip().lower()
                        ring_key = m_suf.group(2).strip().lower()
                        self.service_rings_index.setdefault(base_key, {})[ring_key] = fp
                    elif parent_spec is not None:
                        base_key = fp.stem.strip().lower()
                        ring_key = parent_spec["key"]
                        self.service_rings_index.setdefault(base_key, {}).setdefault(ring_key, fp)

        # Индексация фотографий и масок
        _photo_skip_dirs = ('basemaps', 'maps', 'ortho', 'подложки', 'services', '__macosx')
        search_photo_dirs = [self.photos_dir] if self.photos_dir else [self.project_dir]
        for p_dir in search_photo_dirs:
            if p_dir and p_dir.exists():
                is_root_scan = (self.photos_dir is None)
                for root, dirs, files in os.walk(p_dir):
                    rel_parts = [p.lower() for p in Path(root).relative_to(self.project_dir).parts]
                    dirs[:] = [
                        d for d in dirs
                        if not d.startswith('.')
                        and not d.lower().startswith(_skip_prefixes)
                        and not (is_root_scan and len(rel_parts) == 0 and d.lower() in _photo_skip_dirs)
                    ]
                    if any(
                        p.startswith('.') or p.startswith(_skip_prefixes)
                        for p in rel_parts
                    ):
                        continue
                    if is_root_scan and rel_parts and rel_parts[0] in _photo_skip_dirs:
                        continue

                    # Исключаем папку photos/config из поиска фотографий
                    if len(rel_parts) >= 2 and rel_parts[0] == 'photos' and rel_parts[1] == 'config':
                        continue

                    # Папка photos/mask содержит исключительно маски
                    if len(rel_parts) >= 2 and rel_parts[0] == 'photos' and rel_parts[1] == 'mask':
                        for f in files:
                            if f.lower().endswith(('.png', '.jpg', '.jpeg')):
                                mask_p = Path(root) / f
                                self.mask_index[mask_p.name] = mask_p
                                self.mask_index[mask_p.stem] = mask_p
                                base_key = mask_p.stem.replace('_mask', '')
                                self.mask_index[base_key] = mask_p
                        continue

                    for f in files:
                        fl = f.lower()
                        # Маски облака точек сохраняем отдельно в mask_index (не показываем в карусели фото)
                        if fl.endswith(('_mask.png', '_mask.jpg', '_mask.jpeg')):
                            mask_p = Path(root) / f
                            self.mask_index[mask_p.name] = mask_p
                            self.mask_index[mask_p.stem] = mask_p
                            base_key = mask_p.stem.replace('_mask', '')
                            self.mask_index[base_key] = mask_p
                            continue

                        if fl.endswith(('.jpg', '.jpeg', '.png')):
                            photo_p = Path(root) / f
                            m = re.match(r'^([a-zA-Z]+_\d+)', photo_p.stem)
                            base_key = m.group(1) if m else photo_p.stem.split('.')[0]

                            if base_key not in self.photo_index:
                                self.photo_index[base_key] = []
                            if photo_p not in self.photo_index[base_key]:
                                self.photo_index[base_key].append(photo_p)

                            if photo_p.stem not in self.photo_index:
                                self.photo_index[photo_p.stem] = []
                            if photo_p not in self.photo_index[photo_p.stem]:
                                self.photo_index[photo_p.stem].append(photo_p)

        # Сортировка списков фото
        for k in self.photo_index:
            self.photo_index[k] = sorted(self.photo_index[k], key=lambda p: p.name)

        # Загрузка метаданных ориентирования камер camera_meta.json (photos/config/ или корень)
        self.camera_meta = {}
        self.camera_meta_path = None
        meta_candidates = [
            self.project_dir / "photos" / "config" / "camera_meta.json",
            self.project_dir / "photos" / "camera_meta.json",
            self.project_dir / "camera_meta.json"
        ]
        for mc in meta_candidates:
            if mc.exists():
                try:
                    import json
                    with open(mc, 'r', encoding='utf-8') as f:
                        self.camera_meta = json.load(f)
                    self.camera_meta_path = mc
                    break
                except Exception as ex_m:
                    print(f"Предупреждение: ошибка чтения {mc.name}: {ex_m}")

        self._detect_scene_cloud()

    def _detect_scene_cloud(self):
        """
        Определяет файл полной сцены (.laz / .las) в корне папки проекта рядом с таблицами.
        Файлы в корне, явно перечисленные как отдельные объекты в таблице FileName, сценой не считаются.
        """
        self.scene_cloud_path = None
        candidates = [p for p in getattr(self, "_root_cloud_candidates", []) if p.exists() and p.is_file()]
        if not candidates:
            return

        known_names = set()
        if self.df is not None and not self.df.empty and 'FileName' in self.df.columns:
            known_names = {
                str(val).strip().lower()
                for val in self.df['FileName'].tolist()
                if str(val).strip()
            }

        has_sub_clouds = any(p.parent != self.project_dir for p in self.las_index.values())
        filtered: List[Path] = []
        for p in candidates:
            if known_names:
                if p.name.lower() not in known_names:
                    filtered.append(p)
            else:
                if has_sub_clouds or not re.match(r'^(t|b|a|g|f|m|h|v|p)_\d+$', p.stem.lower()):
                    filtered.append(p)

        if not filtered:
            return

        # Приоритетно выбираем самый крупный .laz / .las файл в корне проекта
        self.scene_cloud_path = max(filtered, key=lambda p: p.stat().st_size)

    @staticmethod
    def _read_csv_auto(csv_path: Path) -> Optional[pd.DataFrame]:
        """Читает CSV с автоопределением кодировки и разделителя (',' или ';')."""
        for enc in ['utf-8-sig', 'utf-8', 'cp1251']:
            try:
                sample = ""
                with open(csv_path, 'r', encoding=enc, errors='replace') as f:
                    for _ in range(5):
                        line = f.readline()
                        if not line:
                            break
                        sample += line
                first_line = sample.splitlines()[0] if sample.splitlines() else ""
                sep = ';' if (first_line.count(';') > first_line.count(',')) else ','
                df = pd.read_csv(csv_path, encoding=enc, sep=sep)
                if len(df.columns) == 1 and sep == ',' and ';' in str(df.columns[0]):
                    df = pd.read_csv(csv_path, encoding=enc, sep=';')
                return df
            except Exception:
                continue
        return None

    def _scan_and_load(self):
        self._rebuild_indexes()

        # Поиск табличных файлов (с приоритетом проектных *_Tree_WGS.*)
        def _is_ignored_table(p: Path) -> bool:
            nl = p.name.lower()
            return p.name.startswith(('~$', '.')) or nl.startswith('проверка_проекта_')

        def _split_candidates(pattern_pref: str, pattern_all: str) -> Tuple[List[Path], List[Path]]:
            pref = sorted(
                [p for p in self.project_dir.glob(pattern_pref) if not _is_ignored_table(p)],
                key=lambda p: p.name,
            )
            all_cands = sorted(
                [p for p in self.project_dir.glob(pattern_all) if not _is_ignored_table(p)],
                key=lambda p: p.name,
            )
            return pref, all_cands

        csv_pref, csv_all = _split_candidates('*_Tree_WGS.csv', '*.csv')
        xlsx_pref, xlsx_all = _split_candidates('*_Tree_WGS.xlsx', '*.xlsx')
        gpkg_pref, gpkg_all = _split_candidates('*_Tree_WGS.gpkg', '*.gpkg')

        self.csv_path = (csv_pref or csv_all)[0] if (csv_pref or csv_all) else None
        self.xlsx_path = (xlsx_pref or xlsx_all)[0] if (xlsx_pref or xlsx_all) else None
        self.gpkg_path = (gpkg_pref or gpkg_all)[0] if (gpkg_pref or gpkg_all) else None

        loaded = False

        def _try_csv(path: Optional[Path]) -> bool:
            if not path:
                return False
            df_c = self._read_csv_auto(path)
            if df_c is not None:
                self.df = df_c
                return True
            return False

        def _try_xlsx(path: Optional[Path]) -> bool:
            if not path:
                return False
            try:
                self.df = pd.read_excel(path, sheet_name=0)
                return True
            except Exception:
                return False

        def _read_gpkg_with_layer(path: Path):
            layer_name = 'Tree'
            try:
                import pyogrio
                layers = pyogrio.list_layers(str(path))
                if layers is not None and len(layers) > 0:
                    names = [str(row[0]) for row in layers]
                    if 'Tree' in names:
                        layer_name = 'Tree'
                    elif names:
                        layer_name = names[0]
            except Exception:
                layer_name = 'Tree'
            gdf = gpd.read_file(path, layer=layer_name) if layer_name else gpd.read_file(path)
            return gdf, (layer_name or 'Tree')

        def _try_gpkg(path: Optional[Path]) -> bool:
            if not path or gpd is None:
                return False
            try:
                gdf, layer_name = _read_gpkg_with_layer(path)
                self.gpkg_layer_name = layer_name
                self.crs = gdf.crs
                self.df = pd.DataFrame(gdf)
                return True
            except Exception:
                return False

        # Приоритет: *_Tree_WGS.{csv,xlsx,gpkg}, затем любые csv -> xlsx -> gpkg
        if csv_pref:
            loaded = _try_csv(csv_pref[0])
        if not loaded and xlsx_pref:
            loaded = _try_xlsx(xlsx_pref[0])
        if not loaded and gpkg_pref:
            loaded = _try_gpkg(gpkg_pref[0])
        if not loaded:
            loaded = _try_csv(self.csv_path)
        if not loaded:
            loaded = _try_xlsx(self.xlsx_path)
        if not loaded:
            loaded = _try_gpkg(self.gpkg_path)

        # Если GPKG существует, подгружаем геометрию и CRS для сохранения
        if self.gpkg_path and gpd is not None and not self.df.empty:
            try:
                gdf, layer_name = _read_gpkg_with_layer(self.gpkg_path)
                self.gpkg_layer_name = layer_name
                self.crs = gdf.crs
                if 'geometry' in gdf.columns:
                    geom_assigned = False
                    if 'FileName' in gdf.columns and 'FileName' in self.df.columns:
                        geom_map = dict(zip(gdf['FileName'].astype(str), gdf.geometry))
                        mapped = [geom_map.get(str(fn)) for fn in self.df['FileName']]
                        if not all(g is None for g in mapped):
                            self.df['geometry'] = mapped
                            geom_assigned = True
                    if not geom_assigned and len(gdf) == len(self.df):
                        self.df['geometry'] = gdf.geometry.values
            except Exception:
                pass

        # Определяем полное облако сцены после загрузки таблицы, чтобы исключить объекты из таблицы
        self._detect_scene_cloud()

        # Если таблиц нет вообще, создаем таблицу из найденных .las файлов
        if not loaded or self.df.empty:
            scene_resolved = None
            if self.scene_cloud_path is not None:
                try:
                    scene_resolved = self.scene_cloud_path.resolve()
                except Exception:
                    scene_resolved = self.scene_cloud_path
            rows = []
            seen_las_paths = set()
            for fname, las_p in sorted(self.las_index.items()):
                if '.' not in fname:  # Только полные имена файлов
                    continue
                try:
                    res_p = las_p.resolve()
                except Exception:
                    res_p = las_p
                if res_p in seen_las_paths:
                    continue
                seen_las_paths.add(res_p)
                if scene_resolved is not None and res_p == scene_resolved:
                    continue
                actual_name = las_p.name
                lform = get_lifeform_name_for_filename(actual_name)
                rows.append({
                    'FileName': actual_name,
                    'LifeForm': lform,
                    'Species': '',
                    'Diam_cm': 0.0,
                    'Height_m': 0.0,
                    'Crown_Area_m2': 0.0,
                    'Status': 'Хорошее',
                    'Habitus': '',
                    'Crown_Defects': '',
                    'Stem_Defects': '',
                    'Comment': '',
                    'X': 0.0,
                    'Y': 0.0,
                    'Lat': 0.0,
                    'Lon': 0.0,
                    'photos': ''
                })
            self.df = pd.DataFrame(rows)

        # Гарантируем наличие необходимых колонок
        for col in DEFAULT_COLUMNS:
            if col not in self.df.columns:
                self.df[col] = "" if col not in NUMERIC_STANDARD_COLUMNS else 0.0

        for nc in NUMERIC_STANDARD_COLUMNS:
            if nc in self.df.columns:
                s_norm = self.df[nc].astype(str).str.replace(',', '.', regex=False).str.strip()
                self.df[nc] = pd.to_numeric(s_norm, errors='coerce').fillna(0.0).astype('float64')

        string_cols = ['FileName', 'LifeForm', 'Species', 'Status', 'Habitus', 'Crown_Defects', 'Stem_Defects', 'Comment', 'photos']
        for sc in string_cols:
            if sc in self.df.columns and self.df[sc].dtype != object:
                self.df[sc] = self.df[sc].fillna('').astype(str).replace('nan', '')

        # Упорядочиваем колонки в DataFrame: сначала DEFAULT_COLUMNS, затем остальные
        ordered_cols = [c for c in DEFAULT_COLUMNS if c in self.df.columns] + [
            c for c in self.df.columns if c not in DEFAULT_COLUMNS
        ]
        self.df = self.df[ordered_cols].copy()

        # 1. Автозаполнение Status: если пусто, null или NaN -> 'Хорошее'
        if 'Status' in self.df.columns:
            self.df['Status'] = self.df['Status'].fillna('Хорошее')
            self.df['Status'] = self.df['Status'].astype(str).apply(
                lambda s: 'Хорошее' if not s or s.strip().lower() in ['nan', 'none', ''] else s.strip()
            )

        # 2. Автозаполнение LifeForm: исправление битых символов кодировки / NaN по имени файла
        def fix_lifeform_val(row):
            lf = str(row.get('LifeForm', '') or '').strip()
            fn = str(row.get('FileName', '') or '').strip()
            if not lf or lf.lower() in ['nan', 'none'] or '\ufffd' in lf or '?' in lf or not any('\u0400' <= ch <= '\u04FF' for ch in lf):
                return get_lifeform_name_for_filename(fn)
            return lf
        if 'LifeForm' in self.df.columns:
            self.df['LifeForm'] = self.df.apply(fix_lifeform_val, axis=1)

        # 3. Автозаполнение photos: если колонка пуста, связываем по photo_index
        for idx in range(len(self.df)):
            curr_photos = str(self.df.at[self.df.index[idx], 'photos'] or '').strip()
            if not curr_photos or curr_photos.lower() in ['nan', 'none']:
                row_dict = self.df.iloc[idx].to_dict()
                found_photos = self.get_photos_for_row(row_dict)
                if found_photos:
                    rel_p = "; ".join([p.relative_to(self.project_dir).as_posix() for p in found_photos])
                    self.df.at[self.df.index[idx], 'photos'] = rel_p

        # 4. Очистка строк от строковых 'nan'
        for col in ['Species', 'Habitus', 'Crown_Defects', 'Stem_Defects', 'Comment']:
            if col in self.df.columns:
                self.df[col] = self.df[col].fillna('').astype(str).replace('nan', '')

        # 5. Расчет отсутствующих геометрических метрик из облаков точек .las (Height_m, Crown_Area_m2, X, Y)
        need_geom = False
        if not self.df.empty:
            h_s = pd.to_numeric(self.df.get('Height_m', 0.0), errors='coerce')
            area_s = pd.to_numeric(self.df.get('Crown_Area_m2', 0.0), errors='coerce')
            x_s = pd.to_numeric(self.df.get('X', 0.0), errors='coerce')
            y_s = pd.to_numeric(self.df.get('Y', 0.0), errors='coerce')
            is_anthro = pd.Series(
                [self.get_class_of_row(i) == 'a' for i in range(len(self.df))],
                index=self.df.index,
            )
            missing_h = h_s.isna() | (h_s <= 0.0)
            missing_xy = x_s.isna() | y_s.isna() | ((x_s == 0.0) & (y_s == 0.0))
            missing_area = (~is_anthro) & (area_s.isna() | (area_s <= 0.0))
            need_geom = bool((missing_h | missing_xy | missing_area).any())
        if need_geom:
            self._fill_missing_geometry_from_las()

    def invalidate_mask_cache_for_row(self, row_dict: Dict[str, Any]):
        """Удаляет закэшированные маски для всех фотографий объекта из LRU кэша."""
        photos = self.get_photos_for_row(row_dict)
        for p in photos:
            p_res = str(p.resolve())
            p_str = str(p)
            p_posix = p.as_posix()
            keys_to_del = [k for k in self._mask_cache if k in (p_res, p_str, p_posix) or p.name in k or p.stem in k]
            for k in keys_to_del:
                popped = self._mask_cache.pop(k, None)
                if isinstance(popped, tuple) and len(popped) == 2:
                    self._mask_cache_bytes = max(0, self._mask_cache_bytes - int(popped[1]))

    def recalculate_row_geometry_from_las(self, row_idx: int, only_missing: bool = False) -> Dict[str, float]:
        """
        Пересчитывает Height_m, Crown_Area_m2, X, Y из файла .las для указанной строки таблицы,
        обновляет self.df, инвалидирует кэш масок фото для этого объекта и возвращает словарь метрик.
        Если only_missing=True, заполняются только отсутствующие / нулевые значения без перезаписи уже заданных.
        """
        if row_idx < 0 or row_idx >= len(self.df):
            return {}

        row_dict = self.df.iloc[row_idx].to_dict()
        las_p = self.get_las_path_for_row(row_dict)
        if not las_p or not las_p.exists():
            return {}

        metrics: Dict[str, float] = {}
        try:
            import laspy
            import cv2

            las = laspy.read(str(las_p))
            if len(las.x) == 0:
                return {}

            pts_x = np.asarray(las.x, dtype=np.float64)
            pts_y = np.asarray(las.y, dtype=np.float64)
            pts_z = np.asarray(las.z, dtype=np.float64)

            calc_h = round(float(np.max(pts_z) - np.min(pts_z)), 1)
            calc_x = round(float(np.mean(pts_x)), 3)
            calc_y = round(float(np.mean(pts_y)), 3)

            calc_area = 0.0
            if len(pts_x) >= 3:
                cx, cy = np.mean(pts_x), np.mean(pts_y)
                step = 5 if len(pts_x) >= 50 else 1
                pts_2d = np.column_stack((pts_x[::step] - cx, pts_y[::step] - cy)).astype(np.float32)
                if len(pts_2d) >= 3:
                    hull = cv2.convexHull(pts_2d)
                    calc_area = round(float(cv2.contourArea(hull)), 1)

            idx_label = self.df.index[row_idx]
            for num_col in ('Height_m', 'Crown_Area_m2', 'X', 'Y'):
                if num_col in self.df.columns and not pd.api.types.is_float_dtype(self.df[num_col].dtype):
                    self.df[num_col] = pd.to_numeric(self.df[num_col], errors='coerce').astype(float)

            old_h = _safe_float(row_dict.get('Height_m', 0.0))
            old_area = _safe_float(row_dict.get('Crown_Area_m2', 0.0))
            old_x = _safe_float(row_dict.get('X', 0.0))
            old_y = _safe_float(row_dict.get('Y', 0.0))

            if only_missing:
                target_h = calc_h if old_h <= 0.0 else old_h
                target_area = calc_area if old_area <= 0.0 else old_area
                if old_x == 0.0 and old_y == 0.0:
                    target_x, target_y = calc_x, calc_y
                else:
                    target_x, target_y = old_x, old_y
            else:
                target_h = calc_h
                target_area = calc_area
                # Проверяем, не являются ли существующие координаты georeferenced (например WGS / UTM / МСК > 1000м),
                # в то время как координаты из .las локально центрированы (0..100м)
                if (abs(old_x) > 1000.0 or abs(old_y) > 1000.0) and (abs(calc_x) < 100.0 and abs(calc_y) < 100.0):
                    target_x = old_x
                    target_y = old_y
                else:
                    target_x = calc_x
                    target_y = calc_y

            self.df.at[idx_label, 'Height_m'] = target_h
            self.df.at[idx_label, 'Crown_Area_m2'] = target_area
            self.df.at[idx_label, 'X'] = target_x
            self.df.at[idx_label, 'Y'] = target_y

            metrics = {
                'Height_m': target_h,
                'Crown_Area_m2': target_area,
                'X': target_x,
                'Y': target_y
            }

            self.invalidate_mask_cache_for_row(row_dict)
        except Exception as ex:
            print(f"Ошибка пересчета геометрии для строки {row_idx}: {ex}")

        return metrics

    def _fill_missing_geometry_from_las(self):
        """Рассчитывает высоту, площадь кроны и координаты X, Y напрямую из .las файлов, если они нулевые или отсутствуют."""
        if self.df.empty:
            return
        h_s = pd.to_numeric(self.df.get('Height_m', 0.0), errors='coerce').fillna(0.0)
        area_s = pd.to_numeric(self.df.get('Crown_Area_m2', 0.0), errors='coerce').fillna(0.0)
        x_s = pd.to_numeric(self.df.get('X', 0.0), errors='coerce').fillna(0.0)
        y_s = pd.to_numeric(self.df.get('Y', 0.0), errors='coerce').fillna(0.0)
        is_anthro = pd.Series(
            [self.get_class_of_row(i) == 'a' for i in range(len(self.df))],
            index=self.df.index,
        )
        missing_mask = (h_s <= 0.0) | ((~is_anthro) & (area_s <= 0.0)) | ((x_s == 0.0) & (y_s == 0.0))
        for idx in np.flatnonzero(missing_mask.to_numpy()):
            self.recalculate_row_geometry_from_las(int(idx), only_missing=True)

    def get_mask_pixmap_for_photo(self, photo_path: Path, las_path: Optional[Path] = None) -> Optional[QtGui.QPixmap]:
        """
        Возвращает полупрозрачную RGBA маску облака точек для заданной фотографии.
        1. Если существует заранее сгенерированный файл _mask.png/.jpg/.jpeg, загружает его моментально.
        2. Иначе, если доступны метаданные камеры (camera_meta.json) и файл .las,
           рассчитывает проекцию 3D точек на лету и кэширует результат.
        """
        if not photo_path or not photo_path.exists():
            return None

        # Проверка LRU кэша в памяти
        cache_key = str(photo_path.resolve())
        if cache_key in self._mask_cache:
            self._mask_cache.move_to_end(cache_key)
            cached_val = self._mask_cache[cache_key]
            return cached_val[0] if isinstance(cached_val, tuple) else cached_val

        def _cache_and_return(pix: QtGui.QPixmap) -> QtGui.QPixmap:
            est_bytes = max(1, pix.width() * pix.height() * 4)
            self._mask_cache[cache_key] = (pix, est_bytes)
            self._mask_cache_bytes += est_bytes
            self._mask_cache.move_to_end(cache_key)
            while len(self._mask_cache) > 1 and (
                len(self._mask_cache) > MAX_MASK_CACHE or self._mask_cache_bytes > MAX_MASK_CACHE_BYTES
            ):
                _k, evicted = self._mask_cache.popitem(last=False)
                if isinstance(evicted, tuple) and len(evicted) == 2:
                    self._mask_cache_bytes = max(0, self._mask_cache_bytes - int(evicted[1]))
            return pix

        # 1. Поиск заранее сгенерированного файла маски на диске (.png, .jpg, .jpeg)
        p_class = photo_path.parent.name
        mask_base = self.project_dir / "photos" / "mask"
        mask_candidates: List[Path] = []
        for ext in ('.png', '.jpg', '.jpeg'):
            mask_candidates.extend([
                mask_base / p_class / f"{photo_path.stem}_mask{ext}",
                mask_base / p_class / f"{photo_path.stem}{ext}",
                mask_base / f"{photo_path.stem}_mask{ext}",
                mask_base / f"{photo_path.stem}{ext}",
                photo_path.with_name(f"{photo_path.stem}_mask{ext}"),
            ])

        if photo_path.stem in self.mask_index:
            mask_candidates.append(self.mask_index[photo_path.stem])
        if photo_path.name in self.mask_index:
            mask_candidates.append(self.mask_index[photo_path.name])

        candidate_mask = None
        for cand in mask_candidates:
            if cand and Path(cand).exists() and Path(cand).resolve() != photo_path.resolve():
                candidate_mask = Path(cand)
                break

        if candidate_mask and candidate_mask.exists():
            try:
                reader_m = QtGui.QImageReader(str(candidate_mask))
                reader_m.setAutoTransform(True)
                img_m = reader_m.read()
                if not img_m.isNull():
                    return _cache_and_return(QtGui.QPixmap.fromImage(img_m))
            except Exception:
                pass
            pix = QtGui.QPixmap(str(candidate_mask))
            if not pix.isNull():
                return _cache_and_return(pix)

        # 2. Динамический расчет проекции на лету через camera_meta.json и .las
        if not self.camera_meta:
            return None

        # Поиск метаданных для текущего фото в camera_meta
        meta_entry = None
        try:
            rel_posix = photo_path.relative_to(self.project_dir).as_posix()
            meta_entry = self.camera_meta.get(rel_posix)
        except ValueError:
            pass

        if not meta_entry:
            meta_entry = (
                self.camera_meta.get(f"photos/{photo_path.parent.name}/{photo_path.name}") or
                self.camera_meta.get(photo_path.name) or
                self.camera_meta.get(photo_path.stem)
            )

        if not meta_entry:
            for k, v in self.camera_meta.items():
                if photo_path.name in k or (isinstance(v, dict) and v.get('image_name') == photo_path.name):
                    meta_entry = v
                    break

        if not meta_entry:
            return None

        target_las = las_path
        if not target_las and 'las_file' in meta_entry:
            cand_las = self.project_dir / meta_entry['las_file']
            if cand_las.exists():
                target_las = cand_las

        if not target_las or not target_las.exists():
            return None

        try:
            import laspy
            import cv2
            las = laspy.read(str(target_las))
            if len(las.x) == 0:
                return None
            pts = np.vstack((las.x, las.y, las.z)).T

            params = meta_entry.get('params', {})
            T_data = meta_entry.get('T')
            if not params or not T_data:
                return None
            T = np.array(T_data, dtype=np.float64)

            # Получаем размеры изображения без декодирования всего JPEG в память
            reader = QtGui.QImageReader(str(photo_path))
            reader.setAutoTransform(True)
            size = reader.size()
            if not size.isValid():
                return None
            raw_w, raw_h = size.width(), size.height()
            trans = reader.transformation()
            tr_cls = getattr(QtGui.QImageIOHandler, "Transformation", None)
            needs_swap = bool(
                tr_cls is not None
                and (trans & tr_cls.TransformationRotate90)
            )
            rot_w, rot_h = (raw_h, raw_w) if needs_swap else (raw_w, raw_h)

            # Определяем, откалибрована ли камера под сырые (без EXIF) или повёрнутые размеры кадра
            apply_exif_after = False
            img_w, img_h = rot_w, rot_h
            if tr_cls is not None and trans != tr_cls.TransformationNone:
                cx_val = float(params.get('cx', rot_w / 2.0))
                cy_val = float(params.get('cy', rot_h / 2.0))
                err_raw = abs(cx_val - raw_w / 2.0) + abs(cy_val - raw_h / 2.0)
                err_rot = abs(cx_val - rot_w / 2.0) + abs(cy_val - rot_h / 2.0)
                if needs_swap and err_raw + 1.0 < err_rot:
                    img_w, img_h = raw_w, raw_h
                    apply_exif_after = True

            pts_h = np.hstack((pts, np.ones((len(pts), 1), dtype=pts.dtype)))
            pts_cam = (T @ pts_h.T).T
            valid_mask = pts_cam[:, 2] > 0.05
            depth = pts_cam[valid_mask, 2]
            u = params['fx'] * (pts_cam[valid_mask, 0] / depth) + params['cx']
            v = params['fy'] * (pts_cam[valid_mask, 1] / depth) + params['cy']

            in_frame = (u >= 0) & (u < img_w) & (v >= 0) & (v < img_h)
            pts_u = u[in_frame].astype(np.int32)
            pts_v = v[in_frame].astype(np.int32)

            if len(pts_u) == 0:
                return None

            mask_rgba = np.zeros((img_h, img_w, 4), dtype=np.uint8)
            pts_2d = np.column_stack((pts_u, pts_v))
            if len(pts_2d) >= 3:
                hull = cv2.convexHull(pts_2d)
                cv2.fillPoly(mask_rgba, [hull], (0, 230, 120, 75))
                cv2.polylines(mask_rgba, [hull], isClosed=True, color=(0, 255, 180, 220), thickness=2)

            if len(pts_u) > 0:
                step = max(1, len(pts_u) // 8000)
                sub_u = pts_u[::step]
                sub_v = pts_v[::step]
                # Быстрая векторизованная отрисовка точек 3x3 пикселя в RGBA
                for du in (-1, 0, 1):
                    for dv in (-1, 0, 1):
                        uu = np.clip(sub_u + du, 0, img_w - 1)
                        vv = np.clip(sub_v + dv, 0, img_h - 1)
                        mask_rgba[vv, uu] = (50, 255, 200, 180)

            # Напрямую создаем QImage в формате RGBA8888 без вызова cv2.cvtColor
            h, w, ch = mask_rgba.shape
            bytes_per_line = ch * w
            qimg = QtGui.QImage(mask_rgba.data, w, h, bytes_per_line, QtGui.QImage.Format.Format_RGBA8888).copy()
            if apply_exif_after and tr_cls is not None:
                # В Qt6 значения Transformation являются битовыми флагами (например, Rotate270=7, FlipAndRotate90=6),
                # поэтому сравниваем точные значения, а не побитовые маски.
                xform = QtGui.QTransform()
                if trans == tr_cls.TransformationMirror:
                    xform.scale(-1, 1)
                elif trans == tr_cls.TransformationFlip:
                    xform.scale(1, -1)
                elif trans == tr_cls.TransformationRotate180:
                    xform.rotate(180)
                elif trans == tr_cls.TransformationRotate90:
                    xform.rotate(90)
                elif trans == tr_cls.TransformationRotate270:
                    xform.rotate(270)
                elif trans == tr_cls.TransformationMirrorAndRotate90:
                    xform.scale(-1, 1)
                    xform.rotate(90)
                elif trans == tr_cls.TransformationFlipAndRotate90:
                    xform.scale(1, -1)
                    xform.rotate(90)
                if not xform.isIdentity():
                    qimg = qimg.transformed(xform)
            pix = QtGui.QPixmap.fromImage(qimg)
            return _cache_and_return(pix)
        except Exception as e:
            print(f"Ошибка динамического построения маски для {photo_path.name}: {e}")
            return None

    def get_las_path_for_row(self, row_dict: Dict[str, Any]) -> Optional[Path]:
        fn = str(row_dict.get('FileName', '')).strip()
        if not fn:
            return None
        for key in (fn, fn.lower(), Path(fn).stem, Path(fn).stem.lower()):
            if key in self.las_index:
                return self.las_index[key]
        return None

    def has_service_rings(self) -> bool:
        """Возвращает True, если в папке проекта обнаружены окружности ствола в Services/."""
        return bool(self.service_rings_index)

    def get_service_rings_for_stem(self, stem: str) -> Dict[str, Path]:
        """Возвращает словарь существующих файлов окружностей {key: Path} для указанного имени файла без расширения."""
        key = str(stem or "").strip().lower()
        if not key:
            return {}
        found = self.service_rings_index.get(key)
        if not found:
            return {}
        return {rk: p for rk, p in found.items() if p.is_file()}

    def get_service_rings_for_row(self, row_dict: Dict[str, Any]) -> Dict[str, Path]:
        """Возвращает словарь файлов окружностей Services/ для строки таблицы."""
        if not row_dict:
            return {}
        fn = str(row_dict.get('FileName', '') or '').strip()
        if fn:
            res = self.get_service_rings_for_stem(Path(fn).stem)
            if res:
                return res
        las_p = self.get_las_path_for_row(row_dict)
        if las_p is not None:
            return self.get_service_rings_for_stem(las_p.stem)
        return {}

    def get_photos_for_row(self, row_dict: Dict[str, Any]) -> List[Path]:
        fn = str(row_dict.get('FileName', '')).strip()
        stem = Path(fn).stem

        # 1. Проверяем столбец photos в таблице
        photos_str = str(row_dict.get('photos', '') or '').strip()
        res_paths = []
        if photos_str and photos_str.lower() != 'nan':
            items = [p.strip() for p in photos_str.split(';') if p.strip()]
            for item in items:
                norm_item = item.replace('\\', '/')
                p_cand = Path(norm_item)
                if not p_cand.is_absolute():
                    p_cand = self.project_dir / norm_item
                if p_cand.exists() and p_cand not in res_paths:
                    res_paths.append(p_cand)

        # Если фотографии найдены в столбце photos таблицы, они имеют абсолютный приоритет
        if res_paths:
            return res_paths

        # 2. Проверяем photo_index по stem
        if stem in self.photo_index:
            for p in self.photo_index[stem]:
                if p not in res_paths:
                    res_paths.append(p)

        # 3. Базовый ключ (например t_0001 из t_0001_1)
        if not res_paths:
            m = re.match(r'^([a-zA-Z]+_\d+)', stem)
            if m:
                b_key = m.group(1)
                if b_key in self.photo_index:
                    for p in self.photo_index[b_key]:
                        if p not in res_paths:
                            res_paths.append(p)

        return res_paths

    def get_class_of_row(self, row_idx_or_dict: Any) -> str:
        """Определяет текущий класс строки ('t', 'b', 'g', etc.) по индексу или словарю строки."""
        if isinstance(row_idx_or_dict, dict):
            row_dict = row_idx_or_dict
        else:
            row_idx = int(row_idx_or_dict)
            if row_idx < 0 or row_idx >= len(self.df):
                return 't'
            row_dict = self.df.iloc[row_idx].to_dict()
        las_p = self.get_las_path_for_row(row_dict)
        if las_p:
            p_name = las_p.parent.name.lower()
            if p_name in CLASS_CONFIG:
                return p_name

        # 2. По имени файла (только если явно распознан префикс или папка)
        fn = str(row_dict.get('FileName', '') or '')
        c_fn = detect_class_from_filename(fn, default=None)
        if c_fn:
            return c_fn

        # 3. По значению LifeForm
        lf = str(row_dict.get('LifeForm', '') or '')
        c_lf = detect_class_from_string(lf)
        if c_lf:
            return c_lf

        return 't'

    def sync_from_dataframe(self, df: pd.DataFrame):
        """
        Обновляет внутренний self.df из переданного DataFrame (например, из модели TreeTableModel),
        сохраняя колонку geometry, если она присутствовала в проекте.
        """
        geom_col = None
        if 'geometry' in self.df.columns:
            geom_col = self.df['geometry'].copy()
        elif 'geometry' in df.columns:
            geom_col = df['geometry'].copy()

        self.df = df.copy()
        if geom_col is not None and len(geom_col) == len(self.df) and geom_col.index.equals(self.df.index):
            self.df['geometry'] = geom_col

    def change_object_class(self, row_idx: int, target_class: str) -> Tuple[bool, str]:
        """
        Изменяет класс объекта (например кустарник -> дерево), перемещает его файлы
        в целевую папку и корректно перенумеровывает все объекты без пропусков.
        """
        if row_idx < 0 or row_idx >= len(self.df):
            return False, "Неверный индекс объекта"

        target_class = target_class.lower()
        if target_class not in CLASS_CONFIG:
            return False, f"Неизвестный класс '{target_class}'"

        current_class = self.get_class_of_row(row_idx)
        if current_class == target_class:
            return True, f"Объект уже принадлежит классу {CLASS_CONFIG[target_class]['name']} ({target_class})"

        # Выполняем упорядочивание и перенумерацию с учетом нового класса (LifeForm обновится после успешного переноса)
        return self.renumber_all_objects(target_class_override={row_idx: target_class})

    def renumber_all_objects(
        self,
        target_class_override: Optional[Dict[int, str]] = None,
        df: Optional[pd.DataFrame] = None,
        _internal_from_merge: bool = False,
    ) -> Tuple[bool, str]:
        """
        Упорядочивает и перенумеровывает все объекты проекта без пропусков (t_0001.., b_0001..).
        Перемещает и переименовывает соответствующие .las/.laz файлы и фотографии на диске.
        Обновляет DataFrame и немедленно сохраняет .csv, .xlsx, .gpkg с созданием .bak бэкапов.
        """
        self.last_renumber_moves = []
        self.last_renumber_orphans = []
        self.last_renumber_orphan_dir = None

        if df is not None:
            self.sync_from_dataframe(df)

        if self.df.empty:
            return False, "Таблица проекта пуста"

        target_class_override = target_class_override or {}

        # 1. Определение целевого класса для каждой строки
        row_classes = []
        for r in range(len(self.df)):
            if r in target_class_override:
                c = target_class_override[r]
            else:
                c = self.get_class_of_row(r)
            row_classes.append(c)

        # 2. Определение исходного класса для каждой строки
        orig_classes = [self.get_class_of_row(r) for r in range(len(self.df))]

        classes_present = []
        for c in row_classes:
            if c not in classes_present:
                classes_present.append(c)

        # 3. Назначение новых имен (new_stem, new_las_name)
        new_names: Dict[int, str] = {}
        for c in classes_present:
            # Разделяем на уже бывшие в классе c и новые прибывшие в c
            existing_rows = [r for r in range(len(self.df)) if row_classes[r] == c and orig_classes[r] == c]
            new_arrived_rows = [r for r in range(len(self.df)) if row_classes[r] == c and orig_classes[r] != c]

            def get_row_num(r_idx):
                fn = str(self.df.iloc[r_idx].get('FileName', ''))
                m = re.search(r'\d+', fn)
                return int(m.group(0)) if m else r_idx

            existing_rows.sort(key=get_row_num)
            ordered_rows = existing_rows + new_arrived_rows

            for num, r in enumerate(ordered_rows, start=1):
                new_stem = f"{c}_{num:04d}"
                new_names[r] = new_stem

        # 4. Составление плана перемещений файлов
        file_moves: List[Tuple[Path, Path]] = []
        new_row_data: Dict[int, Dict[str, Any]] = {}
        photos_base = self.photos_dir or (self.project_dir / "photos")

        for r in range(len(self.df)):
            row_dict = self.df.iloc[r].to_dict()
            new_stem = new_names[r]
            c = row_classes[r]

            # 4.1 LAS файл
            old_las = self.get_las_path_for_row(row_dict)
            las_ext = old_las.suffix if old_las else ".las"
            new_las_name = f"{new_stem}{las_ext}"
            new_las_path = self.project_dir / c / new_las_name

            if old_las and old_las.exists():
                if old_las.resolve() != new_las_path.resolve():
                    file_moves.append((old_las, new_las_path))
                old_las_bak = old_las.with_suffix(old_las.suffix + '.bak')
                if old_las_bak.exists():
                    new_las_bak = new_las_path.with_suffix(new_las_path.suffix + '.bak')
                    if old_las_bak.resolve() != new_las_bak.resolve():
                        file_moves.append((old_las_bak, new_las_bak))

            # 4.1.1 Окружности ствола из папки Services/
            old_stem_for_rings = (
                old_las.stem if old_las else Path(str(row_dict.get('FileName', '') or '').strip()).stem
            )
            old_rings = self.get_service_rings_for_stem(old_stem_for_rings)
            for ring_key, old_ring_p in old_rings.items():
                spec = _SERVICE_RING_BY_KEY.get(ring_key)
                suffix = spec["suffix"] if spec else ring_key
                if old_ring_p.stem.lower().endswith(f"_{suffix}"):
                    new_ring_name = f"{new_stem}_{suffix}{old_ring_p.suffix}"
                else:
                    new_ring_name = f"{new_stem}{old_ring_p.suffix}"
                new_ring_path = old_ring_p.parent / new_ring_name
                if old_ring_p.resolve() != new_ring_path.resolve():
                    file_moves.append((old_ring_p, new_ring_path))

            # 4.2 Фотографии
            old_photos = self.get_photos_for_row(row_dict)
            new_photos = []
            dest_photo_dir = photos_base / c

            if old_photos:
                mask_base = photos_base / "mask"
                has_mask_dir = mask_base.is_dir()
                dest_mask_dir = (mask_base / c) if has_mask_dir else dest_photo_dir

                def find_candidate_masks(photo_p: Path) -> List[Path]:
                    cands = []
                    p_cls = photo_p.parent.name
                    for ext in ('.png', '.jpg', '.jpeg'):
                        cands.extend([
                            mask_base / p_cls / f"{photo_p.stem}_mask{ext}",
                            mask_base / p_cls / f"{photo_p.stem}{ext}",
                            mask_base / f"{photo_p.stem}_mask{ext}",
                            mask_base / f"{photo_p.stem}{ext}",
                            photo_p.with_name(f"{photo_p.stem}_mask{ext}"),
                        ])
                    return [p for p in cands if p.exists()]

                if len(old_photos) == 1:
                    p_ext = old_photos[0].suffix or ".jpg"
                    new_p = dest_photo_dir / f"{new_stem}{p_ext}"
                    new_photos.append(new_p)
                    if old_photos[0].resolve() != new_p.resolve():
                        file_moves.append((old_photos[0], new_p))

                    p0 = old_photos[0]
                    found_masks = find_candidate_masks(p0)
                    if found_masks:
                        m_cand = found_masks[0]
                        m_ext = m_cand.suffix or ".png"
                        new_mask = dest_mask_dir / f"{new_stem}_mask{m_ext}"
                        if m_cand.resolve() != new_mask.resolve():
                            file_moves.append((m_cand, new_mask))
                else:
                    for p_idx, old_p in enumerate(old_photos, start=1):
                        p_ext = old_p.suffix or ".jpg"
                        new_p = dest_photo_dir / f"{new_stem}_{p_idx}{p_ext}"
                        new_photos.append(new_p)
                        if old_p.resolve() != new_p.resolve():
                            file_moves.append((old_p, new_p))

                        found_masks = find_candidate_masks(old_p)
                        if found_masks:
                            m_cand = found_masks[0]
                            m_ext = m_cand.suffix or ".png"
                            new_mask = dest_mask_dir / f"{new_stem}_{p_idx}_mask{m_ext}"
                            if m_cand.resolve() != new_mask.resolve():
                                file_moves.append((m_cand, new_mask))

            # Относительные пути фото для таблицы
            photos_rel_str = "; ".join([p.relative_to(self.project_dir).as_posix() for p in new_photos]) if new_photos else ""

            target_lf = CLASS_CONFIG.get(c, {}).get('name', str(row_dict.get('LifeForm', '')))
            new_row_data[r] = {
                'FileName': new_las_name,
                'LifeForm': target_lf,
                'photos': photos_rel_str
            }

        # 5. Выполнение перемещений файлов методом двух фаз через temp_dir
        target_csv_chk = self.csv_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.csv")
        target_xlsx_chk = self.xlsx_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.xlsx")
        target_gpkg_chk = self.gpkg_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.gpkg")
        lock_err = self._check_paths_writable(
            [target_csv_chk, target_xlsx_chk if openpyxl is not None else None, target_gpkg_chk if gpd is not None else None, self.camera_meta_path]
        )
        if lock_err:
            return False, lock_err

        if file_moves:
            seen_srcs = set()
            seen_dsts = set()
            dedup_moves: List[Tuple[Path, Path]] = []
            for src, dst in file_moves:
                if not src.exists():
                    continue
                try:
                    src_res = src.resolve()
                    dst_res = dst.resolve()
                except Exception:
                    continue
                if src_res == dst_res:
                    seen_srcs.add(src_res)
                    seen_dsts.add(dst_res)
                    continue
                if src_res in seen_srcs or dst_res in seen_dsts:
                    continue
                seen_srcs.add(src_res)
                seen_dsts.add(dst_res)
                dedup_moves.append((src, dst))
            file_moves = dedup_moves

        if file_moves:
            run_id = uuid.uuid4().hex[:8]
            temp_dir = self.project_dir / f"_tmp_ren_{run_id}"
            temp_dir.mkdir(parents=True, exist_ok=True)
            orphan_dir = self.project_dir / f"_orphans_backup_{run_id}"
            temp_stage: List[Tuple[Path, Path, Path]] = [] # (temp_path, final_dest, orig_src)
            moved_to_dst: List[Tuple[Path, Path]] = []
            moved_orphans: List[Tuple[Path, Path]] = [] # (orphan_bak, orig_dst)

            try:
                # Фаза 1: Перемещение в temp_dir
                for idx, (src, dst) in enumerate(file_moves):
                    tmp_file = temp_dir / f"stage_{idx}_{src.name}"
                    shutil.move(str(src), str(tmp_file))
                    temp_stage.append((tmp_file, dst, src))

                # Фаза 2: Перемещение из temp_dir в финальное место (без удаления неучтённых файлов)
                for tmp_file, dst, src in temp_stage:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.exists():
                        try:
                            rel_dst = dst.relative_to(self.project_dir)
                        except ValueError:
                            rel_dst = Path(dst.name)
                        orphan_bak = orphan_dir / rel_dst
                        orphan_bak.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(dst), str(orphan_bak))
                        moved_orphans.append((orphan_bak, dst))
                    shutil.move(str(tmp_file), str(dst))
                    moved_to_dst.append((dst, src))

                self.last_renumber_moves = list(file_moves)
                self.last_renumber_orphans = list(moved_orphans)
                self.last_renumber_orphan_dir = orphan_dir if moved_orphans else None

            except Exception as e:
                # Аварийный откат в две фазы для исключения коллизий имен
                rollback_failed = False
                rb_stage: List[Tuple[Path, Path]] = []
                for idx, (dst, src) in enumerate(moved_to_dst):
                    if dst.exists():
                        try:
                            rb_tmp = temp_dir / f"rb_{idx}_{dst.name}"
                            shutil.move(str(dst), str(rb_tmp))
                            rb_stage.append((rb_tmp, src))
                        except Exception:
                            rollback_failed = True
                for tmp_file, dst, src in temp_stage:
                    if tmp_file.exists():
                        rb_stage.append((tmp_file, src))
                for tmp_f, orig_src in rb_stage:
                    if tmp_f.exists():
                        try:
                            orig_src.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(tmp_f), str(orig_src))
                        except Exception:
                            rollback_failed = True
                for orphan_bak, orig_dst in reversed(moved_orphans):
                    if orphan_bak.exists() and not orig_dst.exists():
                        try:
                            orig_dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(orphan_bak), str(orig_dst))
                        except Exception:
                            rollback_failed = True
                if orphan_dir.exists():
                    try:
                        if not any(orphan_dir.rglob("*")):
                            shutil.rmtree(str(orphan_dir), ignore_errors=True)
                    except Exception:
                        pass
                has_leftovers = False
                try:
                    has_leftovers = temp_dir.exists() and any(temp_dir.rglob("*"))
                except Exception:
                    has_leftovers = True
                if not rollback_failed and not has_leftovers:
                    shutil.rmtree(str(temp_dir), ignore_errors=True)
                    return False, f"Ошибка при перемещении файлов: {e}"
                return False, (
                    f"Ошибка при перемещении файлов: {e}. "
                    f"Некоторые файлы не удалось вернуть автоматически — они сохранены в {temp_dir}"
                )
            finally:
                try:
                    if temp_dir.exists() and not any(temp_dir.rglob("*")):
                        shutil.rmtree(str(temp_dir), ignore_errors=True)
                except Exception:
                    pass

            # 5.1 Обновление camera_meta при перемещении файлов с раздельными маппингами
            if self.camera_meta and file_moves:
                las_rel_map = {}
                photo_rel_map = {}
                photo_name_map = {}

                def _rel_parts_lower(p: Path) -> List[str]:
                    try:
                        return [part.lower() for part in p.relative_to(self.project_dir).parts]
                    except ValueError:
                        return [part.lower() for part in p.parts]

                for src, dst in file_moves:
                    src_suffix = src.suffix.lower()
                    try:
                        src_rel = src.relative_to(self.project_dir).as_posix()
                        dst_rel = dst.relative_to(self.project_dir).as_posix()
                    except ValueError:
                        src_rel = src.as_posix()
                        dst_rel = dst.as_posix()

                    if src_suffix in ('.las', '.laz'):
                        if 'services' in _rel_parts_lower(src) or 'services' in _rel_parts_lower(dst):
                            continue
                        las_rel_map[src_rel] = dst_rel
                        las_rel_map[src.name] = dst.name
                    elif src_suffix in ('.jpg', '.jpeg', '.png'):
                        is_mask_file = (
                            '_mask' in src.stem.lower()
                            or '_mask' in dst.stem.lower()
                            or 'mask' in _rel_parts_lower(src)
                            or 'mask' in _rel_parts_lower(dst)
                        )
                        if not is_mask_file:
                            photo_rel_map[src_rel] = dst_rel
                            photo_rel_map[src.name] = dst.name
                            photo_rel_map[src.stem] = dst.stem
                            photo_name_map[src.name] = dst.name
                            photo_name_map[src_rel] = dst_rel
                            photo_name_map[src.stem] = dst.stem

                new_camera_meta = {}
                for k, v in self.camera_meta.items():
                    k_norm = str(k).replace('\\', '/')
                    new_k = photo_rel_map.get(k, photo_rel_map.get(k_norm, k))
                    if isinstance(v, dict):
                        new_v = dict(v)
                        if 'image_name' in new_v:
                            img_n = str(new_v['image_name'])
                            img_n_norm = img_n.replace('\\', '/')
                            if img_n in photo_name_map:
                                new_v['image_name'] = photo_name_map[img_n]
                            elif img_n_norm in photo_name_map:
                                new_v['image_name'] = photo_name_map[img_n_norm]
                        if 'las_file' in new_v:
                            curr_las = str(new_v['las_file'])
                            curr_las_norm = curr_las.replace('\\', '/')
                            if curr_las in las_rel_map:
                                new_v['las_file'] = las_rel_map[curr_las]
                            elif curr_las_norm in las_rel_map:
                                new_v['las_file'] = las_rel_map[curr_las_norm]
                        new_camera_meta[new_k] = new_v
                    else:
                        new_camera_meta[new_k] = v

                self.camera_meta = new_camera_meta

                # Сохраняем обновленный camera_meta.json на диск
                target_meta_path = self.camera_meta_path
                if not target_meta_path:
                    cand_cfg = self.project_dir / "photos" / "config"
                    if cand_cfg.is_dir():
                        target_meta_path = cand_cfg / "camera_meta.json"
                    else:
                        target_meta_path = self.project_dir / "camera_meta.json"

                try:
                    import json
                    target_meta_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp_meta = target_meta_path.with_name(f".{target_meta_path.stem}.tmp_{uuid.uuid4().hex[:8]}.json")
                    with open(tmp_meta, 'w', encoding='utf-8') as f:
                        json.dump(self.camera_meta, f, indent=2, ensure_ascii=False)
                    self._atomic_replace_with_backup(tmp_meta, target_meta_path, '.json.bak')
                    self.camera_meta_path = target_meta_path
                except Exception as ex_cm:
                    print(f"Предупреждение: не удалось сохранить обновленный camera_meta.json: {ex_cm}")

        # 6. Обновление DataFrame
        for col in ['FileName', 'LifeForm', 'photos']:
            if col in self.df.columns and self.df[col].dtype != object:
                self.df[col] = self.df[col].astype(object)

        self.last_renumber_row_names = {r: data['FileName'] for r, data in new_row_data.items()}
        for r, data in new_row_data.items():
            idx_label = self.df.index[r]
            self.df.at[idx_label, 'FileName'] = data['FileName']
            self.df.at[idx_label, 'LifeForm'] = data['LifeForm']
            self.df.at[idx_label, 'photos'] = data['photos']

        # Сортировка self.df по порядку классов (CLASS_CONFIG) и номерам FileName с сохранением geometry
        class_keys = list(CLASS_CONFIG.keys())
        class_rank = {c: i for i, c in enumerate(class_keys)}

        def _df_sort_key(row):
            fn = str(row.get('FileName', ''))
            cls_code = detect_class_from_filename(fn)
            rank = class_rank.get(cls_code, 999)
            m = re.search(r'\d+', fn)
            num = int(m.group(0)) if m else 0
            return (rank, num, fn)

        sort_indices = sorted(range(len(self.df)), key=lambda i: _df_sort_key(self.df.iloc[i]))
        self.df = self.df.iloc[sort_indices].reset_index(drop=True)

        # 7. Обновление индексов в памяти
        self._rebuild_indexes()

        # 8. Сохранение обновленной таблицы во все форматы (.csv, .xlsx, .gpkg)
        ok, msg = self.save_changes(self.df)
        if not ok:
            return False, f"Файлы перемещены, но ошибка при сохранении таблиц: {msg}"

        if not _internal_from_merge:
            self.merge_undo_stack.clear()

        return True, f"Успешно перенумеровано {len(self.df)} объектов. {msg}"

    def merge_parts(
        self,
        row_indices: List[int],
        target_class: str = 't',
        primary_row: Optional[int] = None,
        keep_all_photos: bool = True,
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Объединяет несколько частей из раздела 'p' (папка p/) в одно облако точек,
        сохраняя исходные файлы в скрытой резервной папке .vision_merged_backup_*,
        пересчитывает высоту/крону/координаты и переносит итог в target_class.
        Возвращает (ok, message, result_filename).
        """
        target_class = str(target_class or 't').strip().lower()
        if target_class not in CLASS_CONFIG:
            return False, f"Неизвестный целевой раздел '{target_class}'.", None

        unique_rows: List[int] = []
        seen_r = set()
        for r in (row_indices or []):
            ri = int(r)
            if ri not in seen_r:
                seen_r.add(ri)
                unique_rows.append(ri)

        if len(unique_rows) < 2:
            return False, "Для объединения выберите минимум 2 части из раздела «Часть (p/)».", None

        for r in unique_rows:
            if r < 0 or r >= len(self.df):
                return False, f"Некорректный индекс строки: {r}.", None
            if self.get_class_of_row(r) != 'p':
                fn_bad = str(self.df.iloc[r].get('FileName', '') or f"строка {r + 1}")
                return (
                    False,
                    f"Объект «{fn_bad}» не относится к разделу «Часть (p/)». "
                    "Объединять можно только объекты из папки p/.",
                    None,
                )

        if primary_row is None:
            primary_row = unique_rows[0]
        else:
            primary_row = int(primary_row)
            if primary_row not in seen_r:
                return False, "Основная часть должна входить в список объединяемых строк.", None

        secondary_rows = [r for r in unique_rows if r != primary_row]
        ordered_rows = [primary_row] + secondary_rows

        las_by_row: Dict[int, Path] = {}
        for r in ordered_rows:
            row_dict = self.df.iloc[r].to_dict()
            las_p = self.get_las_path_for_row(row_dict)
            if not las_p or not las_p.is_file():
                fn_miss = str(row_dict.get('FileName', '') or f"строка {r + 1}")
                return False, f"Файл облака точек для части «{fn_miss}» не найден на диске.", None
            las_by_row[r] = las_p

        primary_las = las_by_row[primary_row]
        secondary_las_paths = [las_by_row[r] for r in secondary_rows]

        target_csv_chk = self.csv_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.csv")
        target_xlsx_chk = (
            self.xlsx_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.xlsx")
            if openpyxl is not None
            else None
        )
        target_gpkg_chk = (
            self.gpkg_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.gpkg")
            if gpd is not None
            else None
        )
        lock_err = self._check_paths_writable(
            [target_csv_chk, target_xlsx_chk, target_gpkg_chk, self.camera_meta_path, primary_las]
            + secondary_las_paths
        )
        if lock_err:
            return False, lock_err, None

        uid = uuid.uuid4().hex[:8]
        tmp_merged = primary_las.with_name(
            f".{primary_las.stem}.tmp_merge_{uid}{primary_las.suffix}"
        )
        try:
            total_pts = merge_las_files([las_by_row[r] for r in ordered_rows], tmp_merged)
        except Exception as e:
            try:
                tmp_merged.unlink(missing_ok=True)
            except OSError:
                pass
            return False, f"Не удалось объединить облака точек: {e}", None

        # Сбор фотографий и кандидатов масок до перемещения файлов
        primary_dict = self.df.iloc[primary_row].to_dict()
        merged_photos: List[Path] = []
        seen_photo_keys = set()

        def _add_photo_unique(p: Path):
            try:
                key = str(p.resolve()).lower()
            except OSError:
                key = str(p).lower()
            if key not in seen_photo_keys:
                seen_photo_keys.add(key)
                merged_photos.append(p)

        for p in self.get_photos_for_row(primary_dict):
            _add_photo_unique(p)

        photos_base = self.photos_dir or (self.project_dir / "photos")
        mask_base = photos_base / "mask"
        secondary_discard_files: List[Path] = []

        for r in secondary_rows:
            r_dict = self.df.iloc[r].to_dict()
            sec_photos = self.get_photos_for_row(r_dict)
            if keep_all_photos:
                for p in sec_photos:
                    _add_photo_unique(p)
            else:
                for p in sec_photos:
                    try:
                        key = str(p.resolve()).lower()
                    except OSError:
                        key = str(p).lower()
                    if key not in seen_photo_keys:
                        secondary_discard_files.append(p)
                        p_cls = p.parent.name
                        for ext in ('.png', '.jpg', '.jpeg'):
                            for cand in (
                                mask_base / p_cls / f"{p.stem}_mask{ext}",
                                mask_base / p_cls / f"{p.stem}{ext}",
                                mask_base / f"{p.stem}_mask{ext}",
                                mask_base / f"{p.stem}{ext}",
                                p.with_name(f"{p.stem}_mask{ext}"),
                            ):
                                if cand.is_file() and cand not in secondary_discard_files:
                                    secondary_discard_files.append(cand)

        backup_dir = self.project_dir / f".vision_merged_backup_{time.strftime('%Y%m%d_%H%M%S')}_{uid}"
        moved_to_backup: List[Tuple[Path, Path]] = []  # (src_orig, dst_in_backup)
        primary_backup_copy: Optional[Path] = None
        primary_replaced = False
        orig_df = self.df.copy(deep=True)
        orig_camera_meta = copy.deepcopy(self.camera_meta)
        orig_camera_meta_path = self.camera_meta_path
        orig_had_camera_meta_file = bool(self.camera_meta_path and self.camera_meta_path.is_file())
        source_filenames = [
            str(self.df.iloc[r].get('FileName', '') or f"строка {r + 1}").strip()
            for r in ordered_rows
        ]
        primary_filename = source_filenames[0]

        def _move_to_backup(src_p: Path):
            if not src_p.exists():
                return
            try:
                rel = src_p.relative_to(self.project_dir)
            except ValueError:
                rel = Path(src_p.name)
            dst_b = backup_dir / rel
            dst_b.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src_p), str(dst_b))
            moved_to_backup.append((src_p, dst_b))

        def _rollback_backup():
            if primary_replaced and primary_backup_copy is not None and primary_backup_copy.is_file():
                try:
                    primary_las.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(primary_backup_copy), str(primary_las))
                except Exception:
                    pass
            for orig_s, b_dst in reversed(moved_to_backup):
                if b_dst.exists():
                    try:
                        orig_s.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(b_dst), str(orig_s))
                    except Exception:
                        pass
            try:
                if backup_dir.exists():
                    shutil.rmtree(str(backup_dir), ignore_errors=True)
            except Exception:
                pass
            self.df = orig_df
            self.camera_meta = orig_camera_meta
            self.camera_meta_path = orig_camera_meta_path
            self._rebuild_indexes()

        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            try:
                rel_prim = primary_las.relative_to(self.project_dir)
            except ValueError:
                rel_prim = Path(primary_las.name)
            primary_backup_copy = backup_dir / rel_prim
            primary_backup_copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(primary_las), str(primary_backup_copy))

            prim_bak = primary_las.with_suffix(primary_las.suffix + '.bak')
            if prim_bak.is_file():
                _move_to_backup(prim_bak)

            os.replace(str(tmp_merged), str(primary_las))
            primary_replaced = True

            for sec_las in secondary_las_paths:
                _move_to_backup(sec_las)
                sec_bak = sec_las.with_suffix(sec_las.suffix + '.bak')
                if sec_bak.is_file():
                    _move_to_backup(sec_bak)

            for disc_p in secondary_discard_files:
                _move_to_backup(disc_p)

            seen_sec_ring_keys = set()
            for r in secondary_rows:
                r_dict = self.df.iloc[r].to_dict()
                stems = []
                sec_las_p = las_by_row.get(r)
                if sec_las_p is not None:
                    stems.append(sec_las_p.stem)
                fn_stem = Path(str(r_dict.get('FileName', '') or '').strip()).stem
                if fn_stem and fn_stem not in stems:
                    stems.append(fn_stem)
                for st in stems:
                    for ring_p in self.get_service_rings_for_stem(st).values():
                        try:
                            rk = str(ring_p.resolve()).lower()
                        except OSError:
                            rk = str(ring_p).lower()
                        if rk not in seen_sec_ring_keys:
                            seen_sec_ring_keys.add(rk)
                            _move_to_backup(ring_p)

            # Объединение атрибутов в основной строке
            prim_label = self.df.index[primary_row]
            for text_col in ('Species', 'Status', 'Habitus', 'Crown_Defects', 'Stem_Defects'):
                if text_col not in self.df.columns:
                    continue
                curr_v = str(self.df.at[prim_label, text_col] or '').strip()
                if curr_v.lower() in ('nan', 'none'):
                    curr_v = ''
                if not curr_v:
                    for sr in secondary_rows:
                        cand_v = str(self.df.iloc[sr].get(text_col, '') or '').strip()
                        if cand_v and cand_v.lower() not in ('nan', 'none'):
                            if self.df[text_col].dtype != object:
                                self.df[text_col] = self.df[text_col].astype(object)
                            self.df.at[prim_label, text_col] = cand_v
                            break

            if 'Comment' in self.df.columns:
                comments: List[str] = []
                for rr in ordered_rows:
                    cv = str(self.df.iloc[rr].get('Comment', '') or '').strip()
                    if cv and cv.lower() not in ('nan', 'none') and cv not in comments:
                        comments.append(cv)
                if comments:
                    if self.df['Comment'].dtype != object:
                        self.df['Comment'] = self.df['Comment'].astype(object)
                    self.df.at[prim_label, 'Comment'] = "; ".join(comments)

            if 'Diam_cm' in self.df.columns:
                d_prim = _safe_float(self.df.at[prim_label, 'Diam_cm'], 0.0)
                if d_prim <= 0.0:
                    d_cands = [_safe_float(self.df.iloc[sr].get('Diam_cm', 0.0), 0.0) for sr in secondary_rows]
                    best_d = max(d_cands) if d_cands else 0.0
                    if best_d > 0.0:
                        self.df.at[prim_label, 'Diam_cm'] = best_d

            def _valid_latlon(lat_v, lon_v) -> bool:
                la = self._safe_coord_float(lat_v)
                lo = self._safe_coord_float(lon_v)
                return bool(
                    la is not None and lo is not None
                    and abs(la) <= 90.0 and abs(lo) <= 180.0
                    and not (abs(la) < 1e-9 and abs(lo) < 1e-9)
                )

            if 'Lat' in self.df.columns and 'Lon' in self.df.columns:
                if not _valid_latlon(self.df.at[prim_label, 'Lat'], self.df.at[prim_label, 'Lon']):
                    for sr in secondary_rows:
                        sla = self.df.iloc[sr].get('Lat')
                        slo = self.df.iloc[sr].get('Lon')
                        if _valid_latlon(sla, slo):
                            self.df.at[prim_label, 'Lat'] = sla
                            self.df.at[prim_label, 'Lon'] = slo
                            if 'geometry' in self.df.columns:
                                self.df.at[prim_label, 'geometry'] = self.df.iloc[sr].get('geometry')
                            break

            if 'photos' in self.df.columns:
                if self.df['photos'].dtype != object:
                    self.df['photos'] = self.df['photos'].astype(object)
                if merged_photos:
                    rel_list = []
                    for ph in merged_photos:
                        try:
                            rel_list.append(ph.relative_to(self.project_dir).as_posix())
                        except ValueError:
                            rel_list.append(ph.as_posix())
                    self.df.at[prim_label, 'photos'] = "; ".join(rel_list)
                else:
                    self.df.at[prim_label, 'photos'] = ""

            if 'LifeForm' in self.df.columns:
                if self.df['LifeForm'].dtype != object:
                    self.df['LifeForm'] = self.df['LifeForm'].astype(object)
                self.df.at[prim_label, 'LifeForm'] = CLASS_CONFIG[target_class]['name']

            drop_labels = [self.df.index[sr] for sr in secondary_rows]
            self.df = self.df.drop(index=drop_labels).reset_index(drop=True)
            rem_before = sum(1 for sr in secondary_rows if sr < primary_row)
            new_primary_idx = primary_row - rem_before

            self._rebuild_indexes()
            self.recalculate_row_geometry_from_las(new_primary_idx, only_missing=False)

            ok_ren, msg_ren = self.renumber_all_objects(
                target_class_override={new_primary_idx: target_class},
                _internal_from_merge=True,
            )
            if not ok_ren:
                _rollback_backup()
                return False, msg_ren, None

            result_filename = (
                getattr(self, "last_renumber_row_names", {}).get(new_primary_idx)
                or primary_las.name
            )
            self.merge_undo_stack.append({
                "uid": uid,
                "result_filename": result_filename,
                "source_filenames": list(source_filenames),
                "primary_filename": primary_filename,
                "target_class": target_class,
                "backup_dir": backup_dir,
                "primary_las_orig": primary_las,
                "primary_backup_copy": primary_backup_copy,
                "moved_to_backup": list(moved_to_backup),
                "renumber_moves": list(self.last_renumber_moves),
                "renumber_orphans": list(self.last_renumber_orphans),
                "renumber_orphan_dir": self.last_renumber_orphan_dir,
                "orig_df": orig_df,
                "post_merge_df": self.df.copy(deep=True),
                "orig_camera_meta": orig_camera_meta,
                "orig_camera_meta_path": orig_camera_meta_path,
                "orig_had_camera_meta_file": orig_had_camera_meta_file,
            })
            return (
                True,
                f"Объединено частей: {len(unique_rows)} ({total_pts:,} тчк) → {result_filename}. "
                f"Исходные файлы сохранены в {backup_dir.name}. "
                f"Можно отменить через Ctrl+Z или «Отменить объединение».",
                result_filename,
            )
        except Exception as e:
            _rollback_backup()
            return False, f"Ошибка при объединении частей: {e}", None
        finally:
            try:
                tmp_merged.unlink(missing_ok=True)
            except OSError:
                pass

    def can_undo_merge(self) -> bool:
        """Возвращает True, если в стеке есть объединение частей для отмены."""
        return bool(self.merge_undo_stack)

    def peek_merge_undo_info(self) -> Optional[Dict[str, Any]]:
        """Возвращает краткие сведения о последнем объединении частей (без извлечения из стека)."""
        if not self.merge_undo_stack:
            return None
        rec = self.merge_undo_stack[-1]
        return {
            "result_filename": rec["result_filename"],
            "source_filenames": list(rec["source_filenames"]),
            "primary_filename": rec["primary_filename"],
            "target_class": rec["target_class"],
            "backup_dir": rec["backup_dir"],
            "stack_depth": len(self.merge_undo_stack),
        }

    def has_df_changed_since_last_merge(self, current_df: Optional[pd.DataFrame] = None) -> bool:
        """Проверяет, изменялись ли табличные данные после последнего объединения частей."""
        if not self.merge_undo_stack:
            return False
        post_df = self.merge_undo_stack[-1].get("post_merge_df")
        cur_df = self.df if current_df is None else current_df
        if post_df is None or cur_df is None:
            return False
        p_cmp = post_df.drop(columns=['geometry'], errors='ignore').reset_index(drop=True)
        c_cmp = cur_df.drop(columns=['geometry'], errors='ignore').reset_index(drop=True)
        if list(p_cmp.columns) != list(c_cmp.columns) or len(p_cmp) != len(c_cmp):
            return True

        def _norm_col(s: pd.Series) -> List[str]:
            out: List[str] = []
            for v in s.tolist():
                if v is None:
                    out.append("")
                    continue
                try:
                    if pd.isna(v):
                        out.append("")
                        continue
                except (TypeError, ValueError):
                    pass
                out.append(str(v).strip())
            return out

        for col in p_cmp.columns:
            if _norm_col(p_cmp[col]) != _norm_col(c_cmp[col]):
                return True
        return False

    def undo_last_merge(self) -> Tuple[bool, str, List[str]]:
        """
        Полностью откатывает последнее объединение частей:
        1) возвращает файлы после перенумерации в две фазы;
        2) восстанавливает исходные .las/.laz, фото, маски и Services/ из .vision_merged_backup_*;
        3) восстанавливает camera_meta.json и таблицы CSV / Excel / GeoPackage;
        4) удаляет опустевшую резервную папку.
        Возвращает (ok, message, restored_source_filenames).
        """
        if not self.merge_undo_stack:
            return False, "Нет объединений частей для отмены.", []

        rec = self.merge_undo_stack[-1]
        backup_dir: Path = rec["backup_dir"]
        primary_las_orig: Path = rec["primary_las_orig"]
        primary_backup_copy: Path = rec["primary_backup_copy"]
        moved_to_backup: List[Tuple[Path, Path]] = rec["moved_to_backup"]
        renumber_moves: List[Tuple[Path, Path]] = rec["renumber_moves"]
        renumber_orphans: List[Tuple[Path, Path]] = rec["renumber_orphans"]
        renumber_orphan_dir: Optional[Path] = rec["renumber_orphan_dir"]
        source_filenames: List[str] = list(rec["source_filenames"])

        # Предварительная проверка наличия резервной копии и файлов на диске
        if not backup_dir.is_dir() or not primary_backup_copy.is_file():
            return (
                False,
                f"Не найдена резервная копия объединения ({backup_dir.name}). Откат невозможен.",
                [],
            )
        missing_backup = [str(b_dst.name) for _orig_s, b_dst in moved_to_backup if not b_dst.exists()]
        if missing_backup:
            return (
                False,
                f"В резервной копии {backup_dir.name} отсутствуют файлы: {', '.join(missing_backup[:5])}.",
                [],
            )
        missing_ren = [str(dst.name) for _src, dst in renumber_moves if not dst.exists()]
        if missing_ren:
            return (
                False,
                f"Не найдены перемещённые после объединения файлы: {', '.join(missing_ren[:5])}.",
                [],
            )

        target_csv_chk = self.csv_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.csv")
        target_xlsx_chk = (
            self.xlsx_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.xlsx")
            if openpyxl is not None
            else None
        )
        target_gpkg_chk = (
            self.gpkg_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.gpkg")
            if gpd is not None
            else None
        )
        chk_paths: List[Optional[Path]] = [
            target_csv_chk,
            target_xlsx_chk,
            target_gpkg_chk,
            rec["orig_camera_meta_path"] if rec["orig_had_camera_meta_file"] else None,
        ]
        chk_paths.extend(dst for _src, dst in renumber_moves)
        if primary_las_orig.exists():
            chk_paths.append(primary_las_orig)
        lock_err = self._check_paths_writable(chk_paths)
        if lock_err:
            return False, lock_err, []

        undo_uid = uuid.uuid4().hex[:8]
        temp_dir = self.project_dir / f"_tmp_undo_merge_{undo_uid}"
        temp_dir.mkdir(parents=True, exist_ok=True)

        # Фаза A: откат перенумерации в две фазы (без коллизий циклических переименований)
        staged_a: List[Tuple[Path, Path, Path]] = []  # (tmp_file, orig_src, cur_dst)
        restored_a: List[Tuple[Path, Path]] = []      # (orig_src, cur_dst)
        restored_orphans: List[Tuple[Path, Path]] = []  # (orig_dst, orphan_bak)

        def _rollback_phase_a():
            rb_stage: List[Tuple[Path, Path]] = []
            for idx, (orig_src, cur_dst) in enumerate(restored_a):
                if orig_src.exists():
                    try:
                        rb_tmp = temp_dir / f"rba_{idx}_{orig_src.name}"
                        shutil.move(str(orig_src), str(rb_tmp))
                        rb_stage.append((rb_tmp, cur_dst))
                    except Exception:
                        pass
            for tmp_f, _orig_src, cur_dst in staged_a:
                if tmp_f.exists():
                    rb_stage.append((tmp_f, cur_dst))
            for tmp_f, cur_dst in rb_stage:
                if tmp_f.exists():
                    try:
                        cur_dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(tmp_f), str(cur_dst))
                    except Exception:
                        pass
            for orig_dst, orphan_bak in reversed(restored_orphans):
                if orig_dst.exists() and not orphan_bak.exists():
                    try:
                        orphan_bak.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(orig_dst), str(orphan_bak))
                    except Exception:
                        pass

        try:
            for idx, (orig_src, cur_dst) in enumerate(renumber_moves):
                tmp_file = temp_dir / f"stage_{idx}_{cur_dst.name}"
                shutil.move(str(cur_dst), str(tmp_file))
                staged_a.append((tmp_file, orig_src, cur_dst))

            for tmp_file, orig_src, cur_dst in staged_a:
                orig_src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_file), str(orig_src))
                restored_a.append((orig_src, cur_dst))

            for orphan_bak, orig_dst in reversed(renumber_orphans):
                if orphan_bak.exists():
                    orig_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(orphan_bak), str(orig_dst))
                    restored_orphans.append((orig_dst, orphan_bak))
            if renumber_orphan_dir is not None and renumber_orphan_dir.exists():
                try:
                    if not any(p.is_file() for p in renumber_orphan_dir.rglob("*")):
                        shutil.rmtree(str(renumber_orphan_dir), ignore_errors=True)
                except Exception:
                    pass
        except Exception as e:
            _rollback_phase_a()
            try:
                if temp_dir.exists() and not any(temp_dir.rglob("*")):
                    shutil.rmtree(str(temp_dir), ignore_errors=True)
            except Exception:
                pass
            return False, f"Ошибка отката файлов перенумерации: {e}", []

        # Фаза B: восстановление исходных файлов из .vision_merged_backup_*
        merged_discard_path: Optional[Path] = None
        primary_restored_from_b = False
        restored_b: List[Tuple[Path, Path]] = []  # (orig_src, b_dst)

        try:
            if primary_las_orig.exists():
                merged_discard_path = temp_dir / f"merged_discard_{primary_las_orig.name}"
                shutil.move(str(primary_las_orig), str(merged_discard_path))

            primary_las_orig.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(primary_backup_copy), str(primary_las_orig))
            primary_restored_from_b = True

            for orig_src, b_dst in reversed(moved_to_backup):
                if b_dst.exists():
                    orig_src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(b_dst), str(orig_src))
                    restored_b.append((orig_src, b_dst))
        except Exception as e:
            # Откат Фазы B и повторное применение Фазы A вперёд
            for orig_src, b_dst in reversed(restored_b):
                if orig_src.exists():
                    try:
                        b_dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(orig_src), str(b_dst))
                    except Exception:
                        pass
            if primary_restored_from_b and primary_las_orig.exists():
                try:
                    primary_backup_copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(primary_las_orig), str(primary_backup_copy))
                except Exception:
                    pass
            if merged_discard_path is not None and merged_discard_path.exists():
                try:
                    primary_las_orig.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(merged_discard_path), str(primary_las_orig))
                except Exception:
                    pass
            staged_a = []
            _rollback_phase_a()
            return False, f"Ошибка восстановления исходных файлов из резервной копии: {e}", []

        # Успешно восстановили все файлы — удаляем временную папку и опустевший backup_dir
        try:
            if temp_dir.exists():
                shutil.rmtree(str(temp_dir), ignore_errors=True)
        except Exception:
            pass
        try:
            if backup_dir.exists() and not any(p.is_file() for p in backup_dir.rglob("*")):
                shutil.rmtree(str(backup_dir), ignore_errors=True)
        except Exception:
            pass

        # Фаза C: восстановление camera_meta и camera_meta.json
        self.camera_meta = copy.deepcopy(rec["orig_camera_meta"])
        orig_cm_path: Optional[Path] = rec["orig_camera_meta_path"]
        if rec["orig_had_camera_meta_file"] and orig_cm_path is not None:
            try:
                orig_cm_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_meta = orig_cm_path.with_name(f".{orig_cm_path.stem}.tmp_{uuid.uuid4().hex[:8]}.json")
                with open(tmp_meta, 'w', encoding='utf-8') as f:
                    json.dump(self.camera_meta, f, indent=2, ensure_ascii=False)
                self._atomic_replace_with_backup(tmp_meta, orig_cm_path, '.json.bak')
                self.camera_meta_path = orig_cm_path
            except Exception as ex_cm:
                print(f"Предупреждение: не удалось восстановить camera_meta.json: {ex_cm}")
        else:
            self.camera_meta_path = orig_cm_path

        # Фаза D: восстановление таблицы, индексов и сохранение CSV / XLSX / GPKG
        self.df = rec["orig_df"].copy(deep=True)
        self._rebuild_indexes()
        ok_save, msg_save = self.save_changes(self.df)
        self.merge_undo_stack.pop()

        if not ok_save:
            return (
                False,
                f"Файлы восстановлены, но ошибка при сохранении таблиц: {msg_save}",
                source_filenames,
            )

        return (
            True,
            f"Объединение {rec['result_filename']} отменено: восстановлены {', '.join(source_filenames)}. {msg_save}",
            source_filenames,
        )

    def _check_paths_writable(self, paths: List[Optional[Path]]) -> Optional[str]:
        """Проверяет доступность существующих файлов для записи до изменения данных на диске."""
        for p in paths:
            if p is None:
                continue
            try:
                path_obj = Path(p)
                if path_obj.exists() and path_obj.is_file():
                    with open(path_obj, 'r+b'):
                        pass
            except (PermissionError, OSError):
                return (
                    f"Файл '{Path(p).name}' заблокирован другой программой "
                    f"(например, Excel или QGIS). Закройте его и повторите попытку."
                )
        return None

    @staticmethod
    def _atomic_replace_with_backup(src_tmp: Path, dst: Path, bak_suffix: str) -> None:
        """Создаёт резервную копию существующего файла и атомарно заменяет его временным."""
        if dst.exists():
            shutil.copy2(str(dst), str(dst.with_suffix(bak_suffix)))
        os.replace(str(src_tmp), str(dst))
        if dst.suffix.lower() == '.gpkg':
            for sidecar in (f"{dst.name}-wal", f"{dst.name}-shm", f"{dst.name}-journal"):
                try:
                    dst.with_name(sidecar).unlink(missing_ok=True)
                except OSError:
                    pass

    def save_changes(self, updated_df: pd.DataFrame) -> Tuple[bool, str]:
        """Атомарно сохраняет обновлённую таблицу во все существующие форматы проекта (.csv, .xlsx, .gpkg)."""
        messages = []
        staged: List[Tuple[Path, Path, str, str]] = []
        try:
            export_df = updated_df.drop(columns=['geometry'], errors='ignore')
            uid = uuid.uuid4().hex[:8]

            target_csv = self.csv_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.csv")
            target_xlsx = (
                self.xlsx_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.xlsx")
                if openpyxl is not None
                else None
            )

            target_gpkg = None
            has_existing_gpkg = self.gpkg_path is not None and self.gpkg_path.exists()
            has_crs_and_geom = self.crs is not None and 'geometry' in updated_df.columns
            if gpd is not None and (has_existing_gpkg or has_crs_and_geom):
                target_gpkg = self.gpkg_path or (self.project_dir / f"{self.project_dir.name}_Tree_WGS.gpkg")

            lock_err = self._check_paths_writable([target_csv, target_xlsx, target_gpkg])
            if lock_err:
                return False, lock_err

            # 1. Подготовка временного CSV
            tmp_csv = target_csv.with_name(f".{target_csv.stem}.tmp_{uid}.csv")
            export_df.to_csv(tmp_csv, index=False, encoding='utf-8-sig')
            staged.append((tmp_csv, target_csv, '.csv.bak', 'CSV'))

            # 2. Подготовка временного XLSX
            if target_xlsx is not None:
                tmp_xlsx = target_xlsx.with_name(f".{target_xlsx.stem}.tmp_{uid}.xlsx")
                with pd.ExcelWriter(tmp_xlsx, engine='openpyxl') as writer:
                    export_df.to_excel(writer, sheet_name='Tree', index=False)
                staged.append((tmp_xlsx, target_xlsx, '.xlsx.bak', 'Excel'))

            # 3. Подготовка временного GPKG (без предварительного удаления оригинала)
            if target_gpkg is not None:
                crs_to_use = self.crs
                if crs_to_use is None and 'WGS' in target_gpkg.name:
                    crs_to_use = "EPSG:4326"

                gdf_to_save = None
                if 'geometry' in updated_df.columns:
                    geom_series = updated_df['geometry']
                    if geom_series is not None and len(geom_series) > 0:
                        has_wkt_str = geom_series.apply(lambda v: isinstance(v, str)).any()
                        if has_wkt_str:
                            try:
                                import shapely.wkt
                                geom_series = geom_series.apply(
                                    lambda v: shapely.wkt.loads(v)
                                    if isinstance(v, str) and v.strip().upper().startswith(('POINT', 'POLYGON', 'LINESTRING', 'MULTI', 'GEOMETRYCOLLECTION'))
                                    else (None if isinstance(v, str) else v)
                                )
                            except Exception:
                                pass
                    gdf_to_save = gpd.GeoDataFrame(updated_df, geometry=geom_series, crs=crs_to_use)
                elif target_gpkg.exists():
                    layer_to_read = getattr(self, 'gpkg_layer_name', None) or 'Tree'
                    try:
                        orig_gdf = gpd.read_file(target_gpkg, layer=layer_to_read)
                    except Exception:
                        orig_gdf = gpd.read_file(target_gpkg)
                    gpkg_crs = orig_gdf.crs or crs_to_use
                    if gpkg_crs is None and 'WGS' in target_gpkg.name:
                        gpkg_crs = "EPSG:4326"
                    if 'FileName' in orig_gdf.columns and 'FileName' in export_df.columns:
                        from collections import deque
                        fn_to_geoms: Dict[str, deque] = {}
                        for fn_val, g_val in zip(orig_gdf['FileName'].astype(str), orig_gdf.geometry):
                            fn_to_geoms.setdefault(fn_val.strip().lower(), deque()).append(g_val)
                        aligned_geom = []
                        for fn_val in export_df['FileName'].astype(str):
                            q = fn_to_geoms.get(fn_val.strip().lower())
                            aligned_geom.append(q.popleft() if q else None)
                        if any(g is not None for g in aligned_geom):
                            gdf_to_save = gpd.GeoDataFrame(export_df, geometry=aligned_geom, crs=gpkg_crs)
                        elif len(orig_gdf) == len(export_df):
                            gdf_to_save = gpd.GeoDataFrame(export_df, geometry=orig_gdf.geometry.values, crs=gpkg_crs)
                        else:
                            gdf_to_save = gpd.GeoDataFrame(export_df, geometry=[None] * len(export_df), crs=gpkg_crs)
                    elif len(orig_gdf) == len(export_df):
                        gdf_to_save = gpd.GeoDataFrame(export_df, geometry=orig_gdf.geometry.values, crs=gpkg_crs)
                    else:
                        gdf_to_save = gpd.GeoDataFrame(export_df, geometry=[None] * len(export_df), crs=gpkg_crs)

                if gdf_to_save is not None:
                    if gdf_to_save.crs is None and 'WGS' in target_gpkg.name:
                        gdf_to_save = gdf_to_save.set_crs("EPSG:4326")
                    tmp_gpkg = target_gpkg.with_name(f".{target_gpkg.stem}.tmp_{uid}.gpkg")
                    layer_to_write = getattr(self, 'gpkg_layer_name', None) or 'Tree'
                    with warnings.catch_warnings():
                        warnings.filterwarnings("ignore", message=r".*'crs' was not provided.*", category=UserWarning)
                        gdf_to_save.to_file(str(tmp_gpkg), driver='GPKG', layer=layer_to_write)
                    staged.append((tmp_gpkg, target_gpkg, '.gpkg.bak', 'GPKG'))

            # Все временные файлы успешно записаны — атомарно подменяем оригиналы с созданием .bak
            for tmp_p, dst_p, bak_ext, label in staged:
                self._atomic_replace_with_backup(tmp_p, dst_p, bak_ext)
                if label == 'CSV':
                    self.csv_path = dst_p
                elif label == 'Excel':
                    self.xlsx_path = dst_p
                elif label == 'GPKG':
                    self.gpkg_path = dst_p
                messages.append(label)

            self.df = updated_df.copy()
            return True, f"Успешно сохранены файлы: {', '.join(messages)}"
        except Exception as e:
            for tmp_p, _dst_p, _bak, _lbl in staged:
                try:
                    tmp_p.unlink(missing_ok=True)
                except Exception:
                    pass
            return False, f"Ошибка при сохранении: {str(e)}"

    @staticmethod
    def _safe_coord_float(val: Any) -> Optional[float]:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return None
        try:
            s = str(val).replace(',', '.').strip()
            if not s or s.lower() in ('nan', 'none'):
                return None
            res = float(s)
            return res if np.isfinite(res) else None
        except (ValueError, TypeError):
            return None

    def get_map_points(self, df: Optional[pd.DataFrame] = None) -> Tuple[List[Dict[str, Any]], str]:
        """
        Возвращает список точечных объектов для мини-карты в WGS84 (EPSG:4326)
        с приоритетом геометрии из GeoPackage (.gpkg) и резервным использованием Lat/Lon из таблицы.
        """
        target_df = df if df is not None else self.df
        if target_df is None or target_df.empty:
            return [], "Нет объектов"

        n_rows = len(target_df)
        row_geoms: List[Any] = [None] * n_rows
        crs_to_use = self.crs
        used_gpkg_source = False

        if 'geometry' in target_df.columns:
            raw_geoms = target_df['geometry'].tolist()
            for i, g in enumerate(raw_geoms):
                if isinstance(g, str) and g.strip():
                    try:
                        import shapely.wkt
                        g = shapely.wkt.loads(g)
                    except Exception:
                        g = None
                if g is not None and not getattr(g, 'is_empty', True):
                    row_geoms[i] = g
            if self.gpkg_path is not None and self.gpkg_path.exists() and any(g is not None for g in row_geoms):
                used_gpkg_source = True

        if not any(g is not None for g in row_geoms) and self.gpkg_path is not None and self.gpkg_path.exists() and gpd is not None:
            try:
                gdf = gpd.read_file(self.gpkg_path)
                crs_to_use = gdf.crs or crs_to_use
                if 'geometry' in gdf.columns and not gdf.empty:
                    assigned = False
                    if 'FileName' in gdf.columns and 'FileName' in target_df.columns:
                        g_map = dict(zip(gdf['FileName'].astype(str), gdf.geometry))
                        mapped = [g_map.get(str(fn), None) for fn in target_df['FileName']]
                        if any(g is not None for g in mapped):
                            row_geoms = mapped
                            assigned = True
                    if not assigned and len(gdf) == n_rows:
                        row_geoms = list(gdf.geometry.values)
                        assigned = True
                    if assigned and any(g is not None for g in row_geoms):
                        used_gpkg_source = True
            except Exception:
                pass

        # Перепроецирование в EPSG:4326 при необходимости
        gpkg_latlon: Dict[int, Tuple[float, float]] = {}
        valid_pairs = [(i, g) for i, g in enumerate(row_geoms) if g is not None and not getattr(g, 'is_empty', True)]
        if valid_pairs:
            valid_indices = [p[0] for p in valid_pairs]
            valid_geoms = [p[1] for p in valid_pairs]
            if gpd is not None and crs_to_use is not None:
                try:
                    gs = gpd.GeoSeries(valid_geoms, crs=crs_to_use)
                    if str(gs.crs).upper() not in ('EPSG:4326', 'WGS84', 'OGC:CRS84'):
                        gs = gs.to_crs("EPSG:4326")
                    valid_geoms = list(gs.values)
                except Exception:
                    pass

            for idx_row, geom in zip(valid_indices, valid_geoms):
                try:
                    if geom is None or geom.is_empty:
                        continue
                    pt = geom if geom.geom_type == 'Point' else geom.centroid
                    lon = float(pt.x)
                    lat = float(pt.y)
                    if not (np.isfinite(lat) and np.isfinite(lon)):
                        continue
                    if abs(lat) <= 90.0 and abs(lon) <= 180.0 and not (abs(lat) < 1e-9 and abs(lon) < 1e-9):
                        gpkg_latlon[idx_row] = (lat, lon)
                except Exception:
                    continue

        points: List[Dict[str, Any]] = []
        used_fallback = False

        for r in range(n_rows):
            row = target_df.iloc[r]
            latlon = gpkg_latlon.get(r)
            if latlon is None:
                lat_v = self._safe_coord_float(row.get('Lat'))
                lon_v = self._safe_coord_float(row.get('Lon'))
                if (
                    lat_v is not None
                    and lon_v is not None
                    and abs(lat_v) <= 90.0
                    and abs(lon_v) <= 180.0
                    and not (abs(lat_v) < 1e-9 and abs(lon_v) < 1e-9)
                ):
                    latlon = (lat_v, lon_v)
                    used_fallback = True
            if latlon is None:
                continue

            fn = str(row.get('FileName', '') or '').strip()
            lf = str(row.get('LifeForm', '') or '').strip()
            sp = str(row.get('Species', '') or '').strip()
            st = str(row.get('Status', '') or '').strip()
            if sp.lower() in ('nan', 'none'):
                sp = ''
            if st.lower() in ('nan', 'none'):
                st = ''
            cls_code = self.get_class_of_row(row.to_dict())
            diam = self._safe_coord_float(row.get('Diam_cm')) or 0.0
            height = self._safe_coord_float(row.get('Height_m')) or 0.0

            points.append({
                "row_idx": int(r),
                "lat": float(latlon[0]),
                "lon": float(latlon[1]),
                "filename": fn,
                "class_code": cls_code,
                "life_form": lf,
                "species": sp,
                "status": st,
                "diam_cm": float(diam),
                "height_m": float(height),
            })

        if gpkg_latlon:
            if used_gpkg_source and self.gpkg_path is not None:
                source_label = f"GeoPackage ({self.gpkg_path.name})"
            else:
                source_label = "Геометрия проекта"
        elif used_fallback:
            source_label = "Координаты таблицы (Широта / Долгота)"
        else:
            source_label = "Координаты отсутствуют"

        return points, source_label
