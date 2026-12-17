package com.vision.field.data.crs

import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.util.RussianTextUtils

enum class CoordinateSource {
    GPKG_WGS84,
    GPKG_REPROJECTED,
    TABLE_LAT_LON,
    TABLE_XY_REPROJECTED,
    NONE,
}

data class ProjectCoordinatesResult(
    val pointsByRowId: Map<Long, Wgs84Point>,
    val sourceByRowId: Map<Long, CoordinateSource>,
    val effectiveCrsLabel: String,
    val isManualOverride: Boolean,
    val resolvedCount: Int,
    val missingCount: Int,
    val hasMetricXyWithoutWgs84: Boolean,
    val needsManualCrsSelection: Boolean,
    val bounds: GeoBounds?,
)

/**
 * Неразрушающий вычислитель экранных координат WGS84 для карты и ориентирования в поле.
 * Никогда не изменяет исходные столбцы X/Y/Lat/Lon и бинарную геометрию GeoPackage.
 */
object ProjectCoordinateResolver {

    fun resolve(
        tableData: ProjectTableData,
        manualCrsOverrideSpec: String? = null,
    ): ProjectCoordinatesResult {
        val points = LinkedHashMap<Long, Wgs84Point>(tableData.rows.size)
        val sources = LinkedHashMap<Long, CoordinateSource>(tableData.rows.size)

        val overrideTransformer = CrsTransformer.fromOverrideSpec(manualCrsOverrideSpec)
        val gpkgTransformer = if (overrideTransformer == null) {
            CrsTransformer.fromCrsInfo(tableData.crsInfo)
        } else {
            null
        }

        val activeTransformer = overrideTransformer ?: gpkgTransformer
        val isManual = overrideTransformer != null
        val gpkgIsWgs84 = gpkgTransformer?.isIdentityWgs84 == true

        var anyMetricXyFound = false
        var minLat = Double.POSITIVE_INFINITY
        var maxLat = Double.NEGATIVE_INFINITY
        var minLon = Double.POSITIVE_INFINITY
        var maxLon = Double.NEGATIVE_INFINITY

        for (row in tableData.rows) {
            val geom = row.geometry
            val xVal = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("X"))
            val yVal = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("Y"))
            val latVal = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("Lat"))
            val lonVal = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("Lon"))

            val hasNonZeroXy = xVal != null && yVal != null && (xVal != 0.0 || yVal != 0.0)
            if (hasNonZeroXy) {
                anyMetricXyFound = true
            }

            val validTableWgs = if (
                latVal != null && lonVal != null &&
                latVal in -90.0..90.0 && lonVal in -180.0..180.0 &&
                (latVal != 0.0 || lonVal != 0.0)
            ) {
                Wgs84Point(lat = latVal, lon = lonVal)
            } else {
                null
            }

            var resolvedPoint: Wgs84Point? = null
            var source = CoordinateSource.NONE

            if (isManual && activeTransformer != null) {
                // Ручное переопределение СК: приоритетно пересчитываем геометрию GPKG или столбцы X/Y
                val gx = geom?.x
                val gy = geom?.y
                if (geom != null && !geom.isEmpty && gx != null && gy != null) {
                    resolvedPoint = activeTransformer.toWgs84(gx, gy)
                    if (resolvedPoint != null) {
                        source = CoordinateSource.GPKG_REPROJECTED
                    }
                }
                if (resolvedPoint == null && hasNonZeroXy) {
                    resolvedPoint = activeTransformer.toWgs84(xVal!!, yVal!!)
                    if (resolvedPoint != null) {
                        source = CoordinateSource.TABLE_XY_REPROJECTED
                    }
                }
                if (resolvedPoint == null && validTableWgs != null) {
                    resolvedPoint = validTableWgs
                    source = CoordinateSource.TABLE_LAT_LON
                }
            } else {
                // Автоматический режим
                val gx = geom?.x
                val gy = geom?.y
                if (geom != null && !geom.isEmpty && gx != null && gy != null) {
                    if (gpkgIsWgs84 || (tableData.crsInfo == null && gy in -90.0..90.0 && gx in -180.0..180.0 && (gx != 0.0 || gy != 0.0))) {
                        val direct = Wgs84Point(lat = gy, lon = gx)
                        if (direct.isValid()) {
                            resolvedPoint = direct
                            source = CoordinateSource.GPKG_WGS84
                        }
                    } else if (gpkgTransformer != null) {
                        resolvedPoint = gpkgTransformer.toWgs84(gx, gy)
                        if (resolvedPoint != null) {
                            source = CoordinateSource.GPKG_REPROJECTED
                        }
                    }
                }

                if (resolvedPoint == null && validTableWgs != null) {
                    resolvedPoint = validTableWgs
                    source = CoordinateSource.TABLE_LAT_LON
                }

                if (resolvedPoint == null && hasNonZeroXy && gpkgTransformer != null && !gpkgTransformer.isIdentityWgs84) {
                    resolvedPoint = gpkgTransformer.toWgs84(xVal!!, yVal!!)
                    if (resolvedPoint != null) {
                        source = CoordinateSource.TABLE_XY_REPROJECTED
                    }
                }
            }

            if (resolvedPoint != null) {
                points[row.rowId] = resolvedPoint
                sources[row.rowId] = source
                if (resolvedPoint.lat < minLat) minLat = resolvedPoint.lat
                if (resolvedPoint.lat > maxLat) maxLat = resolvedPoint.lat
                if (resolvedPoint.lon < minLon) minLon = resolvedPoint.lon
                if (resolvedPoint.lon > maxLon) maxLon = resolvedPoint.lon
            } else {
                sources[row.rowId] = CoordinateSource.NONE
            }
        }

        val resolvedCount = points.size
        val missingCount = (tableData.rows.size - resolvedCount).coerceAtLeast(0)
        val hasMetricWithoutWgs = resolvedCount == 0 && anyMetricXyFound
        val needsManualSelection = hasMetricWithoutWgs && !isManual

        val crsLabel = when {
            isManual && activeTransformer != null -> activeTransformer.label
            gpkgTransformer != null -> gpkgTransformer.label
            tableData.crsInfo != null -> "${tableData.crsInfo.organization}:${tableData.crsInfo.orgCoordsysId} (${tableData.crsInfo.srsName})"
            resolvedCount > 0 -> "WGS 84 (из столбцов Широта / Долгота)"
            anyMetricXyFound -> "Местные X, Y (система координат не задана)"
            else -> "Координаты отсутствуют"
        }

        val bounds = if (resolvedCount > 0 && minLat.isFinite()) {
            GeoBounds(minLat = minLat, maxLat = maxLat, minLon = minLon, maxLon = maxLon)
        } else {
            null
        }

        return ProjectCoordinatesResult(
            pointsByRowId = points,
            sourceByRowId = sources,
            effectiveCrsLabel = crsLabel,
            isManualOverride = isManual,
            resolvedCount = resolvedCount,
            missingCount = missingCount,
            hasMetricXyWithoutWgs84 = hasMetricWithoutWgs,
            needsManualCrsSelection = needsManualSelection,
            bounds = bounds,
        )
    }
}
