package com.vision.field.data.map

import com.vision.field.data.crs.CrsTransformer
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.Wgs84Point
import java.util.Locale
import kotlin.math.PI
import kotlin.math.atan
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sinh
import kotlin.math.tan

data class ScaleBarSpec(
    val widthPx: Float,
    val labelRu: String,
    val meters: Double,
)

/**
 * Математика проекции Web Mercator (EPSG:3857), тайловой сетки, масштабной линейки и геодезии WGS84.
 */
object WebMercator {

    const val MAX_LAT: Double = 85.05112878
    const val MIN_ZOOM: Double = 2.0
    const val MAX_ZOOM: Double = 21.0
    const val TILE_SIZE: Double = 256.0
    private const val EARTH_CIRCUMFERENCE_M: Double = 40_075_016.68557849
    private const val EARTH_RADIUS_M: Double = 6_378_137.0

    fun clampLat(lat: Double): Double = lat.coerceIn(-MAX_LAT, MAX_LAT)

    fun wrapLon(lon: Double): Double {
        if (!lon.isFinite()) return 0.0
        var v = (lon + 180.0) % 360.0
        if (v < 0.0) v += 360.0
        return v - 180.0
    }

    /**
     * Нормализованная координата X [0.0..1.0] в Web Mercator.
     */
    fun lonToNormX(lon: Double): Double = ((lon + 180.0) / 360.0).coerceIn(0.0, 1.0)

    /**
     * Нормализованная координата Y [0.0..1.0] в Web Mercator (0 на севере, 1 на юге).
     */
    fun latToNormY(lat: Double): Double {
        val clamped = clampLat(lat)
        val rad = Math.toRadians(clamped)
        val y = (1.0 - ln(tan(rad) + 1.0 / cos(rad)) / PI) / 2.0
        return y.coerceIn(0.0, 1.0)
    }

    fun normXToLon(nx: Double): Double = wrapLon(nx * 360.0 - 180.0)

    fun normYToLat(ny: Double): Double {
        val clamped = ny.coerceIn(0.0, 1.0)
        val n = PI - 2.0 * PI * clamped
        return Math.toDegrees(atan(sinh(n))).coerceIn(-MAX_LAT, MAX_LAT)
    }

    fun worldSize(zoom: Double): Double = TILE_SIZE * 2.0.pow(zoom)

    fun lonToWorldX(lon: Double, zoom: Double): Double = lonToNormX(lon) * worldSize(zoom)

    fun latToWorldY(lat: Double, zoom: Double): Double = latToNormY(lat) * worldSize(zoom)

    fun worldXToLon(wx: Double, zoom: Double): Double = normXToLon(wx / worldSize(zoom))

    fun worldYToLat(wy: Double, zoom: Double): Double = normYToLat(wy / worldSize(zoom))

    fun lonToTileX(lon: Double, zoom: Int): Int {
        val n = 1 shl zoom.coerceIn(0, 22)
        val idx = ((lon + 180.0) / 360.0 * n).toInt()
        return idx.coerceIn(0, n - 1)
    }

    fun latToTileY(lat: Double, zoom: Int): Int {
        val n = 1 shl zoom.coerceIn(0, 22)
        val idx = (latToNormY(lat) * n).toInt()
        return idx.coerceIn(0, n - 1)
    }

    fun tileToBounds(zoom: Int, x: Int, y: Int): GeoBounds {
        val n = (1 shl zoom.coerceIn(0, 22)).toDouble()
        val minLon = (x.toDouble() / n) * 360.0 - 180.0
        val maxLon = ((x + 1).toDouble() / n) * 360.0 - 180.0
        val maxLat = normYToLat(y.toDouble() / n)
        val minLat = normYToLat((y + 1).toDouble() / n)
        return GeoBounds(minLat = minLat, maxLat = maxLat, minLon = minLon, maxLon = maxLon)
    }

    fun computeFitCamera(
        bounds: GeoBounds,
        viewWidthPx: Float,
        viewHeightPx: Float,
        paddingPx: Float = 64f,
    ): Pair<Wgs84Point, Double> {
        val center = Wgs84Point(lat = bounds.centerLat, lon = bounds.centerLon)
        val usableW = (viewWidthPx - paddingPx * 2f).coerceAtLeast(64f).toDouble()
        val usableH = (viewHeightPx - paddingPx * 2f).coerceAtLeast(64f).toDouble()

        val dx = kotlin.math.abs(lonToNormX(bounds.maxLon) - lonToNormX(bounds.minLon))
        val dy = kotlin.math.abs(latToNormY(bounds.minLat) - latToNormY(bounds.maxLat))
        if (dx < 1e-9 && dy < 1e-9) {
            return center to 18.0
        }

        val zx = if (dx > 1e-9) log2(usableW / (dx * TILE_SIZE)) else 19.0
        val zy = if (dy > 1e-9) log2(usableH / (dy * TILE_SIZE)) else 19.0
        val zoom = min(zx, zy).coerceIn(3.0, 19.0)
        return center to zoom
    }

    fun metersPerPixel(lat: Double, zoom: Double): Double {
        val cosLat = cos(Math.toRadians(clampLat(lat))).coerceAtLeast(0.01)
        return (EARTH_CIRCUMFERENCE_M * cosLat) / worldSize(zoom)
    }

    fun computeScaleBar(lat: Double, zoom: Double, maxBarPx: Float): ScaleBarSpec {
        val mpp = metersPerPixel(lat, zoom).coerceAtLeast(1e-4)
        val maxMeters = mpp * maxBarPx.coerceAtLeast(40f)
        val pow10 = 10.0.pow(kotlin.math.floor(kotlin.math.log10(maxMeters)))
        val candidates = doubleArrayOf(5.0, 2.0, 1.0)
        var chosenMeters = pow10
        for (mult in candidates) {
            val m = mult * pow10
            if (m <= maxMeters) {
                chosenMeters = m
                break
            }
        }
        val px = (chosenMeters / mpp).toFloat().coerceAtLeast(16f)
        val label = when {
            chosenMeters >= 1000.0 -> {
                val km = chosenMeters / 1000.0
                if (km % 1.0 == 0.0) "${km.roundToInt()} км"
                else String.format(Locale.US, "%.1f км", km)
            }
            chosenMeters >= 1.0 -> "${chosenMeters.roundToInt()} м"
            else -> String.format(Locale.US, "%.1f м", chosenMeters)
        }
        return ScaleBarSpec(widthPx = px, labelRu = label, meters = chosenMeters)
    }

    fun distanceMeters(a: Wgs84Point, b: Wgs84Point): Double =
        CrsTransformer.haversineDistanceMeters(a, b)

    /**
     * Истинный азимут от [from] к [to] в градусах [0..360) по часовой стрелке от севера.
     */
    fun bearingDegrees(from: Wgs84Point, to: Wgs84Point): Double {
        val lat1 = Math.toRadians(from.lat)
        val lat2 = Math.toRadians(to.lat)
        val dLon = Math.toRadians(to.lon - from.lon)
        val y = sin(dLon) * cos(lat2)
        val x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dLon)
        val deg = Math.toDegrees(atan2(y, x))
        return ((deg % 360.0) + 360.0) % 360.0
    }

    fun azimuthToCardinalRu(deg: Double): String {
        val norm = ((deg % 360.0) + 360.0) % 360.0
        val idx = (((norm + 22.5) / 45.0).toInt()) % 8
        return when (idx) {
            0 -> "С"
            1 -> "СВ"
            2 -> "В"
            3 -> "ЮВ"
            4 -> "Ю"
            5 -> "ЮЗ"
            6 -> "З"
            else -> "СЗ"
        }
    }

    fun formatDistanceRu(meters: Double): String {
        if (!meters.isFinite() || meters < 0.0) return "—"
        return if (meters < 1000.0) {
            String.format(Locale.forLanguageTag("ru-RU"), "%.1f м", meters)
        } else {
            String.format(Locale.forLanguageTag("ru-RU"), "%.2f км", meters / 1000.0)
        }
    }

    fun expandBoundsMeters(bounds: GeoBounds, marginMeters: Double): GeoBounds {
        val safeMargin = max(0.0, marginMeters)
        val dLat = Math.toDegrees(safeMargin / EARTH_RADIUS_M)
        val cosLat = cos(Math.toRadians(bounds.centerLat)).coerceAtLeast(0.1)
        val dLon = Math.toDegrees(safeMargin / (EARTH_RADIUS_M * cosLat))
        return GeoBounds(
            minLat = max(-MAX_LAT, bounds.minLat - dLat),
            maxLat = min(MAX_LAT, bounds.maxLat + dLat),
            minLon = (bounds.minLon - dLon).coerceAtLeast(-179.999),
            maxLon = (bounds.maxLon + dLon).coerceAtMost(179.999),
        )
    }
}
