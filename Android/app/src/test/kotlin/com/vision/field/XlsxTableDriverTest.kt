package com.vision.field.data.xlsx

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableSchema
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.zip.ZipFile

class XlsxTableDriverTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun roundTripsThreeThousandRowsWithExtraColumnsAndSpecialXmlChars() {
        val xlsx = File(tempFolder.root, "large_Tree_WGS.xlsx")
        val cols = ProjectTableSchema.DEFAULT_COLUMNS + listOf("PlotId", "TreeId", "CustomTag")
        val rows = (1..3000).map { idx ->
            ProjectObjectRow(
                rowId = idx.toLong(),
                values = mapOf(
                    "FileName" to String.format("t_%04d.las", idx),
                    "LifeForm" to "Дерево",
                    "Species" to if (idx % 2 == 0) "Берёза & Клён <тест>" else "Сосна",
                    "Diam_cm" to "${15 + (idx % 40)}.5",
                    "Height_m" to "12.3",
                    "Crown_Area_m2" to "8.4",
                    "Status" to "Хорошее",
                    "Comment" to if (idx == 1) "Заметка \"1\" & <проверка>" else "",
                    "Lat" to "59.951234",
                    "Lon" to "30.312345",
                    "PlotId" to "3",
                    "TreeId" to idx.toString(),
                    "CustomTag" to "Участок-$idx",
                ),
            )
        }

        XlsxTableDriver.write(xlsx, cols, rows)
        assertTrue(xlsx.exists() && xlsx.length() > 10_000L)

        // Лист должен называться ровно Tree (как в настольном Vision)
        ZipFile(xlsx).use { zip ->
            val wbXml = zip.getInputStream(zip.getEntry("xl/workbook.xml")).bufferedReader().readText()
            assertTrue("Expected sheet name=\"Tree\"", "name=\"Tree\"" in wbXml)
        }

        val readBack = XlsxTableDriver.read(xlsx)
        assertEquals(cols, readBack.columns)
        assertEquals(3000, readBack.rows.size)
        assertEquals("Заметка \"1\" & <проверка>", readBack.rows[0]["Comment"])
        assertEquals("Берёза & Клён <тест>", readBack.rows[1]["Species"])
        assertEquals("Участок-3000", readBack.rows[2999]["CustomTag"])
        assertEquals("59.951234", readBack.rows[0]["Lat"])
    }

    @Test
    fun readsRealDesktopVisionXlsxIfPresent() {
        val realXlsx = File("C:\\Vision\\Project\\2026-08-12_04_Komendantsky_3_GSH_crop_segm\\2026-08-12_04_Komendantsky_3_GSH_Tree_WGS.xlsx")
        if (!realXlsx.exists()) return

        val res = XlsxTableDriver.read(realXlsx)
        assertTrue(res.columns.contains("FileName"))
        assertTrue(res.columns.contains("Slant_Angle_deg"))
        assertTrue(res.rows.size >= 50)
        assertTrue(res.rows.first()["FileName"]?.endsWith(".las") == true)
    }
}
