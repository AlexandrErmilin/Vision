package com.vision.field.data.map

import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.ProjectCoordinatesResult
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

enum class MarkerColorMode(
    val id: String,
    val titleRu: String,
) {
    BY_STATUS("BY_STATUS", "По состоянию"),
    BY_CLASS("BY_CLASS", "По разделу");

    companion object {
        fun fromId(id: String?): MarkerColorMode =
            entries.firstOrNull { it.id.equals(id?.trim(), ignoreCase = true) } ?: BY_STATUS
    }
}

data class IndexedMarker(
    val rowId: Long,
    val lat: Double,
    val lon: Double,
    val normX: Double,
    val normY: Double,
    val fileName: String,
    val shortLabel: String,
    val species: String,
    val diamCm: Double,
    val status: String,
    val objectClass: VisionObjectClass,
    val isUnfilled: Boolean,
    val statusColorArgb: Long,
    val classColorArgb: Long,
) {
    fun colorFor(mode: MarkerColorMode): Long = when (mode) {
        MarkerColorMode.BY_STATUS -> statusColorArgb
        MarkerColorMode.BY_CLASS -> classColorArgb
    }
}

data class MarkerCluster(
    val centerNormX: Double,
    val centerNormY: Double,
    val count: Int,
    val unfilledCount: Int,
    val containsSelected: Boolean,
    val representative: IndexedMarker,
)

data class MarkerRenderPlan(
    val singles: List<IndexedMarker>,
    val clusters: List<MarkerCluster>,
)

/**
 * Быстрый пространственный индекс на равномерной сетке 64×64 для 5 000+ объектов участка.
 * Обеспечивает мгновенный отбор видимых точек, группировку (кластеризацию) и поиск ближайшего маркера касанием.
 */
class SpatialMarkerIndex private constructor(
    val allMarkers: List<IndexedMarker>,
    val byRowId: Map<Long, IndexedMarker>,
    private val minNormX: Double,
    private val maxNormX: Double,
    private val minNormY: Double,
    private val maxNormY: Double,
    private val grid: Array<Array<MutableList<IndexedMarker>?>>,
) {

    fun queryViewport(
        viewMinNormX: Double,
        viewMaxNormX: Double,
        viewMinNormY: Double,
        viewMaxNormY: Double,
    ): List<IndexedMarker> {
        if (allMarkers.isEmpty()) return emptyList()
        if (viewMaxNormX < minNormX || viewMinNormX > maxNormX ||
            viewMaxNormY < minNormY || viewMinNormY > maxNormY
        ) {
            return emptyList()
        }

        val c0 = colFor(viewMinNormX)
        val c1 = colFor(viewMaxNormX)
        val r0 = rowFor(viewMinNormY)
        val r1 = rowFor(viewMaxNormY)

        val result = ArrayList<IndexedMarker>(min(allMarkers.size, 512))
        for (r in r0..r1) {
            val rowArr = grid[r]
            for (c in c0..c1) {
                val cell = rowArr[c] ?: continue
                for (i in cell.indices) {
                    val m = cell[i]
                    if (m.normX in viewMinNormX..viewMaxNormX && m.normY in viewMinNormY..viewMaxNormY) {
                        result.add(m)
                    }
                }
            }
        }
        return result
    }

    private fun colFor(nx: Double): Int {
        val span = (maxNormX - minNormX).coerceAtLeast(1e-12)
        val idx = (((nx - minNormX) / span) * (GRID_DIM - 1)).toInt()
        return idx.coerceIn(0, GRID_DIM - 1)
    }

    private fun rowFor(ny: Double): Int {
        val span = (maxNormY - minNormY).coerceAtLeast(1e-12)
        val idx = (((ny - minNormY) / span) * (GRID_DIM - 1)).toInt()
        return idx.coerceIn(0, GRID_DIM - 1)
    }

    companion object {
        private const val GRID_DIM = 64

        val EMPTY = SpatialMarkerIndex(
            allMarkers = emptyList(),
            byRowId = emptyMap(),
            minNormX = 0.0,
            maxNormX = 1.0,
            minNormY = 0.0,
            maxNormY = 1.0,
            grid = Array(GRID_DIM) { arrayOfNulls(GRID_DIM) },
        )

        fun build(
            tableData: ProjectTableData?,
            coordinatesResult: ProjectCoordinatesResult?,
        ): SpatialMarkerIndex {
            if (tableData == null || coordinatesResult == null || coordinatesResult.pointsByRowId.isEmpty()) {
                return EMPTY
            }

            val markers = ArrayList<IndexedMarker>(coordinatesResult.pointsByRowId.size)
            val byRow = HashMap<Long, IndexedMarker>(coordinatesResult.pointsByRowId.size)
            var minNx = Double.POSITIVE_INFINITY
            var maxNx = Double.NEGATIVE_INFINITY
            var minNy = Double.POSITIVE_INFINITY
            var maxNy = Double.NEGATIVE_INFINITY

            for (row in tableData.rows) {
                val pt = coordinatesResult.pointsByRowId[row.rowId] ?: continue
                if (!pt.isValid()) continue
                val nx = WebMercator.lonToNormX(pt.lon)
                val ny = WebMercator.latToNormY(pt.lat)
                val cls = row.objectClass
                val species = row.species
                val diam = row.diamCm
                val isUnfilled = (cls != VisionObjectClass.ANTHROPOGEN && species.isBlank()) ||
                    (cls == VisionObjectClass.TREE && diam <= 0.0)
                val shortLabel = row.fileName.substringBeforeLast('.').ifBlank { "#${row.rowId}" }
                val marker = IndexedMarker(
                    rowId = row.rowId,
                    lat = pt.lat,
                    lon = pt.lon,
                    normX = nx,
                    normY = ny,
                    fileName = row.fileName,
                    shortLabel = shortLabel,
                    species = species,
                    diamCm = diam,
                    status = row.status,
                    objectClass = cls,
                    isUnfilled = isUnfilled,
                    statusColorArgb = statusColorArgb(row.status),
                    classColorArgb = cls.colorArgb,
                )
                markers.add(marker)
                byRow[row.rowId] = marker
                if (nx < minNx) minNx = nx
                if (nx > maxNx) maxNx = nx
                if (ny < minNy) minNy = ny
                if (ny > maxNy) maxNy = ny
            }

            if (markers.isEmpty()) return EMPTY

            val spanX = (maxNx - minNx).coerceAtLeast(1e-9)
            val spanY = (maxNy - minNy).coerceAtLeast(1e-9)
            val grid = Array(GRID_DIM) { arrayOfNulls<MutableList<IndexedMarker>>(GRID_DIM) }
            for (m in markers) {
                val c = (((m.normX - minNx) / spanX) * (GRID_DIM - 1)).toInt().coerceIn(0, GRID_DIM - 1)
                val r = (((m.normY - minNy) / spanY) * (GRID_DIM - 1)).toInt().coerceIn(0, GRID_DIM - 1)
                val cell = grid[r][c] ?: ArrayList<IndexedMarker>(4).also { grid[r][c] = it }
                cell.add(m)
            }

            return SpatialMarkerIndex(
                allMarkers = markers,
                byRowId = byRow,
                minNormX = minNx,
                maxNormX = maxNx,
                minNormY = minNy,
                maxNormY = maxNy,
                grid = grid,
            )
        }

        fun statusColorArgb(status: String): Long {
            val s = status.trim().lowercase()
            return when {
                "авари" in s || "сухост" in s || "погиб" in s || "опас" in s -> 0xFFC62828
                "неудов" in s || "плох" in s || "слаб" in s -> 0xFFEF6C00
                "удов" in s || "средн" in s || "ослаб" in s -> 0xFFF9A825
                "хор" in s || "отлич" in s -> 0xFF2E7D32
                else -> 0xFF1565C0
            }
        }

        fun buildRenderItems(
            visible: List<IndexedMarker>,
            zoom: Double,
            selectedRowId: Long?,
            clusteringEnabled: Boolean,
            clusterCellPx: Float = 54f,
        ): MarkerRenderPlan {
            if (visible.isEmpty()) return MarkerRenderPlan(emptyList(), emptyList())
            if (!clusteringEnabled || zoom >= 16.5 || visible.size <= 80) {
                return MarkerRenderPlan(singles = visible, clusters = emptyList())
            }

            val worldPx = WebMercator.worldSize(zoom)
            val cellSize = clusterCellPx.toDouble().coerceAtLeast(24.0)
            val buckets = HashMap<Long, MutableList<IndexedMarker>>(visible.size / 2)
            var selectedMarker: IndexedMarker? = null

            for (m in visible) {
                if (m.rowId == selectedRowId) {
                    selectedMarker = m
                    continue
                }
                val cx = (m.normX * worldPx / cellSize).toLong()
                val cy = (m.normY * worldPx / cellSize).toLong()
                val key = (cx shl 32) xor (cy and 0xFFFFFFFFL)
                val list = buckets[key] ?: ArrayList<IndexedMarker>(4).also { buckets[key] = it }
                list.add(m)
            }

            val singles = ArrayList<IndexedMarker>(buckets.size)
            val clusters = ArrayList<MarkerCluster>(buckets.size / 2)

            for (group in buckets.values) {
                if (group.size == 1) {
                    singles.add(group[0])
                } else {
                    var sumX = 0.0
                    var sumY = 0.0
                    var unfilled = 0
                    for (m in group) {
                        sumX += m.normX
                        sumY += m.normY
                        if (m.isUnfilled) unfilled++
                    }
                    clusters.add(
                        MarkerCluster(
                            centerNormX = sumX / group.size,
                            centerNormY = sumY / group.size,
                            count = group.size,
                            unfilledCount = unfilled,
                            containsSelected = false,
                            representative = group[0],
                        )
                    )
                }
            }

            if (selectedMarker != null) {
                singles.add(selectedMarker)
            }
            return MarkerRenderPlan(singles = singles, clusters = clusters)
        }

        /**
         * Преобразует нормализованные координаты (nx, ny) в экранные пиксели (sx, sy)
         * с учётом центра камеры, масштаба и угла поворота карты [rotationDeg].
         */
        fun normToScreen(
            nx: Double,
            ny: Double,
            centerNormX: Double,
            centerNormY: Double,
            worldSizePx: Double,
            halfWidthPx: Float,
            halfHeightPx: Float,
            rotationDeg: Float,
        ): Pair<Float, Float> {
            val dx = ((nx - centerNormX) * worldSizePx).toFloat()
            val dy = ((ny - centerNormY) * worldSizePx).toFloat()
            if (rotationDeg == 0f) {
                return (halfWidthPx + dx) to (halfHeightPx + dy)
            }
            val rad = Math.toRadians(rotationDeg.toDouble())
            val cosA = cos(rad).toFloat()
            val sinA = sin(rad).toFloat()
            val rx = dx * cosA - dy * sinA
            val ry = dx * sinA + dy * cosA
            return (halfWidthPx + rx) to (halfHeightPx + ry)
        }

        /**
         * Поиск ближайшего одиночного маркера или кластера к точке касания экрана [tapX, tapY].
         */
        fun findNearestOnScreen(
            tapX: Float,
            tapY: Float,
            plan: MarkerRenderPlan,
            centerNormX: Double,
            centerNormY: Double,
            zoom: Double,
            viewWidthPx: Float,
            viewHeightPx: Float,
            rotationDeg: Float,
            hitRadiusPx: Float,
        ): Pair<IndexedMarker?, MarkerCluster?> {
            val worldSizePx = WebMercator.worldSize(zoom)
            val hw = viewWidthPx / 2f
            val hh = viewHeightPx / 2f
            val maxDistSq = hitRadiusPx * hitRadiusPx

            var bestMarker: IndexedMarker? = null
            var bestMarkerDistSq = maxDistSq
            for (m in plan.singles) {
                val (sx, sy) = normToScreen(m.normX, m.normY, centerNormX, centerNormY, worldSizePx, hw, hh, rotationDeg)
                val dx = sx - tapX
                val dy = sy - tapY
                val d2 = dx * dx + dy * dy
                if (d2 <= bestMarkerDistSq) {
                    bestMarkerDistSq = d2
                    bestMarker = m
                }
            }
            if (bestMarker != null) {
                return bestMarker to null
            }

            var bestCluster: MarkerCluster? = null
            var bestClusterDistSq = (hitRadiusPx * 1.25f) * (hitRadiusPx * 1.25f)
            for (c in plan.clusters) {
                val (sx, sy) = normToScreen(c.centerNormX, c.centerNormY, centerNormX, centerNormY, worldSizePx, hw, hh, rotationDeg)
                val dx = sx - tapX
                val dy = sy - tapY
                val d2 = dx * dx + dy * dy
                if (d2 <= bestClusterDistSq) {
                    bestClusterDistSq = d2
                    bestCluster = c
                }
            }
            return null to bestCluster
        }
    }
}
