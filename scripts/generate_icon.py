"""
Генерирует многоразмерный значок Windows (.ico) для приложения Vision
без внешних растровых зависимостей (только PyQt6 и Pillow).
"""

from pathlib import Path
from typing import Optional
import sys

from PIL import Image
from PyQt6 import QtCore, QtGui, QtWidgets


def _render_icon_png(size: int, out_png: Path) -> None:
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.transparent)

    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    s = float(size)
    margin = s * 0.06
    rect = QtCore.QRectF(margin, margin, s - 2 * margin, s - 2 * margin)

    # Изумрудно-тёмный фон-карточка со скруглением
    grad = QtGui.QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QtGui.QColor("#1b4332"))
    grad.setColorAt(1.0, QtGui.QColor("#0d1f18"))
    p.setBrush(QtGui.QBrush(grad))
    p.setPen(QtGui.QPen(QtGui.QColor("#52b788"), max(1.0, s * 0.035)))
    radius = s * 0.22
    p.drawRoundedRect(rect, radius, radius)

    # Ствол дерева
    trunk_w = max(2.0, s * 0.11)
    trunk_h = s * 0.22
    trunk_x = (s - trunk_w) / 2.0
    trunk_y = s * 0.66
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor("#d4a373"))
    p.drawRoundedRect(QtCore.QRectF(trunk_x, trunk_y, trunk_w, trunk_h), trunk_w * 0.3, trunk_w * 0.3)

    # Трёхъярусная крона ели/дерева (векторное облако)
    crown_layers = [
        (0.18, 0.44, 0.24, "#95d5b2"),
        (0.30, 0.57, 0.32, "#74c69d"),
        (0.42, 0.70, 0.38, "#52b788"),
    ]
    for top_y, bot_y, half_w, col in crown_layers:
        poly = QtGui.QPolygonF([
            QtCore.QPointF(s * 0.5, s * top_y),
            QtCore.QPointF(s * (0.5 - half_w), s * bot_y),
            QtCore.QPointF(s * (0.5 + half_w), s * bot_y),
        ])
        p.setBrush(QtGui.QColor(col))
        p.drawPolygon(poly)

    # Точки лазерного сканирования поверх силуэта
    if size >= 24:
        p.setBrush(QtGui.QColor("#d8f3dc"))
        dot_r = max(1.0, s * 0.025)
        for dx, dy in [(0.50, 0.25), (0.41, 0.39), (0.59, 0.41), (0.34, 0.55), (0.64, 0.56), (0.48, 0.63)]:
            p.drawEllipse(QtCore.QPointF(s * dx, s * dy), dot_r, dot_r)

    p.end()
    img.save(str(out_png), "PNG")


def generate_vision_ico(target_ico: Optional[Path] = None) -> Path:
    root = Path(__file__).resolve().parent.parent
    out_ico = Path(target_ico) if target_ico else (root / "assets" / "vision.ico")
    out_ico.parent.mkdir(parents=True, exist_ok=True)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    _ = app

    sizes = [256, 128, 64, 48, 32, 24, 16]
    tmp_pngs = []
    pil_images = []
    try:
        for sz in sizes:
            png_path = out_ico.parent / f"_tmp_icon_{sz}.png"
            _render_icon_png(sz, png_path)
            tmp_pngs.append(png_path)
            pil_images.append(Image.open(png_path).convert("RGBA"))

        pil_images[0].save(
            str(out_ico),
            format="ICO",
            append_images=pil_images[1:],
            sizes=[(sz, sz) for sz in sizes],
        )
    finally:
        for im in pil_images:
            try:
                im.close()
            except Exception:
                pass
        for p in tmp_pngs:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
    return out_ico


if __name__ == "__main__":
    ico = generate_vision_ico()
    print(f"Generated icon: {ico}")
