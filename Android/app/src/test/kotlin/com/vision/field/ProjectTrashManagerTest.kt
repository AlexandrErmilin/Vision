package com.vision.field.data.project

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.data.gpkg.GpkgGeometryCodec
import com.vision.field.data.gpkg.GpkgTableDriver
import com.vision.field.data.gpkg.JdbcGpkgBridge
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ProjectTrashManagerTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun movesObjectWithFilesToTrashAndRestoresRowFilesAndGpkgGeometry() {
        val proj = tempFolder.newFolder("TrashProj")
        File(proj, "t").mkdirs()
        File(proj, "photos/t").mkdirs()
        File(proj, "photos/mask/t").mkdirs()

        val lasBytes = byteArrayOf(10, 20, 30, 40)
        val photoBytes = byteArrayOf(50, 60)
        val maskBytes = byteArrayOf(70, 80)

        File(proj, "t/t_0001.las").writeBytes(byteArrayOf(1))
        File(proj, "t/t_0002.las").writeBytes(lasBytes)
        File(proj, "photos/t/t_0002.jpg").writeBytes(photoBytes)
        File(proj, "photos/mask/t/t_0002_mask.png").writeBytes(maskBytes)

        val blob1 = GpkgGeometryCodec.encodePoint(30.31, 59.94, 4326)
        val blob2 = GpkgGeometryCodec.encodePoint(30.325, 59.955, 4326)

        val bridge = JdbcGpkgBridge()
        val gpkgFile = File(proj, "TrashProj_Tree_WGS.gpkg")
        bridge.open(gpkgFile, readOnly = false).use { db ->
            db.execute("CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY, organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL)")
            db.execute("INSERT INTO gpkg_spatial_ref_sys VALUES ('WGS 84', 4326, 'EPSG', 4326, 'GEOGCS[\"WGS 84\"]')")
            db.execute("CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT '', srs_id INTEGER)")
            db.execute("INSERT INTO gpkg_contents VALUES ('Tree', 'features', 'Tree', '', '', 4326)")
            db.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL, z INTEGER NOT NULL, m INTEGER NOT NULL)")
            db.execute("INSERT INTO gpkg_geometry_columns VALUES ('Tree', 'geom', 'POINT', 4326, 0, 0)")
            val colDefs = ProjectTableSchema.DEFAULT_COLUMNS.joinToString(", ") { c ->
                val sqlType = if (c in ProjectTableSchema.NUMERIC_STANDARD_COLUMNS) "REAL" else "TEXT"
                "${GpkgTableDriver.quoteIdent(c)} $sqlType"
            }
            db.execute("CREATE TABLE \"Tree\" (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom POINT, $colDefs)")
            val insertCols = ProjectTableSchema.DEFAULT_COLUMNS.joinToString(", ") { GpkgTableDriver.quoteIdent(it) }
            val placeholders = List(ProjectTableSchema.DEFAULT_COLUMNS.size + 1) { "?" }.joinToString(", ")
            db.execute("INSERT INTO \"Tree\" (geom, $insertCols) VALUES ($placeholders)", listOf(blob1, "t_0001.las", "Дерево", "Сосна", "20", "10", "12", "Хорошее", "", "", "", "", "30.31", "59.94", "59.94", "30.31", ""))
            db.execute("INSERT INTO \"Tree\" (geom, $insertCols) VALUES ($placeholders)", listOf(blob2, "t_0002.las", "Дерево", "Липа мелколистная", "28", "14", "18", "Удовлетворительное", "", "", "", "Шум", "30.325", "59.955", "59.955", "30.325", "photos/t/t_0002.jpg"))
        }

        val repo = ProjectRepository(bridge)
        val loaded = repo.loadProject(proj)
        assertEquals(2, loaded.rows.size)

        val fileOps = ProjectFileOperations(repo)
        val trash = ProjectTrashManager(repo, fileOps)

        // 1. Удаляем t_0002 в корзину без перенумерации
        val delRes = trash.moveObjectToTrash(loaded, rowId = 2L, renumberAfter = false)
        assertTrue(delRes.message, delRes.success)
        assertEquals(1, delRes.updatedTableData!!.rows.size)
        assertFalse(File(proj, "t/t_0002.las").exists())
        assertFalse(File(proj, "photos/t/t_0002.jpg").exists())
        assertFalse(File(proj, "photos/mask/t/t_0002_mask.png").exists())

        val gpkgAfterDel = GpkgTableDriver.read(gpkgFile, bridge)
        assertEquals(1, gpkgAfterDel.records.size)

        val entries = trash.listTrashEntries(proj)
        assertEquals(1, entries.size)
        assertEquals("t_0002.las", entries.first().fileName)
        assertTrue(entries.first().hasLas)
        assertEquals(1, entries.first().photoCount)

        // 2. Восстанавливаем объект из корзины
        val restoreRes = trash.restoreFromTrash(delRes.updatedTableData!!, entries.first().id)
        assertTrue(restoreRes.message, restoreRes.success)
        assertEquals(2, restoreRes.updatedTableData!!.rows.size)
        assertArrayEquals(lasBytes, File(proj, "t/t_0002.las").readBytes())
        assertArrayEquals(photoBytes, File(proj, "photos/t/t_0002.jpg").readBytes())
        assertArrayEquals(maskBytes, File(proj, "photos/mask/t/t_0002_mask.png").readBytes())
        assertTrue(trash.listTrashEntries(proj).isEmpty())

        // Проверяем, что GeoPackage получил восстановленную строку вместе с её бинарной геометрией
        val gpkgRestored = GpkgTableDriver.read(gpkgFile, bridge)
        assertEquals(2, gpkgRestored.records.size)
        val rec2 = gpkgRestored.records.first { it.values["FileName"] == "t_0002.las" }
        assertEquals("Липа мелколистная", rec2.values["Species"])
        assertEquals("Шум", rec2.values["Comment"])
        assertArrayEquals(blob2, rec2.geometry!!.rawBlob)
    }

    @Test
    fun movesSinglePhotoToTrashAndUpdatesPhotosColumn() {
        val proj = tempFolder.newFolder("TrashPhotoProj")
        File(proj, "photos/t").mkdirs()
        File(proj, "photos/mask/t").mkdirs()
        val p1 = File(proj, "photos/t/t_0001_1.jpg").apply { writeBytes(byteArrayOf(1)) }
        val p2 = File(proj, "photos/t/t_0001_2.jpg").apply { writeBytes(byteArrayOf(2)) }
        val m1 = File(proj, "photos/mask/t/t_0001_1_mask.png").apply { writeBytes(byteArrayOf(3)) }

        val row = ProjectObjectRow(
            rowId = 1L,
            values = ProjectTableSchema.DEFAULT_COLUMNS.associateWith { "" } + mapOf(
                "FileName" to "t_0001.las",
                "LifeForm" to "Дерево",
                "photos" to "photos/t/t_0001_1.jpg; photos/t/t_0001_2.jpg",
            ),
        )
        val data = ProjectTableData(
            projectDir = proj,
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = listOf(row),
        )

        val repo = ProjectRepository(JdbcGpkgBridge())
        val trash = ProjectTrashManager(repo, ProjectFileOperations(repo))
        val res = trash.moveSinglePhotoToTrash(data, rowId = 1L, photoFile = p1)
        assertTrue(res.message, res.success)
        assertFalse(p1.exists())
        assertFalse(m1.exists())
        assertTrue(p2.exists())
        assertEquals("photos/t/t_0001_2.jpg", res.updatedTableData!!.rows.first().photos)
        assertEquals(1, trash.listTrashEntries(proj).size)

        // Восстановление отдельного фото возвращает его в таблицу и на диск
        val restoreRes = trash.restoreFromTrash(res.updatedTableData!!, trash.listTrashEntries(proj).first().id)
        assertTrue(restoreRes.message, restoreRes.success)
        assertTrue(p1.exists())
        assertTrue(m1.exists())
        assertEquals(
            "photos/t/t_0001_2.jpg; photos/t/t_0001_1.jpg",
            restoreRes.updatedTableData!!.rows.first().photos,
        )
    }
}
