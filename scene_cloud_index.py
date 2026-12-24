"""
Пространственный индекс для быстрого наложения полного исходного облака сцены (.laz / .las)
на отдельные объекты в 3D-просмотрщике.
При первом открытии проекта потоково строит компактный дисковый индекс по сетке XY,
после чего выборка цилиндрической окрестности радиусом 0.1–20.0 м выполняется через memory-map за миллисекунды.
"""

from __future__ import annotations

import hashlib
import math
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import laspy
import numpy as np
from PyQt6 import QtCore

from version import get_user_data_dir

INDEX_FORMAT_VERSION = 2
DEFAULT_CELL_SIZE_M = 4.0
MAX_INDEXED_POINTS = 15_000_000
DEFAULT_MAX_QUERY_POINTS = 220_000


def compute_scene_fingerprint(scene_path: Path) -> str:
    """Вычисляет устойчивый отпечаток исходного файла облака (путь + размер + mtime + версия)."""
    scene_path = Path(scene_path)
    try:
        resolved = scene_path.resolve().as_posix().lower()
    except Exception:
        resolved = str(scene_path).replace("\\", "/").lower()
    st = scene_path.stat()
    payload = f"{resolved}|{st.st_size}|{st.st_mtime_ns}|v{INDEX_FORMAT_VERSION}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def get_scene_index_dir(scene_path: Path, cache_root: Optional[Path] = None) -> Path:
    """Возвращает каталог дискового пространственного индекса для данного файла сцены."""
    base = Path(cache_root) if cache_root is not None else (get_user_data_dir() / "scene_index")
    return base / compute_scene_fingerprint(scene_path)


def is_index_ready(index_dir: Path) -> bool:
    """Проверяет, что индекс полностью собран и не был прерван при записи."""
    index_dir = Path(index_dir)
    if not (
        (index_dir / "ready.flag").is_file()
        and (index_dir / "points.bin").is_file()
        and (index_dir / "meta.npz").is_file()
    ):
        return False
    return True


def build_scene_index(
    scene_path: Path,
    cache_root: Optional[Path] = None,
    cell_size: float = DEFAULT_CELL_SIZE_M,
    max_indexed_points: int = MAX_INDEXED_POINTS,
    progress_cb: Optional[Callable[[int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    chunk_size: int = 2_000_000,
) -> Optional[Path]:
    """
    Потоково читает полный файл .laz/.las и строит пространственный индекс сетки XY на диске.
    Возвращает путь к папке готового индекса или None при отмене.
    """
    scene_path = Path(scene_path)
    if not scene_path.is_file():
        raise FileNotFoundError(f"Файл исходного облака не найден: {scene_path}")

    index_dir = get_scene_index_dir(scene_path, cache_root=cache_root)
    if is_index_ready(index_dir):
        if progress_cb:
            progress_cb(100)
        return index_dir

    index_dir.mkdir(parents=True, exist_ok=True)
    ready_file = index_dir / "ready.flag"
    if ready_file.exists():
        try:
            ready_file.unlink()
        except OSError:
            pass

    if progress_cb:
        progress_cb(1)

    cell_size_val = float(cell_size)
    if not math.isfinite(cell_size_val) or cell_size_val <= 0.0:
        cell_size_val = DEFAULT_CELL_SIZE_M
    cell_size_f = max(0.5, cell_size_val)
    chunks: List[np.ndarray] = []
    rgb_chunks: List[np.ndarray] = []
    inten_chunks: List[np.ndarray] = []
    has_rgb = False
    has_intensity = False
    rgb_is_16bit = False
    origin_initialized = False
    ox = oy = oz = 0.0

    with laspy.open(str(scene_path)) as reader:
        header = reader.header
        total_points = int(header.point_count)
        mins = np.asarray(header.mins, dtype=np.float64)
        maxs = np.asarray(header.maxs, dtype=np.float64)
        dim_names = set(header.point_format.dimension_names)
        has_rgb = {"red", "green", "blue"}.issubset(dim_names)
        has_intensity = "intensity" in dim_names

        header_bounds_valid = bool(
            len(mins) >= 3
            and len(maxs) >= 3
            and np.all(np.isfinite(mins[:3]))
            and np.all(np.isfinite(maxs[:3]))
            and (maxs[0] >= mins[0])
            and (maxs[1] >= mins[1])
            and (maxs[2] >= mins[2])
            and not (np.all(mins[:3] == 0.0) and np.all(maxs[:3] == 0.0))
        )
        if header_bounds_valid:
            ox, oy, oz = float(mins[0]), float(mins[1]), float(mins[2])
            origin_initialized = True

        stride = max(1, math.ceil(total_points / max(1, int(max_indexed_points)))) if total_points > 0 else 1

        processed = 0
        for chunk in reader.chunk_iterator(max(1, int(chunk_size))):
            if cancel_event is not None and cancel_event.is_set():
                return None

            n_ch = len(chunk)
            processed += n_ch
            if n_ch == 0:
                continue

            xs_raw = np.asarray(chunk.x[::stride], dtype=np.float64)
            ys_raw = np.asarray(chunk.y[::stride], dtype=np.float64)
            zs_raw = np.asarray(chunk.z[::stride], dtype=np.float64)
            finite_mask = np.isfinite(xs_raw) & np.isfinite(ys_raw) & np.isfinite(zs_raw)
            if not np.any(finite_mask):
                if progress_cb and total_points > 0:
                    pct = min(75, max(2, int(processed * 75 / total_points)))
                    progress_cb(pct)
                continue

            xs_raw = xs_raw[finite_mask]
            ys_raw = ys_raw[finite_mask]
            zs_raw = zs_raw[finite_mask]
            if not origin_initialized:
                ox = float(np.min(xs_raw))
                oy = float(np.min(ys_raw))
                oz = float(np.min(zs_raw))
                origin_initialized = True

            xs = (xs_raw - ox).astype(np.float32)
            ys = (ys_raw - oy).astype(np.float32)
            zs = (zs_raw - oz).astype(np.float32)
            if len(xs) > 0:
                chunks.append(np.column_stack((xs, ys, zs)))
                if has_rgb:
                    r_arr = np.asarray(chunk.red[::stride])[finite_mask]
                    g_arr = np.asarray(chunk.green[::stride])[finite_mask]
                    b_arr = np.asarray(chunk.blue[::stride])[finite_mask]
                    ch_max = max(int(np.max(r_arr)), int(np.max(g_arr)), int(np.max(b_arr)))
                    if ch_max > 255 and not rgb_is_16bit:
                        rgb_is_16bit = True
                        # Все предыдущие значения <= 255 при делении на 256 (>> 8) в 16-битной шкале дают 0
                        rgb_chunks = [np.zeros_like(prev, dtype=np.uint8) for prev in rgb_chunks]
                    if rgb_is_16bit:
                        r8 = np.right_shift(r_arr.astype(np.uint16, copy=False), 8).astype(np.uint8)
                        g8 = np.right_shift(g_arr.astype(np.uint16, copy=False), 8).astype(np.uint8)
                        b8 = np.right_shift(b_arr.astype(np.uint16, copy=False), 8).astype(np.uint8)
                    else:
                        r8 = np.clip(r_arr, 0, 255).astype(np.uint8)
                        g8 = np.clip(g_arr, 0, 255).astype(np.uint8)
                        b8 = np.clip(b_arr, 0, 255).astype(np.uint8)
                    rgb_chunks.append(np.column_stack((r8, g8, b8)))
                if has_intensity:
                    inten_chunks.append(
                        np.clip(np.asarray(chunk.intensity[::stride])[finite_mask], 0, 65535).astype(np.uint16)
                    )

            if progress_cb and total_points > 0:
                pct = min(75, max(2, int(processed * 75 / total_points)))
                progress_cb(pct)

    if cancel_event is not None and cancel_event.is_set():
        return None

    if chunks:
        pts = np.vstack(chunks)
        rgb_arr = np.vstack(rgb_chunks) if (has_rgb and rgb_chunks) else None
        inten_arr = np.concatenate(inten_chunks) if (has_intensity and inten_chunks) else None
    else:
        pts = np.zeros((0, 3), dtype=np.float32)
        rgb_arr = np.zeros((0, 3), dtype=np.uint8) if has_rgb else None
        inten_arr = np.zeros((0,), dtype=np.uint16) if has_intensity else None
    chunks.clear()
    rgb_chunks.clear()
    inten_chunks.clear()

    indexed_points = int(len(pts))
    if indexed_points > 0:
        min_rel = np.min(pts, axis=0)
        max_rel = np.max(pts, axis=0)
        if float(min_rel[0]) < 0.0 or float(min_rel[1]) < 0.0 or float(min_rel[2]) < 0.0:
            shift_x = float(min_rel[0]) if float(min_rel[0]) < 0.0 else 0.0
            shift_y = float(min_rel[1]) if float(min_rel[1]) < 0.0 else 0.0
            shift_z = float(min_rel[2]) if float(min_rel[2]) < 0.0 else 0.0
            pts[:, 0] -= np.float32(shift_x)
            pts[:, 1] -= np.float32(shift_y)
            pts[:, 2] -= np.float32(shift_z)
            ox += shift_x
            oy += shift_y
            oz += shift_z
            min_rel = np.min(pts, axis=0)
            max_rel = np.max(pts, axis=0)
        mins = np.array([ox + float(min_rel[0]), oy + float(min_rel[1]), oz + float(min_rel[2])], dtype=np.float64)
        maxs = np.array([ox + float(max_rel[0]), oy + float(max_rel[1]), oz + float(max_rel[2])], dtype=np.float64)
        span_x = max(cell_size_f, float(max_rel[0]) + cell_size_f)
        span_y = max(cell_size_f, float(max_rel[1]) + cell_size_f)
    else:
        span_x = cell_size_f
        span_y = cell_size_f
    grid_nx = max(1, int(math.ceil(span_x / cell_size_f)))
    grid_ny = max(1, int(math.ceil(span_y / cell_size_f)))

    if progress_cb:
        progress_cb(82)

    if indexed_points > 0:
        cx = np.clip(np.floor(pts[:, 0] / cell_size_f).astype(np.int64), 0, grid_nx - 1)
        cy = np.clip(np.floor(pts[:, 1] / cell_size_f).astype(np.int64), 0, grid_ny - 1)
        cell_ids = cy * np.int64(grid_nx) + cx

        if cancel_event is not None and cancel_event.is_set():
            return None

        order = np.argsort(cell_ids, kind="mergesort")
        pts = np.ascontiguousarray(pts[order], dtype=np.float32)
        if rgb_arr is not None:
            rgb_arr = np.ascontiguousarray(rgb_arr[order], dtype=np.uint8)
        if inten_arr is not None:
            inten_arr = np.ascontiguousarray(inten_arr[order], dtype=np.uint16)
        sorted_ids = cell_ids[order]
        del order, cell_ids, cx, cy

        uniq_ids, offsets, counts = np.unique(sorted_ids, return_index=True, return_counts=True)
        uniq_ids = uniq_ids.astype(np.int64)
        offsets = offsets.astype(np.int64)
        counts = counts.astype(np.int32)
        del sorted_ids
    else:
        uniq_ids = np.zeros((0,), dtype=np.int64)
        offsets = np.zeros((0,), dtype=np.int64)
        counts = np.zeros((0,), dtype=np.int32)

    if cancel_event is not None and cancel_event.is_set():
        return None

    if progress_cb:
        progress_cb(92)

    uid = uuid.uuid4().hex[:8]
    pts_tmp = index_dir / f"points.bin.tmp_{uid}"
    pts_final = index_dir / "points.bin"
    rgb_tmp = index_dir / f"rgb.bin.tmp_{uid}"
    rgb_final = index_dir / "rgb.bin"
    int_tmp = index_dir / f"intensity.bin.tmp_{uid}"
    int_final = index_dir / "intensity.bin"
    meta_tmp = index_dir / f"meta.npz.tmp_{uid}.npz"
    meta_final = index_dir / "meta.npz"

    written_ok = False
    try:
        with open(pts_tmp, "wb") as f_pts:
            if indexed_points > 0:
                pts.tofile(f_pts)
        os.replace(pts_tmp, pts_final)

        if rgb_arr is not None:
            with open(rgb_tmp, "wb") as f_rgb:
                if indexed_points > 0:
                    rgb_arr.tofile(f_rgb)
            os.replace(rgb_tmp, rgb_final)

        if inten_arr is not None:
            with open(int_tmp, "wb") as f_int:
                if indexed_points > 0:
                    inten_arr.tofile(f_int)
            os.replace(int_tmp, int_final)

        np.savez(
            meta_tmp,
            origin=np.array([ox, oy, oz], dtype=np.float64),
            mins=mins,
            maxs=maxs,
            cell_size=np.array([cell_size_f], dtype=np.float64),
            grid_nx=np.array([grid_nx], dtype=np.int64),
            grid_ny=np.array([grid_ny], dtype=np.int64),
            cell_ids=uniq_ids,
            offsets=offsets,
            counts=counts,
            total_points=np.array([total_points], dtype=np.int64),
            indexed_points=np.array([indexed_points], dtype=np.int64),
            stride=np.array([stride], dtype=np.int64),
            has_rgb=np.array([1 if rgb_arr is not None else 0], dtype=np.int8),
            has_intensity=np.array([1 if inten_arr is not None else 0], dtype=np.int8),
        )
        os.replace(meta_tmp, meta_final)

        if cancel_event is not None and cancel_event.is_set():
            return None

        ready_file.write_text(f"v{INDEX_FORMAT_VERSION}:{indexed_points}:{stride}\n", encoding="utf-8")
        written_ok = True
    finally:
        for p_tmp in (pts_tmp, rgb_tmp, int_tmp, meta_tmp):
            try:
                p_tmp.unlink(missing_ok=True)
            except OSError:
                pass
        if not written_ok and not is_index_ready(index_dir):
            for p_part in (ready_file, pts_final, rgb_final, int_final, meta_final):
                try:
                    p_part.unlink(missing_ok=True)
                except OSError:
                    pass

    if progress_cb:
        progress_cb(100)
    return index_dir


def cleanup_old_format_indexes(cache_root: Optional[Path] = None, stale_incomplete_age_sec: float = 600.0) -> int:
    """Удаляет устаревшие папки пространственного индекса предыдущих версий формата и заброшенные неполные сборки."""
    base = Path(cache_root) if cache_root is not None else (get_user_data_dir() / "scene_index")
    if not base.is_dir():
        return 0
    removed = 0
    expected_prefix = f"v{INDEX_FORMAT_VERSION}:"
    now_ts = time.time()
    for sub in list(base.iterdir()):
        if not sub.is_dir():
            continue
        rf = sub / "ready.flag"
        if not rf.is_file():
            try:
                if (now_ts - sub.stat().st_mtime) >= float(stale_incomplete_age_sec):
                    shutil.rmtree(sub)
                    removed += 1
            except OSError:
                pass
            continue
        try:
            content = rf.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if content.startswith("v") and ":" in content and not content.startswith(expected_prefix):
            try:
                shutil.rmtree(sub)
                removed += 1
            except OSError:
                pass
    return removed


class SceneCloudIndex:
    """Быстрая выборка точек исходной сцены через memory-mapped пространственный индекс сетки."""

    def __init__(self, index_dir: Path):
        self.index_dir = Path(index_dir)
        meta_path = self.index_dir / "meta.npz"
        pts_path = self.index_dir / "points.bin"
        if not is_index_ready(self.index_dir):
            raise FileNotFoundError(f"Индекс сцены не готов или повреждён: {self.index_dir}")

        with np.load(meta_path, allow_pickle=False) as data:
            origin = data["origin"]
            self.origin_x = float(origin[0])
            self.origin_y = float(origin[1])
            self.origin_z = float(origin[2])
            self.cell_size = float(data["cell_size"][0])
            self.grid_nx = int(data["grid_nx"][0])
            self.grid_ny = int(data["grid_ny"][0])
            self.cell_ids = np.asarray(data["cell_ids"], dtype=np.int64)
            self.offsets = np.asarray(data["offsets"], dtype=np.int64)
            self.counts = np.asarray(data["counts"], dtype=np.int32)
            self.total_points = int(data["total_points"][0])
            self.indexed_points = int(data["indexed_points"][0])
            self.stride = int(data["stride"][0])
            has_rgb_flag = bool(int(data["has_rgb"][0])) if "has_rgb" in data else False
            has_int_flag = bool(int(data["has_intensity"][0])) if "has_intensity" in data else False

        rgb_path = self.index_dir / "rgb.bin"
        int_path = self.index_dir / "intensity.bin"
        self.has_rgb = has_rgb_flag and rgb_path.is_file()
        self.has_intensity = has_int_flag and int_path.is_file()

        if self.indexed_points > 0:
            if pts_path.stat().st_size < self.indexed_points * 3 * 4:
                raise ValueError(f"Файл индекса points.bin усечён: {pts_path}")
            self._mmap = np.memmap(
                pts_path,
                dtype=np.float32,
                mode="r",
                shape=(self.indexed_points, 3),
            )
            if self.has_rgb and rgb_path.stat().st_size < self.indexed_points * 3:
                self.has_rgb = False
            self._rgb_mmap = (
                np.memmap(rgb_path, dtype=np.uint8, mode="r", shape=(self.indexed_points, 3))
                if self.has_rgb
                else None
            )
            if self.has_intensity and int_path.stat().st_size < self.indexed_points * 2:
                self.has_intensity = False
            self._intensity_mmap = (
                np.memmap(int_path, dtype=np.uint16, mode="r", shape=(self.indexed_points,))
                if self.has_intensity
                else None
            )
        else:
            self._mmap = None
            self._rgb_mmap = None
            self._intensity_mmap = None

    def query_cylinder(
        self,
        center_x: float,
        center_y: float,
        z_min: float,
        radius_m: float,
        max_points: int = DEFAULT_MAX_QUERY_POINTS,
    ) -> np.ndarray:
        """
        Возвращает точки исходной сцены (M, 3) в локальной системе координат объекта:
        X' = X - center_x, Y' = Y - center_y, Z' = Z - z_min.
        """
        pts, _, _ = self.query_cylinder_with_attrs(
            center_x=center_x,
            center_y=center_y,
            z_min=z_min,
            radius_m=radius_m,
            max_points=max_points,
            include_attrs=False,
        )
        return pts

    def query_cylinder_with_attrs(
        self,
        center_x: float,
        center_y: float,
        z_min: float,
        radius_m: float,
        max_points: int = DEFAULT_MAX_QUERY_POINTS,
        include_attrs: bool = True,
    ) -> Tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
        """
        Возвращает (pts_f32 (M,3), rgb_u8 (M,3)|None, intensity_f32 (M,)|None)
        в локальной системе координат объекта: X'=X-cx, Y'=Y-cy, Z'=Z-z_min.
        """
        empty_pts = np.zeros((0, 3), dtype=np.float32)
        if self._mmap is None or self.indexed_points == 0 or len(self.cell_ids) == 0:
            return empty_pts, None, None

        r = max(0.1, min(20.0, float(radius_m)))
        lcx = float(center_x - self.origin_x)
        lcy = float(center_y - self.origin_y)
        lz0 = float(z_min - self.origin_z)

        cx0 = max(0, int(math.floor((lcx - r) / self.cell_size)))
        cx1 = min(self.grid_nx - 1, int(math.floor((lcx + r) / self.cell_size)))
        cy0 = max(0, int(math.floor((lcy - r) / self.cell_size)))
        cy1 = min(self.grid_ny - 1, int(math.floor((lcy + r) / self.cell_size)))
        if cx0 > cx1 or cy0 > cy1:
            return empty_pts, None, None

        xs = np.arange(cx0, cx1 + 1, dtype=np.int64)
        ys = np.arange(cy0, cy1 + 1, dtype=np.int64)
        cand_ids = (ys[:, None] * np.int64(self.grid_nx) + xs[None, :]).ravel()

        pos = np.searchsorted(self.cell_ids, cand_ids)
        safe_pos = np.minimum(pos, len(self.cell_ids) - 1)
        valid = (pos < len(self.cell_ids)) & (self.cell_ids[safe_pos] == cand_ids)
        hits = pos[valid]
        if len(hits) == 0:
            return empty_pts, None, None

        total_cand = int(np.sum(self.counts[hits]))
        if total_cand <= 0:
            return empty_pts, None, None

        max_pts = max(1000, int(max_points))
        pre_step = max(1, total_cand // (max_pts * 3))
        r2 = r * r

        filtered_parts: List[np.ndarray] = []
        filtered_rgb: List[np.ndarray] = []
        filtered_int: List[np.ndarray] = []
        want_rgb = bool(include_attrs and self._rgb_mmap is not None)
        want_int = bool(include_attrs and self._intensity_mmap is not None)

        pts_view = self._mmap
        rgb_view = self._rgb_mmap
        int_view = self._intensity_mmap
        for h_idx in hits:
            off = int(self.offsets[h_idx])
            cnt = int(self.counts[h_idx])
            chunk = np.asarray(pts_view[off : off + cnt : pre_step], dtype=np.float32)
            dx = chunk[:, 0] - np.float32(lcx)
            dy = chunk[:, 1] - np.float32(lcy)
            mask = (dx * dx + dy * dy) <= np.float32(r2)
            if np.any(mask):
                filtered_parts.append(chunk[mask])
                if want_rgb and rgb_view is not None:
                    filtered_rgb.append(np.asarray(rgb_view[off : off + cnt : pre_step], dtype=np.uint8)[mask])
                if want_int and int_view is not None:
                    filtered_int.append(np.asarray(int_view[off : off + cnt : pre_step], dtype=np.uint16)[mask])

        if not filtered_parts:
            return empty_pts, None, None

        out = np.vstack(filtered_parts) if len(filtered_parts) > 1 else filtered_parts[0].copy()
        rgb_out = (
            (np.vstack(filtered_rgb) if len(filtered_rgb) > 1 else filtered_rgb[0].copy())
            if want_rgb and filtered_rgb
            else None
        )
        int_out = (
            (np.concatenate(filtered_int) if len(filtered_int) > 1 else filtered_int[0].copy())
            if want_int and filtered_int
            else None
        )

        if len(out) > max_pts:
            post_step = max(2, math.ceil(len(out) / max_pts))
            out = np.ascontiguousarray(out[::post_step], dtype=np.float32)
            if rgb_out is not None:
                rgb_out = np.ascontiguousarray(rgb_out[::post_step], dtype=np.uint8)
            if int_out is not None:
                int_out = np.ascontiguousarray(int_out[::post_step], dtype=np.uint16)

        out[:, 0] -= np.float32(lcx)
        out[:, 1] -= np.float32(lcy)
        out[:, 2] -= np.float32(lz0)
        int_f32 = np.ascontiguousarray(int_out, dtype=np.float32) if int_out is not None else None
        return np.ascontiguousarray(out, dtype=np.float32), rgb_out, int_f32

    def close(self):
        """Закрывает memory-map файлы индекса и освобождает дескрипторы."""
        for attr in ("_mmap", "_rgb_mmap", "_intensity_mmap"):
            mm = getattr(self, attr, None)
            setattr(self, attr, None)
            if mm is not None:
                try:
                    underlying = getattr(mm, "_mmap", None)
                    if underlying is not None:
                        underlying.close()
                except Exception:
                    pass
                del mm


class SceneIndexBuildWorker(QtCore.QThread):
    """Фоновый поток построения пространственного индекса исходного облака сцены."""

    progress_changed = QtCore.pyqtSignal(int)
    index_ready = QtCore.pyqtSignal(object, object)
    index_failed = QtCore.pyqtSignal(object, str)

    def __init__(self, scene_path: Path, cache_root: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.scene_path = Path(scene_path)
        self.cache_root = cache_root
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def run(self):
        try:
            res_dir = build_scene_index(
                self.scene_path,
                cache_root=self.cache_root,
                progress_cb=lambda pct: self.progress_changed.emit(int(pct)),
                cancel_event=self._cancel_event,
            )
            if res_dir is not None and not self._cancel_event.is_set():
                self.index_ready.emit(self.scene_path, res_dir)
        except Exception as ex:
            if not self._cancel_event.is_set():
                self.index_failed.emit(self.scene_path, str(ex))
