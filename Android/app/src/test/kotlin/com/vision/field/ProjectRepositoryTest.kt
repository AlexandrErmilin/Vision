package com.vision.field.data.project

import com.vision.field.data.csv.CsvTableDriver
import com.vision.field.data.gpkg.JdbcGpkgBridge
import com.vision.field.data.gpkg.GpkgTableDriver
import com.vision.field.data.xlsx.XlsxTableDriver
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ProjectRepositoryTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun loadsEditsSavesAllThreeFormatsWithBackupsAndPreservesExtraColumns() {
        val sourceDir = File("C:\\Vision\\Project\\2026-08-12_04_Komendantsky_3_GSH_crop_segm")
        if (!sourceDir.exists()) return

        val projDir = tempFolder.newFolder("Komendantsky_Copy")
        for (ext in listOf("csv", "xlsx", "gpkg")) {
            val src = File(sourceDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.$ext")
            src.copyTo(File(projDir, src.name), overwrite = true)
        }

        val repo = ProjectRepository(JdbcGpkgBridge())
        val loaded = repo.loadProject(projDir)

        assertTrue(loaded.rows.size >= 50)
        assertTrue(loaded.extraColumns.contains("Slant_Angle_deg"))

        val firstRow = loaded.rows.first()
        val slantBefore = firstRow.getField("Slant_Angle_deg")
        val edited = loaded.updateRow(
            rowId = firstRow.rowId,
            updates = mapOf(
                "Species" to "Дуб черешчатый",
                "Diam_cm" to "44.2",
                "Comment" to "Тест Этапа 2",
            ),
        )

        val saveRes = repo.saveProject(edited)
        assertTrue(saveRes.message, saveRes.success)
        assertEquals(listOf("CSV", "Excel", "GeoPackage"), saveRes.savedFormats)

        // Резервные копии .bak созданы для всех трёх форматов
        assertTrue(File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.csv.bak").exists())
        assertTrue(File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.xlsx.bak").exists())
        assertTrue(File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.gpkg.bak").exists())

        // Перечитываем все три файла по отдельности и проверяем синхронизацию и сохранность доп. столбцов
        val csvBack = CsvTableDriver.read(File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.csv"))
        val xlsxBack = XlsxTableDriver.read(File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.xlsx"))
        val gpkgBack = GpkgTableDriver.read(
            File(projDir, "2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.gpkg"),
            JdbcGpkgBridge(),
        )

        for (map in listOf(csvBack.rows.first(), xlsxBack.rows.first(), gpkgBack.records.first().values)) {
            assertEquals("Дуб черешчатый", map["Species"])
            assertEquals("44.2", map["Diam_cm"])
            assertEquals("Тест Этапа 2", map["Comment"])
            assertEquals(slantBefore, map["Slant_Angle_deg"])
        }
    }
}
