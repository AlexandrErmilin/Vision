package com.vision.field.data.xlsx

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.model.RawTableResult
import com.vision.field.core.util.RussianTextUtils
import org.xml.sax.Attributes
import org.xml.sax.helpers.DefaultHandler
import java.io.BufferedOutputStream
import java.io.BufferedWriter
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.io.OutputStreamWriter
import java.util.TreeMap
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream
import javax.xml.parsers.SAXParserFactory

/**
 * Легковесный потоковый драйвер Excel (.xlsx) на базе ZipFile + SAXParser + BufferedWriter.
 * Работает на Android 7.0+ (API 24) и JVM без Apache POI, потребляя менее 5 МБ ОЗУ даже на 5000+ строках.
 */
object XlsxTableDriver {

    fun read(file: File): RawTableResult {
        if (!file.exists() || !file.isFile || file.length() == 0L) {
            return RawTableResult(emptyList(), emptyList())
        }

        ZipFile(file).use { zip ->
            val sharedStrings = readSharedStrings(zip)
            val sheetEntryPath = resolveFirstSheetPath(zip)
            val sheetEntry = zip.getEntry(sheetEntryPath) ?: return RawTableResult(emptyList(), emptyList())

            val parsedRows = zip.getInputStream(sheetEntry).use { stream ->
                parseSheetXml(stream, sharedStrings)
            }

            if (parsedRows.isEmpty()) {
                return RawTableResult(emptyList(), emptyList())
            }

            val headerMap = parsedRows.first()
            val maxColIndex = maxOf(
                headerMap.keys.maxOrNull() ?: 0,
                parsedRows.maxOfOrNull { it.keys.maxOrNull() ?: 0 } ?: 0,
            )

            // Определяем реальное число колонок по заголовку (отбрасывая пустые хвостовые)
            var headerCount = 0
            for (c in 0..maxColIndex) {
                if (!headerMap[c].isNullOrBlank()) {
                    headerCount = c + 1
                }
            }
            if (headerCount == 0) {
                return RawTableResult(emptyList(), emptyList())
            }

            val columns = (0 until headerCount).map { idx ->
                val h = headerMap[idx]?.trim().orEmpty()
                h.ifEmpty { "Column_${idx + 1}" }
            }

            val dataRows = ArrayList<Map<String, String>>(maxOf(0, parsedRows.size - 1))
            for (r in 1 until parsedRows.size) {
                val cellMap = parsedRows[r]
                if (cellMap.isEmpty() || cellMap.values.all { it.isBlank() }) continue
                val rowMap = LinkedHashMap<String, String>(columns.size)
                for (c in columns.indices) {
                    val rawVal = cellMap[c].orEmpty()
                    rowMap[columns[c]] = RussianTextUtils.cleanCellText(rawVal)
                }
                dataRows.add(rowMap)
            }

            return RawTableResult(columns = columns, rows = dataRows)
        }
    }

    fun write(file: File, columns: List<String>, rows: List<ProjectObjectRow>) {
        val exportCols = columns.filterNot { it == "geometry" }
        file.parentFile?.let { if (!it.exists()) it.mkdirs() }

        ZipOutputStream(BufferedOutputStream(FileOutputStream(file), 32 * 1024)).use { zos ->
            writeZipTextEntry(zos, "[Content_Types].xml", CONTENT_TYPES_XML)
            writeZipTextEntry(zos, "_rels/.rels", ROOT_RELS_XML)
            writeZipTextEntry(zos, "xl/workbook.xml", WORKBOOK_XML)
            writeZipTextEntry(zos, "xl/_rels/workbook.xml.rels", WORKBOOK_RELS_XML)
            writeZipTextEntry(zos, "xl/styles.xml", STYLES_XML)

            zos.putNextEntry(ZipEntry("xl/worksheets/sheet1.xml"))
            val writer = BufferedWriter(OutputStreamWriter(zos, Charsets.UTF_8), 32 * 1024)
            writer.write("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n")
            writer.write("<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">")
            writer.write("<sheetData>")

            // Заголовок (строка 1)
            writeXmlRow(
                writer = writer,
                rowNumber1Based = 1,
                columns = exportCols,
                values = exportCols,
                forceText = true,
            )

            // Данные (строки 2..N+1)
            for (i in rows.indices) {
                val rowObj = rows[i]
                val rowVals = exportCols.map { col -> rowObj.getField(col) }
                writeXmlRow(
                    writer = writer,
                    rowNumber1Based = i + 2,
                    columns = exportCols,
                    values = rowVals,
                    forceText = false,
                )
            }

            writer.write("</sheetData></worksheet>")
            writer.flush()
            zos.closeEntry()
        }
    }

    private fun readSharedStrings(zip: ZipFile): List<String> {
        val entry = zip.getEntry("xl/sharedStrings.xml") ?: return emptyList()
        val result = ArrayList<String>(128)
        val factory = SAXParserFactory.newInstance()
        val parser = factory.newSAXParser()
        val handler = object : DefaultHandler() {
            private var inSi = false
            private var inT = false
            private val current = StringBuilder()

            override fun startElement(uri: String?, localName: String?, qName: String?, attributes: Attributes?) {
                when (qName ?: localName) {
                    "si" -> {
                        inSi = true
                        current.setLength(0)
                    }
                    "t" -> if (inSi) inT = true
                }
            }

            override fun characters(ch: CharArray, start: Int, length: Int) {
                if (inSi && inT) {
                    current.append(ch, start, length)
                }
            }

            override fun endElement(uri: String?, localName: String?, qName: String?) {
                when (qName ?: localName) {
                    "t" -> inT = false
                    "si" -> {
                        result.add(current.toString())
                        inSi = false
                    }
                }
            }
        }
        zip.getInputStream(entry).use { parser.parse(it, handler) }
        return result
    }

    private fun resolveFirstSheetPath(zip: ZipFile): String {
        var firstRelId: String? = null
        val wbEntry = zip.getEntry("xl/workbook.xml")
        if (wbEntry != null) {
            val factory = SAXParserFactory.newInstance()
            val parser = factory.newSAXParser()
            parser.parse(
                zip.getInputStream(wbEntry),
                object : DefaultHandler() {
                    override fun startElement(uri: String?, localName: String?, qName: String?, attributes: Attributes?) {
                        val name = qName ?: localName
                        if (name == "sheet" && firstRelId == null && attributes != null) {
                            firstRelId = attributes.getValue("r:id") ?: attributes.getValue("id")
                        }
                    }
                },
            )
        }

        val relsEntry = zip.getEntry("xl/_rels/workbook.xml.rels")
        if (relsEntry != null && firstRelId != null) {
            var targetPath: String? = null
            val factory = SAXParserFactory.newInstance()
            val parser = factory.newSAXParser()
            parser.parse(
                zip.getInputStream(relsEntry),
                object : DefaultHandler() {
                    override fun startElement(uri: String?, localName: String?, qName: String?, attributes: Attributes?) {
                        val name = qName ?: localName
                        if (name == "Relationship" && attributes != null) {
                            val id = attributes.getValue("Id")
                            if (id == firstRelId) {
                                targetPath = attributes.getValue("Target")
                            }
                        }
                    }
                },
            )
            if (!targetPath.isNullOrBlank()) {
                val cleaned = targetPath!!.trimStart('/')
                return if (cleaned.startsWith("xl/")) cleaned else "xl/$cleaned"
            }
        }
        return "xl/worksheets/sheet1.xml"
    }

    private fun parseSheetXml(
        stream: InputStream,
        sharedStrings: List<String>,
    ): List<Map<Int, String>> {
        val rows = ArrayList<Map<Int, String>>()
        val factory = SAXParserFactory.newInstance()
        val parser = factory.newSAXParser()
        val handler = object : DefaultHandler() {
            private var inRow = false
            private var currentRowMap = TreeMap<Int, String>()
            private var fallbackColIdx = 0

            private var inCell = false
            private var currentColIdx = 0
            private var currentType: String? = null

            private var inValue = false
            private var inInlineT = false
            private val textBuf = StringBuilder()

            override fun startElement(uri: String?, localName: String?, qName: String?, attributes: Attributes?) {
                when (qName ?: localName) {
                    "row" -> {
                        inRow = true
                        currentRowMap = TreeMap()
                        fallbackColIdx = 0
                    }
                    "c" -> if (inRow) {
                        inCell = true
                        val cellRef = attributes?.getValue("r")
                        currentColIdx = if (!cellRef.isNullOrBlank()) {
                            columnIndexFromCellRef(cellRef)
                        } else {
                            fallbackColIdx
                        }
                        fallbackColIdx = currentColIdx + 1
                        currentType = attributes?.getValue("t")
                        textBuf.setLength(0)
                    }
                    "v" -> if (inCell) {
                        inValue = true
                        textBuf.setLength(0)
                    }
                    "t" -> if (inCell && currentType == "inlineStr") {
                        inInlineT = true
                    }
                }
            }

            override fun characters(ch: CharArray, start: Int, length: Int) {
                if (inValue || inInlineT) {
                    textBuf.append(ch, start, length)
                }
            }

            override fun endElement(uri: String?, localName: String?, qName: String?) {
                when (qName ?: localName) {
                    "v" -> inValue = false
                    "t" -> inInlineT = false
                    "c" -> if (inCell) {
                        val raw = textBuf.toString()
                        val resolved = when (currentType) {
                            "s" -> {
                                val ssIdx = raw.trim().toIntOrNull()
                                if (ssIdx != null && ssIdx in sharedStrings.indices) sharedStrings[ssIdx] else ""
                            }
                            "b" -> if (raw == "1") "true" else "false"
                            else -> raw
                        }
                        currentRowMap[currentColIdx] = resolved
                        inCell = false
                    }
                    "row" -> if (inRow) {
                        rows.add(currentRowMap)
                        inRow = false
                    }
                }
            }
        }
        parser.parse(stream, handler)
        return rows
    }

    internal fun columnIndexFromCellRef(cellRef: String): Int {
        var col = 0
        for (ch in cellRef) {
            if (ch in 'A'..'Z') {
                col = col * 26 + (ch - 'A' + 1)
            } else if (ch in 'a'..'z') {
                col = col * 26 + (ch - 'a' + 1)
            } else {
                break
            }
        }
        return (col - 1).coerceAtLeast(0)
    }

    internal fun cellRef(row1Based: Int, col0Based: Int): String {
        val letters = StringBuilder()
        var n = col0Based + 1
        while (n > 0) {
            val rem = (n - 1) % 26
            letters.insert(0, ('A'.code + rem).toChar())
            n = (n - 1) / 26
        }
        letters.append(row1Based)
        return letters.toString()
    }

    private fun writeXmlRow(
        writer: BufferedWriter,
        rowNumber1Based: Int,
        columns: List<String>,
        values: List<String>,
        forceText: Boolean,
    ) {
        writer.write("<row r=\"")
        writer.write(rowNumber1Based.toString())
        writer.write("\">")
        for (c in columns.indices) {
            val colName = columns[c]
            val rawVal = if (c < values.size) values[c] else ""
            if (!forceText && rawVal.isEmpty()) {
                continue
            }
            val ref = cellRef(rowNumber1Based, c)

            val numVal: Double? = if (!forceText) {
                when {
                    colName in ProjectTableSchema.NUMERIC_STANDARD_COLUMNS ->
                        RussianTextUtils.parseFiniteDoubleOrNull(rawVal)
                    colName !in ProjectTableSchema.DEFAULT_COLUMNS && RussianTextUtils.looksLikePureDecimal(rawVal) ->
                        rawVal.trim().toDoubleOrNull()?.takeIf { it.isFinite() }
                    else -> null
                }
            } else {
                null
            }

            if (numVal != null) {
                writer.write("<c r=\"")
                writer.write(ref)
                writer.write("\"><v>")
                writer.write(RussianTextUtils.formatCanonicalDouble(numVal))
                writer.write("</v></c>")
            } else {
                writer.write("<c r=\"")
                writer.write(ref)
                writer.write("\" t=\"inlineStr\"><is><t xml:space=\"preserve\">")
                writeEscapedXmlText(writer, rawVal)
                writer.write("</t></is></c>")
            }
        }
        writer.write("</row>\n")
    }

    private fun writeEscapedXmlText(writer: BufferedWriter, text: String) {
        for (ch in text) {
            when (ch) {
                '&' -> writer.write("&amp;")
                '<' -> writer.write("&lt;")
                '>' -> writer.write("&gt;")
                '"' -> writer.write("&quot;")
                '\'' -> writer.write("&apos;")
                '\t', '\n', '\r' -> writer.write(ch.code)
                else -> {
                    val code = ch.code
                    if (code >= 0x20 && code != 0xFFFE && code != 0xFFFF) {
                        writer.write(code)
                    }
                }
            }
        }
    }

    private fun writeZipTextEntry(zos: ZipOutputStream, entryName: String, content: String) {
        zos.putNextEntry(ZipEntry(entryName))
        zos.write(content.toByteArray(Charsets.UTF_8))
        zos.closeEntry()
    }

    private const val CONTENT_TYPES_XML =
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>"""

    private const val ROOT_RELS_XML =
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

    private const val WORKBOOK_XML =
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Tree" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>"""

    private const val WORKBOOK_RELS_XML =
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

    private const val STYLES_XML =
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
  <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>
</styleSheet>"""
}
