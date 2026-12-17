package com.vision.field.data.csv

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableSchema
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.nio.charset.Charset

class CsvTableDriverTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun readsSemicolonCp1251QuotedAndMultilineCsv() {
        val csv = tempFolder.newFile("legacy_cp1251.csv")
        val content = "FileName;Species;Diam_cm;Comment;PlotId\r\n" +
            "t_0001.las;\"Берёза; повислая\";24.5;\"Сухобочина\r\nна юг\";101\r\n" +
            "t_0002.las;\"Сосна \"\"обыкновенная\"\"\";31.0;nan;102\r\n"
        csv.writeBytes(content.toByteArray(Charset.forName("windows-1251")))

        val res = CsvTableDriver.read(csv)
        assertEquals(listOf("FileName", "Species", "Diam_cm", "Comment", "PlotId"), res.columns)
        assertEquals(2, res.rows.size)
        assertEquals("Берёза; повислая", res.rows[0]["Species"])
        assertEquals("Сухобочина\nна юг", res.rows[0]["Comment"])
        assertEquals("101", res.rows[0]["PlotId"])
        assertEquals("Сосна \"обыкновенная\"", res.rows[1]["Species"])
        assertEquals("", res.rows[1]["Comment"])
    }

    @Test
    fun writesUtf8BomAndRoundTripsWithoutLosingExtraColumns() {
        val out = File(tempFolder.root, "out_Tree_WGS.csv")
        val cols = ProjectTableSchema.DEFAULT_COLUMNS + listOf("PlotId", "TreeId")
        val rows = listOf(
            ProjectObjectRow(
                rowId = 1L,
                values = mapOf(
                    "FileName" to "t_0001.las",
                    "LifeForm" to "Дерево",
                    "Species" to "Липа мелколистная",
                    "Diam_cm" to "28.5",
                    "Height_m" to "14.2",
                    "Status" to "Хорошее",
                    "Comment" to "Кома, \"кавычки\"",
                    "PlotId" to "7",
                    "TreeId" to "42",
                ),
            ),
        )

        CsvTableDriver.write(out, cols, rows)
        val rawBytes = out.readBytes()
        assertTrue(
            rawBytes.size >= 3 &&
                rawBytes[0] == 0xEF.toByte() &&
                rawBytes[1] == 0xBB.toByte() &&
                rawBytes[2] == 0xBF.toByte()
        )

        val readBack = CsvTableDriver.read(out)
        assertEquals(cols, readBack.columns)
        assertEquals(1, readBack.rows.size)
        assertEquals("Липа мелколистная", readBack.rows[0]["Species"])
        assertEquals("Кома, \"кавычки\"", readBack.rows[0]["Comment"])
        assertEquals("42", readBack.rows[0]["TreeId"])
    }
}
