package com.vision.field.data.csv

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.RawTableResult
import com.vision.field.core.util.RussianTextUtils
import java.io.BufferedInputStream
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.io.Reader
import java.nio.ByteBuffer
import java.nio.charset.Charset
import java.nio.charset.CodingErrorAction

/**
 * Потоковый драйвер чтения и записи CSV (совместим с UTF-8-SIG, UTF-8 и Windows-1251,
 * поддерживает запятую, точку с запятой, табуляцию, кавычки и многострочные ячейки RFC-4180).
 */
object CsvTableDriver {

    fun read(file: File): RawTableResult {
        if (!file.exists() || !file.isFile || file.length() == 0L) {
            return RawTableResult(emptyList(), emptyList())
        }

        val (charset, skipBomBytes) = detectCharsetAndBom(file)
        val firstLine = readFirstLogicalLine(file, charset, skipBomBytes)
        val sep = detectSeparator(firstLine)

        val parsedRows = FileInputStream(file).use { rawFis ->
            if (skipBomBytes > 0) {
                rawFis.skip(skipBomBytes.toLong())
            }
            BufferedReader(InputStreamReader(BufferedInputStream(rawFis, 32 * 1024), charset), 32 * 1024).use { reader ->
                parseAllRows(reader, sep)
            }
        }

        if (parsedRows.isEmpty()) {
            return RawTableResult(emptyList(), emptyList())
        }

        val rawHeaders = parsedRows.first()
        val columns = rawHeaders.mapIndexed { idx, col ->
            var cleaned = col.trim()
            if (idx == 0) {
                cleaned = cleaned.removePrefix("\uFEFF")
            }
            cleaned.ifEmpty { "Column_${idx + 1}" }
        }

        val rows = ArrayList<Map<String, String>>(maxOf(0, parsedRows.size - 1))
        for (i in 1 until parsedRows.size) {
            val cells = parsedRows[i]
            if (cells.size == 1 && cells[0].isBlank()) continue
            val map = LinkedHashMap<String, String>(columns.size)
            for (c in columns.indices) {
                val rawVal = if (c < cells.size) cells[c] else ""
                map[columns[c]] = RussianTextUtils.cleanCellText(rawVal)
            }
            rows.add(map)
        }

        return RawTableResult(columns = columns, rows = rows)
    }

    fun write(file: File, columns: List<String>, rows: List<ProjectObjectRow>) {
        val exportCols = columns.filterNot { it == "geometry" }
        file.parentFile?.let { if (!it.exists()) it.mkdirs() }

        FileOutputStream(file).use { fos ->
            // UTF-8 BOM для совместимости с Excel на Windows
            fos.write(byteArrayOf(0xEF.toByte(), 0xBB.toByte(), 0xBF.toByte()))
            BufferedWriter(OutputStreamWriter(fos, Charsets.UTF_8), 32 * 1024).use { writer ->
                writeCsvRow(writer, exportCols)
                for (row in rows) {
                    val values = exportCols.map { col -> row.getField(col) }
                    writeCsvRow(writer, values)
                }
                writer.flush()
            }
        }
    }

    private fun detectCharsetAndBom(file: File): Pair<Charset, Int> {
        val head = ByteArray(minOf(64 * 1024L, file.length()).toInt())
        FileInputStream(file).use { fis ->
            var offset = 0
            while (offset < head.size) {
                val n = fis.read(head, offset, head.size - offset)
                if (n <= 0) break
                offset += n
            }
        }
        if (head.size >= 3 &&
            head[0] == 0xEF.toByte() &&
            head[1] == 0xBB.toByte() &&
            head[2] == 0xBF.toByte()
        ) {
            return Charsets.UTF_8 to 3
        }

        val strictUtf8 = Charsets.UTF_8.newDecoder()
            .onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT)
        return try {
            strictUtf8.decode(ByteBuffer.wrap(head))
            Charsets.UTF_8 to 0
        } catch (_: Exception) {
            Charset.forName("windows-1251") to 0
        }
    }

    private fun readFirstLogicalLine(file: File, charset: Charset, skipBytes: Int): String {
        FileInputStream(file).use { raw ->
            if (skipBytes > 0) raw.skip(skipBytes.toLong())
            InputStreamReader(BufferedInputStream(raw, 4096), charset).use { r ->
                val sb = StringBuilder()
                var inQuotes = false
                while (true) {
                    val ch = r.read()
                    if (ch == -1) break
                    val c = ch.toChar()
                    if (c == '"') inQuotes = !inQuotes
                    if ((c == '\n' || c == '\r') && !inQuotes && sb.isNotEmpty()) break
                    if (c != '\r') sb.append(c)
                    if (sb.length > 16384) break
                }
                return sb.toString()
            }
        }
    }

    internal fun detectSeparator(headerLine: String): Char {
        var commas = 0
        var semis = 0
        var tabs = 0
        var inQuotes = false
        var i = 0
        while (i < headerLine.length) {
            val c = headerLine[i]
            if (c == '"') {
                if (inQuotes && i + 1 < headerLine.length && headerLine[i + 1] == '"') {
                    i += 2
                    continue
                }
                inQuotes = !inQuotes
            } else if (!inQuotes) {
                when (c) {
                    ',' -> commas++
                    ';' -> semis++
                    '\t' -> tabs++
                }
            }
            i++
        }
        return when {
            semis > commas && semis >= tabs -> ';'
            tabs > commas && tabs > semis -> '\t'
            else -> ','
        }
    }

    private fun parseAllRows(reader: Reader, separator: Char): List<List<String>> {
        val result = ArrayList<List<String>>()
        var currentRow = ArrayList<String>()
        val field = StringBuilder()
        var inQuotes = false
        var fieldStarted = false

        var prevWasCr = false
        while (true) {
            val rawInt = reader.read()
            if (rawInt == -1) break
            val ch = rawInt.toChar()

            if (prevWasCr) {
                prevWasCr = false
                if (ch == '\n') continue
            }

            if (inQuotes) {
                if (ch == '"') {
                    reader.mark(1)
                    val nextInt = reader.read()
                    if (nextInt == '"'.code) {
                        field.append('"')
                    } else {
                        inQuotes = false
                        if (nextInt != -1) {
                            // Возврат невозможен без mark/reset -> используем mark(1) + reset()
                            reader.reset()
                        }
                    }
                } else if (ch == '\r') {
                    reader.mark(1)
                    val nextInt = reader.read()
                    if (nextInt != '\n'.code && nextInt != -1) {
                        reader.reset()
                    }
                    field.append('\n')
                } else {
                    field.append(ch)
                }
            } else {
                when (ch) {
                    '"' -> {
                        if (!fieldStarted || field.isEmpty()) {
                            inQuotes = true
                            fieldStarted = true
                        } else {
                            field.append(ch)
                        }
                    }
                    separator -> {
                        currentRow.add(field.toString())
                        field.setLength(0)
                        fieldStarted = false
                    }
                    '\r', '\n' -> {
                        if (ch == '\r') prevWasCr = true
                        currentRow.add(field.toString())
                        field.setLength(0)
                        fieldStarted = false
                        result.add(currentRow)
                        currentRow = ArrayList()
                    }
                    else -> {
                        field.append(ch)
                        fieldStarted = true
                    }
                }
            }
        }

        if (field.isNotEmpty() || currentRow.isNotEmpty() || fieldStarted) {
            currentRow.add(field.toString())
            result.add(currentRow)
        }
        return result
    }

    private fun writeCsvRow(writer: BufferedWriter, cells: List<String>) {
        for (i in cells.indices) {
            if (i > 0) writer.write(','.code)
            val cell = cells[i]
            val needsQuotes = cell.indexOf(',') >= 0 ||
                cell.indexOf('"') >= 0 ||
                cell.indexOf('\n') >= 0 ||
                cell.indexOf('\r') >= 0 ||
                cell.indexOf(';') >= 0
            if (needsQuotes) {
                writer.write('"'.code)
                for (ch in cell) {
                    if (ch == '"') {
                        writer.write("\"\"")
                    } else {
                        writer.write(ch.code)
                    }
                }
                writer.write('"'.code)
            } else {
                writer.write(cell)
            }
        }
        writer.write("\r\n")
    }
}
