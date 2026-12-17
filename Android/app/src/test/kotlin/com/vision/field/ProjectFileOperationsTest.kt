package com.vision.field.data.project

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.core.util.SimpleJson
import com.vision.field.data.csv.CsvTableDriver
import com.vision.field.data.gpkg.GpkgGeometryCodec
import com.vision.field.data.gpkg.GpkgTableDriver
import com.vision.field.data.gpkg.JdbcGpkgBridge
import com.vision.field.data.xlsx.XlsxTableDriver
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ProjectFileOperationsTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun changesObjectClassRenumbersGapFreeMovesMasksUpdatesCameraMetaAndAllTables() {
        val proj = tempFolder.newFolder("Stage4RenumberProj")
        File(proj, "t").mkdirs()
        File(proj, "b").mkdirs()
        File(proj, "photos/t").mkdirs()
        File(proj, "photos/b").mkdirs()
        File(proj, "photos/mask/t").mkdirs()
        File(proj, "photos/config").mkdirs()

        val lasT1Bytes = byteArrayOf(0x4C, 0x41, 0x53, 0x46, 1, 2, 3, 4) // фейковые байты .las — никогда не читаются парсером
        val lasT2Bytes = byteArrayOf(0x4C, 0x41, 0x53, 0x46, 5, 6, 7, 8)
        val lasT3Bytes = byteArrayOf(0x4C, 0x41, 0x53, 0x46, 9, 10, 11, 12)
        val lasT2BakBytes = byteArrayOf(99, 98, 97)

        File(proj, "t/t_0001.las").writeBytes(lasT1Bytes)
        File(proj, "t/t_0002.las").writeBytes(lasT2Bytes)
        File(proj, "t/t_0002.las.bak").writeBytes(lasT2BakBytes)
        File(proj, "t/t_0005.las").writeBytes(lasT3Bytes)

        // Фотографии (у t_0002 две фотографии и две маски; у t_0005 одно фото; у t_0001 фото не создано)
        File(proj, "photos/t/t_0002_1.jpg").writeBytes(byteArrayOf(11, 12))
        File(proj, "photos/t/t_0002_2.jpg").writeBytes(byteArrayOf(13, 14))
        File(proj, "photos/mask/t/t_0002_1_mask.png").writeBytes(byteArrayOf(21, 22))
        File(proj, "photos/mask/t/t_0002_2_mask.png").writeBytes(byteArrayOf(23, 24))
        File(proj, "photos/t/t_0005.jpg").writeBytes(byteArrayOf(31, 32))
        File(proj, "photos/mask/t/t_0005_mask.png").writeBytes(byteArrayOf(41, 42))

        // Неучтённый файл-сирота в целевом пути b/b_0001.las (должен сохраниться в _orphans_backup_*)
        val orphanBytes = byteArrayOf(77, 78, 79)
        File(proj, "b/b_0001.las").writeBytes(orphanBytes)

        val cameraMetaFile = File(proj, "photos/config/camera_meta.json")
        cameraMetaFile.writeText(
            """
            {
              "photos/t/t_0002_1.jpg": {
                "image_name": "t_0002_1.jpg",
                "las_file": "t/t_0002.las",
                "fx": 1200.0
              },
              "photos/t/t_0005.jpg": {
                "image_name": "t_0005.jpg",
                "las_file": "t/t_0005.las",
                "fx": 1200.0
              }
            }
            """.trimIndent(),
            Charsets.UTF_8,
        )

        val bridge = JdbcGpkgBridge()
        val gpkgFile = File(proj, "Stage4RenumberProj_Tree_WGS.gpkg")
        val initialRows = listOf(
            makeRow(1L, "t_0001.las", "Дерево", "Сосна обыкновенная", 30.31, 59.94, ""),
            makeRow(2L, "t_0002.las", "Дерево", "Кизильник блестящий", 30.32, 59.95, "photos/t/t_0002_1.jpg; photos/t/t_0002_2.jpg"),
            makeRow(3L, "t_0005.las", "Дерево", "Берёза повислая", 30.33, 59.96, "photos/t/t_0005.jpg"),
        )
        createInitialGpkg(gpkgFile, bridge, initialRows)

        val tableData = ProjectTableData(
            projectDir = proj,
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = initialRows,
            csvPath = File(proj, "Stage4RenumberProj_Tree_WGS.csv"),
            xlsxPath = File(proj, "Stage4RenumberProj_Tree_WGS.xlsx"),
            gpkgPath = gpkgFile,
        )

        val repo = ProjectRepository(bridge)
        val ops = ProjectFileOperations(repo)

        // Переносим объект t_0002 (rowId = 2) из Дерева (t) в Кустарники (b)
        val result = ops.changeObjectClass(tableData, rowId = 2L, targetClass = VisionObjectClass.BUSH)
        assertTrue(result.message, result.success)

        val updated = result.updatedTableData!!
        assertEquals(3, updated.rows.size)
        // t_0001 остался t_0001, t_0005 сжался без пропусков в t_0002, бывший t_0002 стал b_0001
        assertEquals(listOf("t_0001.las", "t_0002.las", "b_0001.las"), updated.rows.map { it.fileName })
        assertEquals(listOf("Дерево", "Дерево", "Кустарник"), updated.rows.map { it.lifeForm })

        // Проверяем файлы на диске и точное совпадение байтов .las и .bak
        assertArrayEquals(lasT1Bytes, File(proj, "t/t_0001.las").readBytes())
        assertArrayEquals(lasT3Bytes, File(proj, "t/t_0002.las").readBytes())
        assertArrayEquals(lasT2Bytes, File(proj, "b/b_0001.las").readBytes())
        assertArrayEquals(lasT2BakBytes, File(proj, "b/b_0001.las.bak").readBytes())
        assertFalse(File(proj, "t/t_0005.las").exists())

        // Фото и маски перемещены и переименованы корректно
        assertTrue(File(proj, "photos/t/t_0002.jpg").isFile)
        assertTrue(File(proj, "photos/mask/t/t_0002_mask.png").isFile)
        assertTrue(File(proj, "photos/b/b_0001_1.jpg").isFile)
        assertTrue(File(proj, "photos/b/b_0001_2.jpg").isFile)
        assertTrue(File(proj, "photos/mask/b/b_0001_1_mask.png").isFile)
        assertTrue(File(proj, "photos/mask/b/b_0001_2_mask.png").isFile)

        // Временной папки _tmp_ren_* не осталось, а неучтённый файл спасён в _orphans_backup_*
        assertTrue(proj.listFiles().orEmpty().none { it.name.startsWith("_tmp_ren_") })
        val orphanBackup = proj.listFiles().orEmpty().firstOrNull { it.name.startsWith("_orphans_backup_") }
        assertTrue(orphanBackup != null)
        assertArrayEquals(orphanBytes, File(orphanBackup, "b/b_0001.las").readBytes())

        // camera_meta.json обновлён и создана резервная копия .json.bak
        assertTrue(File(proj, "photos/config/camera_meta.json.bak").isFile)
        val metaObj = SimpleJson.parse(cameraMetaFile.readText(Charsets.UTF_8)).asObjectOrNull()!!
        val movedBushEntry = metaObj["photos/b/b_0001_1.jpg"]!!.asObjectOrNull()!!
        assertEquals("b_0001_1.jpg", movedBushEntry["image_name"]?.asStringOrNull())
        assertEquals("b/b_0001.las", movedBushEntry["las_file"]?.asStringOrNull())
        val movedTreeEntry = metaObj["photos/t/t_0002.jpg"]!!.asObjectOrNull()!!
        assertEquals("t_0002.jpg", movedTreeEntry["image_name"]?.asStringOrNull())
        assertEquals("t/t_0002.las", movedTreeEntry["las_file"]?.asStringOrNull())

        // Все 3 табличных формата синхронизированы
        val csvRead = CsvTableDriver.read(File(proj, "Stage4RenumberProj_Tree_WGS.csv"))
        val xlsxRead = XlsxTableDriver.read(File(proj, "Stage4RenumberProj_Tree_WGS.xlsx"))
        val gpkgRead = GpkgTableDriver.read(gpkgFile, bridge)
        assertEquals(listOf("t_0001.las", "t_0002.las", "b_0001.las"), csvRead.rows.map { it["FileName"] })
        assertEquals(listOf("t_0001.las", "t_0002.las", "b_0001.las"), xlsxRead.rows.map { it["FileName"] })
        assertEquals(3, gpkgRead.records.size)
        assertEquals("photos/b/b_0001_1.jpg; photos/b/b_0001_2.jpg", updated.rows[2].photos)
    }

    @Test
    fun komendantskyClassMoveAndTrashRoundTripPassesDesktopValidator() {
        val srcRoot = File("C:\\Vision\\Project\\2026-08-12_04_Komendantsky_3_GSH_crop_segm")
        val pyExe = File("C:\\Vision\\.venv\\Scripts\\python.exe")
        if (!srcRoot.isDirectory || !pyExe.isFile) return

        val copyDir = tempFolder.newFolder("Komendantsky_Stage4")
        srcRoot.copyRecursively(copyDir, overwrite = true)

        val bridge = JdbcGpkgBridge()
        val repo = ProjectRepository(bridge)
        val ops = ProjectFileOperations(repo)
        val trash = ProjectTrashManager(repo, ops)

        val loaded = repo.loadProject(copyDir)
        assertEquals(51, loaded.rows.size)

        // Переносим первый объект из t в Кустарники (b)
        val firstTree = loaded.rows.first { it.fileName.startsWith("t_") }
        val moveRes = ops.changeObjectClass(loaded, firstTree.rowId, VisionObjectClass.BUSH)
        assertTrue(moveRes.message, moveRes.success)
        val afterMove = moveRes.updatedTableData!!

        // Переносим один объект в корзину .vision_trash и сразу восстанавливаем
        val victim = afterMove.rows.last()
        val delRes = trash.moveObjectToTrash(afterMove, victim.rowId, renumberAfter = false)
        assertTrue(delRes.message, delRes.success)
        val entryId = trash.listTrashEntries(copyDir).first().id
        val restoreRes = trash.restoreFromTrash(delRes.updatedTableData!!, entryId)
        assertTrue(restoreRes.message, restoreRes.success)
        assertEquals(51, restoreRes.updatedTableData!!.rows.size)

        // Сквозная проверка настольным Python ProjectDataManager + project_validator.validate_project()
        val pyScript = """
            import sys
            sys.path.insert(0, r'C:\Vision')
            from attribute_model import ProjectDataManager
            from project_validator import validate_project
            pm = ProjectDataManager(r'${copyDir.absolutePath}')
            res = validate_project(pm)
            summary = res['summary']
            print('SUMMARY:', summary)
            for iss in res['issues']:
                print(iss.severity, iss.category, iss.filename, iss.message)
            assert summary['total_rows'] == 51, summary
            assert summary['errors'] == 0, summary
            assert summary['warnings'] == 0, summary
        """.trimIndent()

        val proc = ProcessBuilder(pyExe.absolutePath, "-c", pyScript)
            .redirectErrorStream(true)
            .start()
        val output = proc.inputStream.bufferedReader(Charsets.UTF_8).readText()
        val exitCode = proc.waitFor()
        assertEquals("Desktop Python validation failed:\n$output", 0, exitCode)
    }

    private fun makeRow(
        fidAndId: Long,
        fileName: String,
        lifeForm: String,
        species: String,
        lon: Double,
        lat: Double,
        photos: String,
    ): ProjectObjectRow {
        val blob = GpkgGeometryCodec.encodePoint(lon, lat, 4326)
        val values = linkedMapOf(
            "FileName" to fileName,
            "LifeForm" to lifeForm,
            "Species" to species,
            "Diam_cm" to "20.0",
            "Height_m" to "10.0",
            "Crown_Area_m2" to "15.0",
            "Status" to "Хорошее",
            "Habitus" to "",
            "Crown_Defects" to "",
            "Stem_Defects" to "",
            "Comment" to "",
            "X" to lon.toString(),
            "Y" to lat.toString(),
            "Lat" to lat.toString(),
            "Lon" to lon.toString(),
            "photos" to photos,
        )
        return ProjectObjectRow(
            rowId = fidAndId,
            gpkgFid = fidAndId,
            values = values,
            geometry = GpkgGeometryCodec.decode(blob),
        )
    }

    private fun createInitialGpkg(target: File, bridge: JdbcGpkgBridge, rows: List<ProjectObjectRow>) {
        bridge.open(target, readOnly = false).use { db ->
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
            for (r in rows) {
                val args: List<Any?> = listOf(r.geometry?.rawBlob) + ProjectTableSchema.DEFAULT_COLUMNS.map { c -> r.getField(c) }
                db.execute("INSERT INTO \"Tree\" (geom, $insertCols) VALUES ($placeholders)", args)
            }
        }
    }
}
