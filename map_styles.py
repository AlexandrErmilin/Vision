"""
Настройка стилей отображения объектов на карте:
детерминированная и настраиваемая палитра пород, короткие подписи пород,
настраиваемые диапазоны диаметров, режимы подписей и формирование компактной легенды.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SPECIES_DEFAULT_PALETTE: Tuple[str, ...] = (
    "#e63946",  # красный
    "#2a9d8f",  # бирюзовый
    "#f77f00",  # ярко-оранжевый
    "#3a86ff",  # синий
    "#8ac926",  # лаймовый
    "#9b5de5",  # фиолетовый
    "#ffd166",  # жёлто-золотой
    "#00bbf9",  # голубой
    "#f15bb5",  # малиновый
    "#52b788",  # изумрудный
    "#ff9f1c",  # янтарный
    "#4361ee",  # кобальт
    "#b5179e",  # пурпурный
    "#90be6d",  # оливковый
    "#e76f51",  # терракота
    "#06d6a0",  # мятный
    "#c77dff",  # лавандовый
    "#ff595e",  # коралловый
    "#1982c4",  # морской синий
    "#aacc00",  # салатовый
)

EMPTY_VALUE_COLOR = "#6c757d"

DEFAULT_DIAMETER_BINS: List[Dict[str, Any]] = [
    {"max_cm": 10.0, "color": "#4cc9f0", "label": "до 10 см"},
    {"max_cm": 20.0, "color": "#06d6a0", "label": "10–20 см"},
    {"max_cm": 35.0, "color": "#ffd166", "label": "20–35 см"},
    {"max_cm": 50.0, "color": "#f77f00", "label": "35–50 см"},
    {"max_cm": None, "color": "#ef476f", "label": "более 50 см"},
]

LABEL_MODES: List[Tuple[str, str]] = [
    ("filename", "Имя файла"),
    ("species", "Порода"),
    ("filename_species", "Имя + порода"),
    ("species_diam", "Порода + диаметр"),
    ("diam", "Диаметр"),
]

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def normalize_species_key(species: Any) -> str:
    """Нормализует название породы (нижний регистр, замена ё→е, схлопывание пробелов)."""
    if species is None or (isinstance(species, float) and math.isnan(species)):
        return ""
    s = str(species).strip().lower().replace("ё", "е")
    if s in ("nan", "none", "null"):
        return ""
    return " ".join(s.split())


def is_valid_hex_color(color: Any) -> bool:
    return bool(isinstance(color, str) and _HEX_COLOR_RE.match(color.strip()))


def default_species_color(species: Any) -> str:
    """Возвращает устойчивый цвет породы из стандартной палитры по её названию."""
    key = normalize_species_key(species)
    if not key:
        return EMPTY_VALUE_COLOR
    digest = hashlib.md5(key.encode("utf-8")).hexdigest()
    idx = int(digest[:8], 16) % len(SPECIES_DEFAULT_PALETTE)
    return SPECIES_DEFAULT_PALETTE[idx]


def format_diameter(diam_cm: float) -> str:
    """Форматирует диаметр: целое значение без дробной части, иначе с 1 знаком."""
    d = max(0.0, float(diam_cm))
    if abs(d - round(d)) < 0.05:
        return f"{int(round(d))} см"
    return f"{d:.1f} см"


def _fmt_bound(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.1f}"


def normalize_diameter_bins(bins: Any) -> List[Dict[str, Any]]:
    """
    Упорядочивает диапазоны диаметров по возрастанию max_cm, отсеивает дубликаты
    и гарантирует ровно один открытый верхний диапазон (max_cm=None).
    """
    if not isinstance(bins, (list, tuple)) or not bins:
        return [dict(b) for b in DEFAULT_DIAMETER_BINS]

    finite_items: List[Tuple[float, str, str]] = []
    open_color: Optional[str] = None
    open_label: str = ""

    for item in bins:
        if not isinstance(item, dict):
            continue
        col = str(item.get("color", "") or "").strip()
        if not is_valid_hex_color(col):
            col = "#4cc9f0"
        lbl = str(item.get("label", "") or "").strip()
        raw_max = item.get("max_cm")
        if raw_max is None:
            if open_color is None:
                open_color = col
                open_label = lbl
            continue
        try:
            mv = float(str(raw_max).replace(",", ".").strip())
        except (ValueError, TypeError):
            continue
        if not math.isfinite(mv) or mv <= 0.0:
            continue
        finite_items.append((round(mv, 2), col, lbl))

    finite_items.sort(key=lambda t: t[0])
    deduped: List[Tuple[float, str, str]] = []
    for mv, col, lbl in finite_items:
        if deduped and abs(deduped[-1][0] - mv) < 1e-6:
            deduped[-1] = (mv, col, lbl)
        else:
            deduped.append((mv, col, lbl))

    if not deduped and open_color is None:
        return [dict(b) for b in DEFAULT_DIAMETER_BINS]

    result: List[Dict[str, Any]] = []
    prev_val: Optional[float] = None
    _auto_label_re = re.compile(r"^(?:до\s+[\d.,]+\s*см|[\d.,]+[–-][\d.,]+\s*см|более\s+[\d.,]+\s*см|любой диаметр)$", re.IGNORECASE)
    for mv, col, lbl in deduped:
        auto_lbl = f"до {_fmt_bound(mv)} см" if prev_val is None else f"{_fmt_bound(prev_val)}–{_fmt_bound(mv)} см"
        clean_lbl = "" if (lbl and _auto_label_re.match(lbl.strip())) else lbl
        result.append({
            "max_cm": mv,
            "color": col,
            "label": clean_lbl or auto_lbl,
        })
        prev_val = mv

    last_col = open_color if is_valid_hex_color(open_color) else DEFAULT_DIAMETER_BINS[-1]["color"]
    default_open_lbl = f"более {_fmt_bound(prev_val)} см" if prev_val is not None else "любой диаметр"
    clean_open_lbl = "" if (open_label and _auto_label_re.match(open_label.strip())) else open_label
    result.append({
        "max_cm": None,
        "color": last_col,
        "label": clean_open_lbl or default_open_lbl,
    })
    return result


@dataclass
class MapStyleConfig:
    """Конфигурация раскраски и подписей точек по породам и диаметрам."""

    species_colors: Dict[str, str] = field(default_factory=dict)
    species_labels: Dict[str, str] = field(default_factory=dict)
    diameter_empty_color: str = EMPTY_VALUE_COLOR
    diameter_bins: List[Dict[str, Any]] = field(
        default_factory=lambda: [dict(b) for b in DEFAULT_DIAMETER_BINS]
    )
    size_by_diameter: bool = False

    def __post_init__(self):
        clean_cols: Dict[str, str] = {}
        for k, v in (self.species_colors or {}).items():
            nk = normalize_species_key(k)
            if nk and is_valid_hex_color(v):
                clean_cols[nk] = v.strip()
        self.species_colors = clean_cols

        clean_lbls: Dict[str, str] = {}
        for k, v in (self.species_labels or {}).items():
            nk = normalize_species_key(k)
            val = str(v or "").strip()
            if nk and val:
                clean_lbls[nk] = val
        self.species_labels = clean_lbls

        if not is_valid_hex_color(self.diameter_empty_color):
            self.diameter_empty_color = EMPTY_VALUE_COLOR
        self.diameter_bins = normalize_diameter_bins(self.diameter_bins)
        self.size_by_diameter = bool(self.size_by_diameter)

    def clone(self) -> "MapStyleConfig":
        return MapStyleConfig(
            species_colors=dict(self.species_colors),
            species_labels=dict(self.species_labels),
            diameter_empty_color=self.diameter_empty_color,
            diameter_bins=[dict(b) for b in self.diameter_bins],
            size_by_diameter=self.size_by_diameter,
        )

    def get_species_color(self, species: Any) -> str:
        key = normalize_species_key(species)
        if not key:
            return EMPTY_VALUE_COLOR
        return self.species_colors.get(key) or default_species_color(key)

    def set_species_color(self, species: Any, hex_color: Optional[str]) -> None:
        key = normalize_species_key(species)
        if not key:
            return
        if hex_color and is_valid_hex_color(hex_color):
            self.species_colors[key] = hex_color.strip()
        else:
            self.species_colors.pop(key, None)

    def get_species_label(self, species: Any) -> str:
        raw = str(species or "").strip()
        key = normalize_species_key(raw)
        if not key:
            return ""
        return self.species_labels.get(key) or raw

    def set_species_label(self, species: Any, short_label: Optional[str]) -> None:
        key = normalize_species_key(species)
        if not key:
            return
        val = str(short_label or "").strip()
        if val:
            self.species_labels[key] = val
        else:
            self.species_labels.pop(key, None)

    def get_diameter_color(self, diam_cm: Any) -> str:
        try:
            d = float(diam_cm)
        except (ValueError, TypeError):
            d = 0.0
        if not math.isfinite(d) or d <= 0.0:
            return self.diameter_empty_color
        for b in self.diameter_bins:
            mv = b.get("max_cm")
            if mv is None or d <= float(mv):
                return str(b["color"])
        return str(self.diameter_bins[-1]["color"])

    def marker_radius(self, diam_cm: Any, hovered: bool = False) -> float:
        base = 5.0
        if self.size_by_diameter:
            try:
                d = float(diam_cm)
            except (ValueError, TypeError):
                d = 0.0
            if math.isfinite(d) and d > 0.0:
                base = max(3.8, min(11.0, 3.2 + math.sqrt(d) * 0.95))
            else:
                base = 3.8
        return base + (2.0 if hovered else 0.0)

    def format_point_label(self, pt: Dict[str, Any], mode: str = "filename") -> str:
        stem = Path(str(pt.get("filename", "") or "")).stem
        raw_sp = str(pt.get("species", "") or "").strip()
        sp_lbl = self.get_species_label(raw_sp) if raw_sp else ""
        try:
            d = float(pt.get("diam_cm", 0.0) or 0.0)
        except (ValueError, TypeError):
            d = 0.0
        diam_str = format_diameter(d) if (math.isfinite(d) and d > 0.0) else ""

        if mode == "species":
            return sp_lbl
        if mode == "filename_species":
            return f"{stem} · {sp_lbl}" if (stem and sp_lbl) else (stem or sp_lbl)
        if mode == "species_diam":
            if sp_lbl and diam_str:
                return f"{sp_lbl} {diam_str}"
            return sp_lbl or diam_str
        if mode == "diam":
            return diam_str
        return stem

    def build_legend_items(
        self,
        points: List[Dict[str, Any]],
        color_by: str,
        class_colors: Dict[str, str],
        class_names: Dict[str, str],
    ) -> Tuple[str, List[Tuple[str, str, int]]]:
        """Возвращает (заголовок, [(цвет, подпись, количество)]) для текущей раскраски карты."""
        if not points:
            return "", []

        if color_by == "species":
            counts: Dict[str, Tuple[str, str, int]] = {}
            for pt in points:
                raw_sp = str(pt.get("species", "") or "").strip()
                key = normalize_species_key(raw_sp)
                if not key:
                    col = EMPTY_VALUE_COLOR
                    disp = "Не указана"
                    gkey = "__empty__"
                else:
                    col = self.get_species_color(key)
                    short = self.species_labels.get(key)
                    disp = f"{raw_sp} ({short})" if short and short != raw_sp else raw_sp
                    gkey = key
                if gkey in counts:
                    c_old, d_old, n_old = counts[gkey]
                    counts[gkey] = (c_old, d_old, n_old + 1)
                else:
                    counts[gkey] = (col, disp, 1)
            items = sorted(counts.values(), key=lambda t: (-t[2], t[1].lower()))
            return "Породы", items

        if color_by == "diameter":
            bin_counts = [0] * len(self.diameter_bins)
            empty_cnt = 0
            for pt in points:
                try:
                    d = float(pt.get("diam_cm", 0.0) or 0.0)
                except (ValueError, TypeError):
                    d = 0.0
                if not math.isfinite(d) or d <= 0.0:
                    empty_cnt += 1
                    continue
                for idx, b in enumerate(self.diameter_bins):
                    mv = b.get("max_cm")
                    if mv is None or d <= float(mv):
                        bin_counts[idx] += 1
                        break
            items: List[Tuple[str, str, int]] = []
            for b, cnt in zip(self.diameter_bins, bin_counts):
                if cnt > 0:
                    items.append((str(b["color"]), str(b["label"]), cnt))
            if empty_cnt > 0:
                items.append((self.diameter_empty_color, "Не указан (0 см)", empty_cnt))
            return "Диаметр (см)", items

        if color_by == "status":
            buckets: Dict[str, Tuple[str, int]] = {}
            for pt in points:
                st_raw = str(pt.get("status", "") or "").strip()
                st_low = st_raw.lower()
                if "аварий" in st_low or "сухост" in st_low or "опас" in st_low:
                    col, lbl = "#ef476f", "Аварийное / сухостой"
                elif "неудовлетвор" in st_low or "плох" in st_low or "ослаб" in st_low:
                    col, lbl = "#f77f00", "Неудовлетворительное"
                elif "удовлетвор" in st_low:
                    col, lbl = "#ffd166", "Удовлетворительное"
                else:
                    col, lbl = "#06d6a0", "Хорошее"
                if lbl in buckets:
                    buckets[lbl] = (col, buckets[lbl][1] + 1)
                else:
                    buckets[lbl] = (col, 1)
            items = [(col, lbl, cnt) for lbl, (col, cnt) in buckets.items()]
            items.sort(key=lambda t: -t[2])
            return "Состояние", items

        # "class" по умолчанию
        cls_counts: Dict[str, int] = {}
        for pt in points:
            c = str(pt.get("class_code", "t") or "t").lower()
            cls_counts[c] = cls_counts.get(c, 0) + 1
        items = []
        for c_code, cnt in sorted(cls_counts.items(), key=lambda kv: -kv[1]):
            items.append((
                class_colors.get(c_code, "#52b788"),
                class_names.get(c_code, c_code),
                cnt,
            ))
        return "Разделы", items

    def to_json(self) -> str:
        return json.dumps({
            "species_colors": self.species_colors,
            "species_labels": self.species_labels,
            "diameter_empty_color": self.diameter_empty_color,
            "diameter_bins": self.diameter_bins,
            "size_by_diameter": self.size_by_diameter,
        }, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "MapStyleConfig":
        if not raw or not isinstance(raw, str):
            return cls()
        try:
            data = json.loads(raw)
        except Exception:
            return cls()
        if not isinstance(data, dict):
            return cls()
        return cls(
            species_colors=data.get("species_colors") or {},
            species_labels=data.get("species_labels") or {},
            diameter_empty_color=data.get("diameter_empty_color") or EMPTY_VALUE_COLOR,
            diameter_bins=data.get("diameter_bins") or DEFAULT_DIAMETER_BINS,
            size_by_diameter=bool(data.get("size_by_diameter", False)),
        )
