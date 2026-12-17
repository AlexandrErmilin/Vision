package com.vision.field.core.storage

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.data.gpkg.GpkgGeometryCodec
import com.vision.field.data.gpkg.GpkgTableDriver
import com.vision.field.data.gpkg.JdbcGpkgBridge
import com.vision.field.data.photo.CameraPhotoHelper
import com.vision.field.data.project.ProjectFileOperations
import com.vision.field.data.project.ProjectRepository
import com.vision.field.data.project.ProjectTrashManager
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class StorageRoutingTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    /**
     * Обёртка над DirectProjectStorage, регистрирующая все затронутые пути,
     * чтобы убедиться в отсутствии прямой записи в папку проекта в обход ProjectStorage.
     */
    private class RecordingProjectStorage(
        stagingRoot: File,
    ) : DirectProjectStorage(stagingRoot) {
        val touchedCanonicalPaths = LinkedHashSet<String>()

        private fun record(file: File) {
            touchedCanonicalPaths.add(canonical(file))
        }

        override fun ensureDir(dir: File) {
            record(dir)
            super.ensureDir(dir)
        }

        override fun writeBytes(target: File, bytes: ByteArray) {
            record(target)
            super.writeBytes(target, bytes)
        }

        override fun publishFile(localSource: File, target: File, bakSuffix: String?) {
            record(target)
            if (bakSuffix != null) {
                record(AtomicFileWriter.backupFileFor(target, bakSuffix))
            }
            super.publishFile(localSource, target, bakSuffix)
        }

        override fun copyLocalInto(localSource: File, target: File) {
            record(target)
            super.copyLocalInto(localSource, target)
        }

        override fun move(src: File, dst: File) {
            record(src)
            record(dst)
            super.move(src, dst)
        }

        override fun delete(file: File): Boolean {
            if (file.exists()) {
                file.walkTopDown().forEach { record(it) }
            } else {
                record(file)
            }
            return super.delete(file)
        }

        companion object {
            fun canonical(f: File): String = runCatching { f.canonicalPath }.getOrElse { f.absolutePath }
        }
    }

    @Test
    fun allProjectWritesRouteThroughProjectStorage() {
        val proj = tempFolder.newFolder("RoutedProj")
        val staging = tempFolder.newFolder("staging")
        val recording = RecordingProjectStorage(staging)

        File(proj, "t").mkdirs()
        File(proj, "b").mkdirs()
        File(proj, "photos/t").mkdirs()
        File(proj, "photos/mask/t").mkdirs()
        File(proj, "photos/config").mkdirs()

        File(proj, "t/t_0001.las").writeBytes(byteArrayOf(1, 2, 3))
        File(proj, "t/t_0002.las").writeBytes(byteArrayOf(4, 5, 6))
        File(proj, "photos/t/t_0002.jpg").writeBytes(byteArrayOf(10, 11))
        File(proj, "photos/mask/t/t_0002_mask.png").writeBytes(byteArrayOf(12, 13))
        File(proj, "photos/config/camera_meta.json").writeText(
            """{"photos/t/t_0002.jpg": {"image_name": "t_0002.jpg", "las_file": "t/t_0002.las"}}""",
            Charsets.UTF_8,
        )

        val bridge = JdbcGpkgBridge()
        val gpkgFile = File(proj, "RoutedProj_Tree_WGS.gpkg")
        val initialRows = listOf(
            makeRow(1L, "t_0001.las", "Дерево", "Сосна", 30.31, 59.94, ""),
            makeRow(2L, "t_0002.las", "Дерево", "Кизильник", 30.32, 59.95, "photos/t/t_0002.jpg"),
        )
        createGpkg(gpkgFile, bridge, initialRows)

        var data = ProjectTableData(
            projectDir = proj,
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = initialRows,
            csvPath = File(proj, "RoutedProj_Tree_WGS.csv"),
            xlsxPath = File(proj, "RoutedProj_Tree_WGS.xlsx"),
            gpkgPath = gpkgFile,
        )

        val snapshotBefore = snapshotFiles(proj)

        val repo = ProjectRepository(bridge)
        val fileOps = ProjectFileOperations(repo)
        val trash = ProjectTrashManager(repo, fileOps)

        // 1. Сохранение таблиц
        val saveRes = repo.saveProject(data, recording)
        assertTrue(saveRes.message, saveRes.success)
        data = saveRes.updatedTableData!!

        // 2. Перенос объекта в другой раздел
        val moveRes = fileOps.changeObjectClass(data, rowId = 2L, targetClass = VisionObjectClass.BUSH, storage = recording)
        assertTrue(moveRes.message, moveRes.success)
        data = moveRes.updatedTableData!!

        // 3. Съёмка фото с камеры во временный локальный файл и сохранение в проект
        val camTmp = tempFolder.newFile("cam_shot.jpg").apply { writeBytes(byteArrayOf(77, 88, 99)) }
        val camRes = CameraPhotoHelper.commitCapturedPhoto(data, rowId = 1L, tempCaptureFile = camTmp, repository = repo, storage = recording)
        assertTrue(camRes.message, camRes.success)
        data = camRes.updatedTableData!!

        // 4. Удаление объекта в корзину и восстановление
        val delRes = trash.moveObjectToTrash(data, rowId = 1L, renumberAfter = false, storage = recording)
        assertTrue(delRes.message, delRes.success)
        data = delRes.updatedTableData!!

        val entryId = trash.listTrashEntries(proj).first().id
        val restoreRes = trash.restoreFromTrash(data, entryId, storage = recording)
        assertTrue(restoreRes.message, restoreRes.success)

        val snapshotAfter = snapshotFiles(proj)

        // Все созданные, удалённые или изменённые файлы внутри проекта обязаны пройти через ProjectStorage
        val allObservedFiles = snapshotBefore.keys + snapshotAfter.keys
        val changedFiles = allObservedFiles.filter { path ->
            snapshotBefore[path] != snapshotAfter[path]
        }
        assertTrue("Должны быть зафиксированы изменения файлов", changedFiles.isNotEmpty())

        for (changedPath in changedFiles) {
            assertTrue(
                "Путь изменён в обход ProjectStorage: $changedPath",
                changedPath in recording.touchedCanonicalPaths,
            )
        }
    }

    private fun snapshotFiles(root: File): Map<String, Pair<Long, Long>> {
        val map = LinkedHashMap<String, Pair<Long, Long>>()
        root.walkTopDown().filter { it.isFile }.forEach { f ->
            map[RecordingProjectStorage.canonical(f)] = f.length() to f.lastModified()
        }
        return map
    }

    private fun makeRow(
        id: Long,
        fileName: String,
        lifeForm: String,
        species: String,
        lon: Double,
        lat: Double,
        photos: String,
    ): ProjectObjectRow {
        val blob = GpkgGeometryCodec.encodePoint(lon, lat, 4326)
        val values = ProjectTableSchema.DEFAULT_COLUMNS.associateWith { "" }.toMutableMap()
        values["FileName"] = fileName
        values["LifeForm"] = lifeForm
        values["Species"] = species
        values["Status"] = "Хорошее"
        values["X"] = lon.toString()
        values["Y"] = lat.toString()
        values["Lat"] = lat.toString()
        values["Lon"] = lon.toString()
        values["photos"] = photos
        return ProjectObjectRow(
            rowId = id,
            gpkgFid = id,
            values = values,
            geometry = GpkgGeometryCodec.decode(blob),
        )
    }

    private fun createGpkg(target: File, bridge: JdbcGpkgBridge, rows: List<ProjectObjectRow>) {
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
