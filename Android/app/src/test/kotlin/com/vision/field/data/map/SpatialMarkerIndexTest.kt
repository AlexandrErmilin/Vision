package com.vision.field.data.map

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.data.crs.ProjectCoordinateResolver
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class SpatialMarkerIndexTest {

    @Test
    fun indexFiveThousandObjectsBuildsFastAndQueriesAccurately() {
        val rows = ArrayList<ProjectObjectRow>(5000)
        for (i in 1..5000) {
            val rowIdx = (i - 1) / 100
            val colIdx = (i - 1) % 100
            val lat = 60.0000 + rowIdx * 0.0001
            val lon = 30.2000 + colIdx * 0.0002
            val species = if (i % 10 == 0) "" else "Берёза"
            val diam = if (i % 10 == 0) "0" else "24"
            val status = when (i % 4) {
                0 -> "Аварийное"
                1 -> "Хорошее"
                2 -> "Удовлетворительное"
                else -> "Неудовлетворительное"
            }
            rows.add(
                ProjectObjectRow(
                    rowId = i.toLong(),
                    values = mapOf(
                        "FileName" to "t_${i.toString().padStart(4, '0')}.las",
                        "LifeForm" to "Дерево",
                        "Species" to species,
                        "Diam_cm" to diam,
                        "Status" to status,
                        "Lat" to lat.toString(),
                        "Lon" to lon.toString(),
                    ),
                )
            )
        }
        val table = ProjectTableData(
            projectDir = File("."),
            columns = listOf("FileName", "LifeForm", "Species", "Diam_cm", "Status", "Lat", "Lon"),
            rows = rows,
        )
        val coords = ProjectCoordinateResolver.resolve(table)

        val t0 = System.nanoTime()
        val index = SpatialMarkerIndex.build(table, coords)
        val elapsedMs = (System.nanoTime() - t0) / 1_000_000.0

        assertEquals(5000, index.allMarkers.size)
        assertTrue("Построение индекса заняло слишком много времени: $elapsedMs мс", elapsedMs < 1000.0)
        assertEquals(500, index.allMarkers.count { it.isUnfilled })

        val subMinNx = WebMercator.lonToNormX(30.2000)
        val subMaxNx = WebMercator.lonToNormX(30.2041)
        val subMinNy = WebMercator.latToNormY(60.0021)
        val subMaxNy = WebMercator.latToNormY(59.9999)
        val visible = index.queryViewport(subMinNx, subMaxNx, subMinNy, subMaxNy)
        assertTrue(visible.isNotEmpty() && visible.size < 5000)

        // При низком масштабе кластеризация сохраняет суммарное количество объектов + выбранный маркер отдельно
        val plan = SpatialMarkerIndex.buildRenderItems(
            visible = index.allMarkers,
            zoom = 13.5,
            selectedRowId = 42L,
            clusteringEnabled = true,
            clusterCellPx = 54f,
        )
        val totalRepresented = plan.singles.size + plan.clusters.sumOf { it.count }
        assertEquals(5000, totalRepresented)
        assertTrue(plan.singles.any { it.rowId == 42L })

        // Проверка hit-test при повороте карты на 90 градусов
        val target = index.byRowId[42L]!!
        val worldPx = WebMercator.worldSize(18.0)
        val centerNx = WebMercator.lonToNormX(target.lon)
        val centerNy = WebMercator.latToNormY(target.lat)
        val closePlan = SpatialMarkerIndex.buildRenderItems(
            visible = listOf(target),
            zoom = 18.0,
            selectedRowId = 42L,
            clusteringEnabled = true,
        )
        val (hit, _) = SpatialMarkerIndex.findNearestOnScreen(
            tapX = 402f,
            tapY = 298f,
            plan = closePlan,
            centerNormX = centerNx,
            centerNormY = centerNy,
            zoom = 18.0,
            viewWidthPx = 800f,
            viewHeightPx = 600f,
            rotationDeg = 90f,
            hitRadiusPx = 30f,
        )
        assertNotNull(hit)
        assertEquals(42L, hit?.rowId)
        assertTrue(worldPx > 0.0)
    }
}
