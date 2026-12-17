package com.vision.field.data.gpkg

import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.storage.AtomicFileWriter
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class GpkgTableDriverTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun encodesAndDecodesGeoPackagePointBlobAndTriggerFunctions() {
        val blob = GpkgGeometryCodec.encodePoint(x = 30.3158, y = 59.9390, srsId = 4326)
        assertEquals(0, GpkgGeometryCodec.stIsEmpty(blob))
        assertEquals(30.3158, GpkgGeometryCodec.stMinX(blob)!!, 1e-7)
        assertEquals(30.3158, GpkgGeometryCodec.stMaxX(blob)!!, 1e-7)
        assertEquals(59.9390, GpkgGeometryCodec.stMinY(blob)!!, 1e-7)
        assertEquals(59.9390, GpkgGeometryCodec.stMaxY(blob)!!, 1e-7)

        val decoded = GpkgGeometryCodec.decode(blob)
        assertNotNull(decoded)
        assertFalse(decoded!!.isEmpty)
        assertEquals(4326, decoded.srsId)
    }

    @Test
    fun readsAndUpdatesRealOrSyntheticGpkgPreservingGeometryAndIntegrity() {
        val bridge = JdbcGpkgBridge()
        val sourceReal = File("C:\\Vision\\Project\\2026-08-12_04_Komendantsky_3_GSH_crop_segm\\2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.gpkg")
        val workGpkg = File(tempFolder.root, "work_Tree_WGS.gpkg")

        if (sourceReal.exists()) {
            AtomicFileWriter.copyFileExact(sourceReal, workGpkg)
        } else {
            createSyntheticGpkg(workGpkg, bridge)
        }

        val initial = GpkgTableDriver.read(workGpkg, bridge)
        assertTrue(initial.records.isNotEmpty())
        val firstBlobBefore = initial.records.first().geometry!!.rawBlob.copyOf()
        val firstFid = initial.records.first().fid

        val columns = initial.columns + "FieldNoteExtra"
        val rows = initial.records.mapIndexed { idx, rec ->
            com.vision.field.core.model.ProjectObjectRow(
                rowId = (idx + 1).toLong(),
                gpkgFid = rec.fid,
                values = if (idx == 0) {
                    rec.values + mapOf(
                        "Species" to "Берёза повислая",
                        "Diam_cm" to "33.5",
                        "Comment" to "Проверено на Android",
                        "FieldNoteExtra" to "Метка-1",
                    )
                } else {
                    rec.values + mapOf("FieldNoteExtra" to "")
                },
                geometry = rec.geometry,
            )
        }

        val stagedTmp = File(tempFolder.root, "staged_Tree_WGS.gpkg")
        val tableData = ProjectTableData(
            projectDir = tempFolder.root,
            columns = columns,
            rows = rows,
            gpkgPath = workGpkg,
            gpkgTableName = initial.tableName,
            gpkgGeomColumn = initial.geomColumn,
            gpkgFidColumn = initial.fidColumn,
            crsInfo = initial.crsInfo,
        )

        GpkgTableDriver.writeToStagedCopy(workGpkg, stagedTmp, tableData, bridge)

        val after = GpkgTableDriver.read(stagedTmp, bridge)
        assertEquals(rows.size, after.records.size)
        assertEquals(firstFid, after.records.first().fid)
        assertEquals("Берёза повислая", after.records.first().values["Species"])
        assertEquals("Проверено на Android", after.records.first().values["Comment"])
        assertEquals("Метка-1", after.records.first().values["FieldNoteExtra"])
        // Бинарная геометрия НЕ должна измениться ни на один байт
        assertArrayEquals(firstBlobBefore, after.records.first().geometry!!.rawBlob)
    }

    private fun createSyntheticGpkg(target: File, bridge: JdbcGpkgBridge) {
        bridge.open(target, readOnly = false).use { db ->
            db.execute("CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY, organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL)")
            db.execute("INSERT INTO gpkg_spatial_ref_sys VALUES ('WGS 84', 4326, 'EPSG', 4326, 'GEOGCS[\"WGS 84\"]')")
            db.execute("CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT '', srs_id INTEGER)")
            db.execute("INSERT INTO gpkg_contents VALUES ('Tree', 'features', 'Tree', '', '', 4326)")
            db.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL, z INTEGER NOT NULL, m INTEGER NOT NULL)")
            db.execute("INSERT INTO gpkg_geometry_columns VALUES ('Tree', 'geom', 'POINT', 4326, 0, 0)")
            db.execute("CREATE TABLE \"Tree\" (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom POINT, FileName TEXT, LifeForm TEXT, Species TEXT, Diam_cm REAL, Comment TEXT)")
            val ptBlob = GpkgGeometryCodec.encodePoint(30.31, 59.94, 4326)
            db.execute(
                "INSERT INTO \"Tree\" (geom, FileName, LifeForm, Species, Diam_cm, Comment) VALUES (?, ?, ?, ?, ?, ?)",
                listOf(ptBlob, "t_0001.las", "Дерево", "Сосна", 25.0, ""),
            )
        }
    }
}
