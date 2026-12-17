package com.vision.field.data.crs

import com.vision.field.core.model.CrsInfo
import com.vision.field.core.model.GpkgGeometry
import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.storage.ProjectCrsOverrideCodec
import com.vision.field.data.gpkg.GpkgGeometryCodec
import com.vision.field.data.gpkg.JdbcGpkgBridge
import com.vision.field.data.project.ProjectRepository
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class ProjectCoordinateResolverTest {

    @Test
    fun resolvesProjectedUtmGpkgWithoutMutatingRawGeometryOrTableValues() {
        val blob1 = GpkgGeometryCodec.encodePoint(350000.0, 6648000.0, srsId = 32636)
        val row1 = ProjectObjectRow(
            rowId = 1L,
            gpkgFid = 1L,
            values = mapOf(
                "FileName" to "t_0001.las",
                "X" to "350000.0",
                "Y" to "6648000.0",
                "Lat" to "0.0",
                "Lon" to "0.0",
            ),
            geometry = GpkgGeometry(
                rawBlob = blob1.copyOf(),
                srsId = 32636,
                x = 350000.0,
                y = 6648000.0,
            ),
        )
        val crsUtm36 = CrsInfo(
            srsId = 32636,
            srsName = "WGS 84 / UTM zone 36N",
            organization = "EPSG",
            orgCoordsysId = 32636,
            definitionWkt = "",
        )
        val tableData = ProjectTableData(
            projectDir = File("."),
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = listOf(row1),
            crsInfo = crsUtm36,
        )

        val resolved = ProjectCoordinateResolver.resolve(tableData)
        assertEquals(1, resolved.resolvedCount)
        assertEquals(0, resolved.missingCount)
        assertFalse(resolved.needsManualCrsSelection)
        assertEquals(CoordinateSource.GPKG_REPROJECTED, resolved.sourceByRowId[1L])

        val pt = resolved.pointsByRowId[1L]!!
        assertEquals(59.9420468623, pt.lat, 1e-6)
        assertEquals(30.3149566373, pt.lon, 1e-6)

        // Неразрушающее свойство: исходные X/Y/Lat/Lon и rawBlob не изменились
        assertEquals("350000.0", tableData.rows.first().getField("X"))
        assertEquals("0.0", tableData.rows.first().getField("Lat"))
        assertArrayEquals(blob1, tableData.rows.first().geometry!!.rawBlob)
    }

    @Test
    fun promptsManualCrsForMetricCsvOnlyAndResolvesWithMsk78Override() {
        val row = ProjectObjectRow(
            rowId = 10L,
            values = mapOf(
                "FileName" to "t_0001.las",
                "X" to "113500.0",
                "Y" to "95200.0",
                "Lat" to "0.0",
                "Lon" to "0.0",
            ),
        )
        val csvOnlyTable = ProjectTableData(
            projectDir = File("."),
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = listOf(row),
            crsInfo = null,
        )

        val autoResult = ProjectCoordinateResolver.resolve(csvOnlyTable)
        assertEquals(0, autoResult.resolvedCount)
        assertTrue(autoResult.hasMetricXyWithoutWgs84)
        assertTrue(autoResult.needsManualCrsSelection)

        val manualSpec = CrsTransformer.OVERRIDE_PREFIX_PRESET + "msk_78"
        val manualResult = ProjectCoordinateResolver.resolve(csvOnlyTable, manualSpec)
        assertEquals(1, manualResult.resolvedCount)
        assertFalse(manualResult.needsManualCrsSelection)
        assertTrue(manualResult.isManualOverride)
        assertEquals(CoordinateSource.TABLE_XY_REPROJECTED, manualResult.sourceByRowId[10L])
        val pt = manualResult.pointsByRowId[10L]!!
        assertEquals(59.9441386291, pt.lat, 1e-5)
        assertEquals(30.3118682827, pt.lon, 1e-5)
    }

    @Test
    fun resolvesRealKomendantskyGpkgPointsCleanly() {
        val realDir = File("C:\\Vision\\Project\\2026-08-12_04_Komendantsky_3_GSH_crop_segm")
        if (!realDir.exists()) return

        val data = ProjectRepository(JdbcGpkgBridge()).loadProject(realDir)
        val res = ProjectCoordinateResolver.resolve(data)
        assertEquals(data.rows.size, res.resolvedCount)
        assertNotNull(res.bounds)
        assertTrue(res.bounds!!.centerLat in 59.0..61.0)
        assertTrue(res.bounds!!.centerLon in 29.0..31.0)
    }

    @Test
    fun serializesAndDeserializesCrsOverridesPerProject() {
        val orig = mapOf(
            "C:\\Projects\\Park\\Test_01" to "PRESET:msk_78",
            "/storage/emulated/0/Vision/Proj_2" to "PROJ4:+proj=tmerc +lon_0=30 +units=m +no_defs",
        )
        val encoded = ProjectCrsOverrideCodec.serialize(orig)
        val decoded = ProjectCrsOverrideCodec.deserialize(encoded)
        assertEquals(orig, decoded)
    }
}
