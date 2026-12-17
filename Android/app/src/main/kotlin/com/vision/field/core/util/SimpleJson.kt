package com.vision.field.core.util

import java.util.Locale

sealed class JsonValue {
    data class JsonObject(val entries: Map<String, JsonValue>) : JsonValue()
    data class JsonArray(val items: List<JsonValue>) : JsonValue()
    data class JsonString(val value: String) : JsonValue()
    data class JsonNumber(val value: Double, val raw: String? = null) : JsonValue() {
        override fun asLongOrNull(): Long? {
            if (raw != null && !raw.contains('.') && !raw.contains('e', true)) {
                raw.toLongOrNull()?.let { return it }
            }
            val longVal = value.toLong()
            return if (value == longVal.toDouble()) longVal else null
        }
    }
    data class JsonBool(val value: Boolean) : JsonValue()
    data object JsonNull : JsonValue()

    fun asObjectOrNull(): Map<String, JsonValue>? = (this as? JsonObject)?.entries
    fun asArrayOrNull(): List<JsonValue>? = (this as? JsonArray)?.items
    fun asStringOrNull(): String? = (this as? JsonString)?.value
    open fun asLongOrNull(): Long? = (this as? JsonNumber)?.asLongOrNull()
    fun asIntOrNull(): Int? = asLongOrNull()?.toInt()
    fun asDoubleOrNull(): Double? = (this as? JsonNumber)?.value
    fun asBoolOrNull(): Boolean? = (this as? JsonBool)?.value
}

/**
 * Компактный чистый Kotlin парсер и сериализатор RFC-8259 JSON.
 * Не зависит от org.json (корректно работает и на Android API 24+, и в модульных тестах JVM).
 */
object SimpleJson {

    fun parse(text: String): JsonValue {
        val cleaned = if (text.isNotEmpty() && text[0] == '\uFEFF') text.substring(1) else text
        val parser = Parser(cleaned)
        val result = parser.parseValue()
        parser.skipWhitespace()
        if (!parser.isAtEnd()) {
            throw IllegalArgumentException("Лишние символы после окончания JSON на позиции ${parser.pos}")
        }
        return result
    }

    fun stringify(value: JsonValue, indent: Int = 2): String {
        val sb = StringBuilder()
        writeValue(sb, value, indent, depth = 0)
        return sb.toString()
    }

    private fun writeValue(sb: StringBuilder, value: JsonValue, indent: Int, depth: Int) {
        when (value) {
            is JsonValue.JsonNull -> sb.append("null")
            is JsonValue.JsonBool -> sb.append(if (value.value) "true" else "false")
            is JsonValue.JsonString -> appendEscapedString(sb, value.value)
            is JsonValue.JsonNumber -> {
                val raw = value.raw
                if (raw != null) {
                    sb.append(raw)
                } else if (!value.value.isFinite()) {
                    sb.append("null")
                } else {
                    val asLong = value.asLongOrNull()
                    if (asLong != null) sb.append(asLong) else sb.append(value.value)
                }
            }
            is JsonValue.JsonArray -> {
                if (value.items.isEmpty()) {
                    sb.append("[]")
                    return
                }
                sb.append('[')
                value.items.forEachIndexed { i, item ->
                    if (i > 0) sb.append(',')
                    if (indent > 0) {
                        sb.append('\n')
                        appendSpaces(sb, (depth + 1) * indent)
                    } else if (i > 0) {
                        sb.append(' ')
                    }
                    writeValue(sb, item, indent, depth + 1)
                }
                if (indent > 0) {
                    sb.append('\n')
                    appendSpaces(sb, depth * indent)
                }
                sb.append(']')
            }
            is JsonValue.JsonObject -> {
                if (value.entries.isEmpty()) {
                    sb.append("{}")
                    return
                }
                sb.append('{')
                var first = true
                for ((k, v) in value.entries) {
                    if (!first) sb.append(',')
                    if (indent > 0) {
                        sb.append('\n')
                        appendSpaces(sb, (depth + 1) * indent)
                    } else if (!first) {
                        sb.append(' ')
                    }
                    first = false
                    appendEscapedString(sb, k)
                    sb.append(if (indent > 0) ": " else ":")
                    writeValue(sb, v, indent, depth + 1)
                }
                if (indent > 0) {
                    sb.append('\n')
                    appendSpaces(sb, depth * indent)
                }
                sb.append('}')
            }
        }
    }

    private fun appendSpaces(sb: StringBuilder, count: Int) {
        repeat(count) { sb.append(' ') }
    }

    private fun appendEscapedString(sb: StringBuilder, s: String) {
        sb.append('"')
        for (ch in s) {
            when (ch) {
                '"' -> sb.append("\\\"")
                '\\' -> sb.append("\\\\")
                '\b' -> sb.append("\\b")
                '\u000C' -> sb.append("\\f")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> {
                    if (ch.code < 0x20) {
                        sb.append(String.format(Locale.US, "\\u%04x", ch.code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
        }
        sb.append('"')
    }

    private class Parser(private val src: String) {
        var pos: Int = 0

        fun isAtEnd(): Boolean = pos >= src.length

        fun skipWhitespace() {
            while (pos < src.length) {
                when (src[pos]) {
                    ' ', '\t', '\r', '\n' -> pos++
                    else -> return
                }
            }
        }

        fun parseValue(): JsonValue {
            skipWhitespace()
            if (isAtEnd()) throw IllegalArgumentException("Неожиданный конец JSON")
            return when (val ch = src[pos]) {
                '{' -> parseObject()
                '[' -> parseArray()
                '"' -> JsonValue.JsonString(parseString())
                't' -> {
                    expectLiteral("true")
                    JsonValue.JsonBool(true)
                }
                'f' -> {
                    expectLiteral("false")
                    JsonValue.JsonBool(false)
                }
                'n' -> {
                    expectLiteral("null")
                    JsonValue.JsonNull
                }
                '-', in '0'..'9' -> parseNumber()
                else -> throw IllegalArgumentException("Неожиданный символ '$ch' на позиции $pos")
            }
        }

        private fun parseObject(): JsonValue.JsonObject {
            pos++ // '{'
            val map = LinkedHashMap<String, JsonValue>()
            skipWhitespace()
            if (!isAtEnd() && src[pos] == '}') {
                pos++
                return JsonValue.JsonObject(map)
            }
            while (true) {
                skipWhitespace()
                if (isAtEnd() || src[pos] != '"') {
                    throw IllegalArgumentException("Ожидался строковый ключ объекта на позиции $pos")
                }
                val key = parseString()
                skipWhitespace()
                if (isAtEnd() || src[pos] != ':') {
                    throw IllegalArgumentException("Ожидалось ':' после ключа '$key' на позиции $pos")
                }
                pos++
                val value = parseValue()
                map[key] = value
                skipWhitespace()
                if (isAtEnd()) throw IllegalArgumentException("Незакрытый объект JSON")
                when (src[pos]) {
                    ',' -> pos++
                    '}' -> {
                        pos++
                        return JsonValue.JsonObject(map)
                    }
                    else -> throw IllegalArgumentException("Ожидалась ',' или '}' на позиции $pos")
                }
            }
        }

        private fun parseArray(): JsonValue.JsonArray {
            pos++ // '['
            val list = ArrayList<JsonValue>()
            skipWhitespace()
            if (!isAtEnd() && src[pos] == ']') {
                pos++
                return JsonValue.JsonArray(list)
            }
            while (true) {
                list.add(parseValue())
                skipWhitespace()
                if (isAtEnd()) throw IllegalArgumentException("Незакрытый массив JSON")
                when (src[pos]) {
                    ',' -> pos++
                    ']' -> {
                        pos++
                        return JsonValue.JsonArray(list)
                    }
                    else -> throw IllegalArgumentException("Ожидалась ',' или ']' на позиции $pos")
                }
            }
        }

        private fun parseString(): String {
            pos++ // opening '"'
            val sb = StringBuilder()
            while (pos < src.length) {
                val ch = src[pos++]
                when (ch) {
                    '"' -> return sb.toString()
                    '\\' -> {
                        if (pos >= src.length) throw IllegalArgumentException("Незавершённый escape в строке")
                        when (val esc = src[pos++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (pos + 4 > src.length) {
                                    throw IllegalArgumentException("Неверный \\uXXXX на позиции $pos")
                                }
                                val code = src.substring(pos, pos + 4).toInt(16)
                                sb.append(code.toChar())
                                pos += 4
                            }
                            else -> throw IllegalArgumentException("Неизвестный escape '\\$esc'")
                        }
                    }
                    else -> sb.append(ch)
                }
            }
            throw IllegalArgumentException("Незакрытая строка JSON")
        }

        private fun parseNumber(): JsonValue.JsonNumber {
            val start = pos
            if (src[pos] == '-') pos++
            while (pos < src.length && src[pos] in '0'..'9') pos++
            if (pos < src.length && src[pos] == '.') {
                pos++
                while (pos < src.length && src[pos] in '0'..'9') pos++
            }
            if (pos < src.length && (src[pos] == 'e' || src[pos] == 'E')) {
                pos++
                if (pos < src.length && (src[pos] == '+' || src[pos] == '-')) pos++
                while (pos < src.length && src[pos] in '0'..'9') pos++
            }
            val raw = src.substring(start, pos)
            val d = raw.toDoubleOrNull()
                ?: throw IllegalArgumentException("Некорректное число '$raw' на позиции $start")
            return JsonValue.JsonNumber(value = d, raw = raw)
        }

        private fun expectLiteral(lit: String) {
            if (!src.startsWith(lit, pos)) {
                throw IllegalArgumentException("Ожидалось '$lit' на позиции $pos")
            }
            pos += lit.length
        }
    }
}
