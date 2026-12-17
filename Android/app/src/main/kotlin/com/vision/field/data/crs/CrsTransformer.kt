package com.vision.field.data.crs

import com.vision.field.core.model.CrsInfo
import org.locationtech.proj4j.CRSFactory
import org.locationtech.proj4j.CoordinateReferenceSystem
import org.locationtech.proj4j.CoordinateTransform
import org.locationtech.proj4j.CoordinateTransformFactory
import org.locationtech.proj4j.ProjCoordinate
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Экранная координата в географической системе WGS84 (EPSG:4326).
 */
data class Wgs84Point(
    val lat: Double,
    val lon: Double,
) {
    fun isValid(): Boolean {
        return lat.isFinite() && lon.isFinite() &&
            lat in -90.0..90.0 && lon in -180.0..180.0 &&
            (lat != 0.0 || lon != 0.0)
    }
}

/**
 * Охватывающий прямоугольник объектов участка в WGS84.
 */
data class GeoBounds(
    val minLat: Double,
    val maxLat: Double,
    val minLon: Double,
    val maxLon: Double,
) {
    val centerLat: Double get() = (minLat + maxLat) / 2.0
    val centerLon: Double get() = (minLon + maxLon) / 2.0
}

/**
 * Потокобезопасная обёртка над Proj4J для пересчёта координат из любой поддерживаемой СК в WGS84 и обратно.
 */
class CrsTransformer private constructor(
    val label: String,
    val sourceCrs: CoordinateReferenceSystem,
    val isIdentityWgs84: Boolean,
) {
    private val toWgs84Transform: CoordinateTransform? = if (isIdentityWgs84) {
        null
    } else {
        ctFactory.createTransform(sourceCrs, wgs84Crs)
    }

    private val fromWgs84Transform: CoordinateTransform? = if (isIdentityWgs84) {
        null
    } else {
        ctFactory.createTransform(wgs84Crs, sourceCrs)
    }

    fun toWgs84(x: Double, y: Double): Wgs84Point? {
        if (!x.isFinite() || !y.isFinite()) return null
        if (isIdentityWgs84) {
            val pt = Wgs84Point(lat = y, lon = x)
            return pt.takeIf { it.isValid() }
        }
        val transform = toWgs84Transform ?: return null
        val src = ProjCoordinate(x, y)
        val dst = ProjCoordinate()
        transform.transform(src, dst)
        val lat = dst.y
        val lon = dst.x
        if (!lat.isFinite() || !lon.isFinite()) return null
        if (lat !in -90.0..90.0 || lon !in -180.0..180.0) return null
        return Wgs84Point(lat = lat, lon = lon)
    }

    fun fromWgs84(lat: Double, lon: Double): Pair<Double, Double>? {
        if (!lat.isFinite() || !lon.isFinite()) return null
        if (lat !in -90.0..90.0 || lon !in -180.0..180.0) return null
        if (isIdentityWgs84) {
            return lon to lat
        }
        val transform = fromWgs84Transform ?: return null
        val src = ProjCoordinate(lon, lat)
        val dst = ProjCoordinate()
        transform.transform(src, dst)
        if (!dst.x.isFinite() || !dst.y.isFinite()) return null
        return dst.x to dst.y
    }

    companion object {
        const val OVERRIDE_PREFIX_PRESET = "PRESET:"
        const val OVERRIDE_PREFIX_PROJ4 = "PROJ4:"

        private val crsFactory = CRSFactory()
        private val ctFactory = CoordinateTransformFactory()
        private val wgs84Crs: CoordinateReferenceSystem by lazy {
            crsFactory.createFromParameters("EPSG:4326", "+proj=longlat +datum=WGS84 +no_defs")
        }

        val WGS84_IDENTITY: CrsTransformer by lazy {
            CrsTransformer(
                label = "WGS 84 (EPSG:4326)",
                sourceCrs = wgs84Crs,
                isIdentityWgs84 = true,
            )
        }

        fun fromPreset(preset: CrsPreset): CrsTransformer {
            if (preset.epsgCode == 4326) return WGS84_IDENTITY
            return fromProj4String(
                proj4 = preset.proj4String,
                label = "${preset.titleRu} [${preset.codeLabel}]",
            )
        }

        fun fromProj4String(proj4: String, label: String = "Пользовательская СК"): CrsTransformer {
            val normalized = normalizeProj4EllipsoidTokens(proj4.replace(Regex("\\s+"), " ").trim())
            if (!normalized.contains("+proj=")) {
                throw IllegalArgumentException("Строка PROJ.4 должна содержать параметр +proj=...")
            }
            val tokens = normalized.split(' ').filter { it.isNotBlank() }.toTypedArray()
            val crs = runCatching { crsFactory.createFromParameters(label, tokens) }
                .getOrElse { ex ->
                    throw IllegalArgumentException("Некорректные параметры СК: ${ex.message ?: "проверьте строку PROJ.4"}", ex)
                }
            val isLongLatWgs84 = normalized.contains("+proj=longlat") && normalized.contains("+datum=WGS84")
            return CrsTransformer(label = label, sourceCrs = crs, isIdentityWgs84 = isLongLatWgs84)
        }

        /**
         * Обход ошибки в Proj4J 1.3.0 DatumParameters.setRF(double): заменяет +a=X +rf=Y на +a=X +b=Y'.
         */
        internal fun normalizeProj4EllipsoidTokens(proj4: String): String {
            val tokens = proj4.split(' ').filter { it.isNotBlank() }
            val aToken = tokens.firstOrNull { it.startsWith("+a=") } ?: return proj4
            val rfToken = tokens.firstOrNull { it.startsWith("+rf=") } ?: return proj4
            val aVal = aToken.removePrefix("+a=").toDoubleOrNull() ?: return proj4
            val rfVal = rfToken.removePrefix("+rf=").toDoubleOrNull() ?: return proj4
            if (rfVal <= 0.0) return proj4
            val bVal = aVal * (1.0 - 1.0 / rfVal)
            val bStr = java.math.BigDecimal.valueOf(bVal).toPlainString()
            return tokens.map { t ->
                if (t == rfToken) "+b=$bStr" else t
            }.joinToString(" ")
        }

        fun fromEpsgCode(epsgCode: Int, labelOverride: String? = null): CrsTransformer? {
            if (epsgCode == 4326) return WGS84_IDENTITY
            val preset = CrsCatalog.findByEpsg(epsgCode)
            if (preset != null) return fromPreset(preset)
            val crs = runCatching { crsFactory.createFromName("EPSG:$epsgCode") }.getOrNull() ?: return null
            val paramStr = crs.parameterString.orEmpty()
            if (paramStr.contains("+rf=") && paramStr.contains("+a=")) {
                return runCatching {
                    fromProj4String(paramStr, labelOverride ?: "EPSG:$epsgCode")
                }.getOrNull()
            }
            return CrsTransformer(
                label = labelOverride ?: "EPSG:$epsgCode",
                sourceCrs = crs,
                isIdentityWgs84 = false,
            )
        }

        /**
         * Создаёт трансформер на основе метаданных GeoPackage (gpkg_spatial_ref_sys).
         */
        fun fromCrsInfo(crsInfo: CrsInfo?): CrsTransformer? {
            if (crsInfo == null) return null
            if (crsInfo.srsId == 4326 ||
                (crsInfo.organization.equals("EPSG", ignoreCase = true) && crsInfo.orgCoordsysId == 4326)
            ) {
                return WGS84_IDENTITY
            }

            // 1. Приоритет — явное WKT1 или PROJ.4 описание из gpkg_spatial_ref_sys (сохраняет точный TOWGS84)
            val proj4FromWkt = WktToProj4Converter.convert(crsInfo.definitionWkt)
            if (proj4FromWkt != null) {
                val label = crsInfo.srsName.ifBlank { "SRS:${crsInfo.srsId}" }
                val parsed = runCatching { fromProj4String(proj4FromWkt, label) }.getOrNull()
                if (parsed != null) return parsed
            }

            // 2. Поиск по EPSG-коду из метаданных или AUTHORITY["EPSG", ...]
            val epsg = when {
                crsInfo.organization.equals("EPSG", ignoreCase = true) && crsInfo.orgCoordsysId > 0 -> crsInfo.orgCoordsysId
                else -> WktToProj4Converter.extractEpsgCode(crsInfo.definitionWkt)
                    ?: crsInfo.srsId.takeIf { it in 1000..999999 }
            }
            if (epsg != null) {
                return fromEpsgCode(epsg, crsInfo.srsName.takeIf { it.isNotBlank() })
            }

            return null
        }

        fun fromOverrideSpec(spec: String?): CrsTransformer? {
            val s = spec?.trim().orEmpty()
            if (s.isEmpty()) return null
            return when {
                s.startsWith(OVERRIDE_PREFIX_PRESET) -> {
                    val presetId = s.removePrefix(OVERRIDE_PREFIX_PRESET)
                    CrsCatalog.findById(presetId)?.let { fromPreset(it) }
                }
                s.startsWith(OVERRIDE_PREFIX_PROJ4) -> {
                    val proj4 = s.removePrefix(OVERRIDE_PREFIX_PROJ4)
                    runCatching { fromProj4String(proj4, "Пользовательская СК (PROJ.4)") }.getOrNull()
                }
                else -> null
            }
        }

        fun describeOverrideSpec(spec: String?): String? {
            val s = spec?.trim().orEmpty()
            if (s.isEmpty()) return null
            return when {
                s.startsWith(OVERRIDE_PREFIX_PRESET) -> {
                    val preset = CrsCatalog.findById(s.removePrefix(OVERRIDE_PREFIX_PRESET))
                    preset?.let { "${it.titleRu} [${it.codeLabel}]" } ?: "Выбранная СК"
                }
                s.startsWith(OVERRIDE_PREFIX_PROJ4) -> "Пользовательская PROJ.4"
                else -> null
            }
        }

        /**
         * Геодезическое расстояние (гаверсинус по сфере WGS84) между двумя точками в метрах.
         */
        fun haversineDistanceMeters(a: Wgs84Point, b: Wgs84Point): Double {
            val r = 6_371_000.0
            val dLat = Math.toRadians(b.lat - a.lat)
            val dLon = Math.toRadians(b.lon - a.lon)
            val lat1 = Math.toRadians(a.lat)
            val lat2 = Math.toRadians(b.lat)
            val h = sin(dLat / 2.0) * sin(dLat / 2.0) +
                cos(lat1) * cos(lat2) * sin(dLon / 2.0) * sin(dLon / 2.0)
            return 2.0 * r * atan2(sqrt(h), sqrt((1.0 - h).coerceAtLeast(0.0)))
        }
    }
}
