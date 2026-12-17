package com.vision.field.data.crs

import java.util.Locale

/**
 * Узел разобранного дерева OGC WKT1 (PROJCS[...] / GEOGCS[...]).
 */
internal data class WktNode(
    val keyword: String,
    val args: List<String>,
    val children: List<WktNode>,
)

/**
 * Конвертер описаний систем координат OGC WKT1 (из gpkg_spatial_ref_sys) в строку параметров PROJ.4,
 * пригодную для org.locationtech.proj4j.CRSFactory.createFromParameters.
 */
object WktToProj4Converter {

    /**
     * Извлекает числовой код EPSG из корневого узла WKT или из строки AUTHORITY["EPSG","..."].
     */
    fun extractEpsgCode(wktOrProj: String?): Int? {
        val raw = wktOrProj?.trim().orEmpty()
        if (raw.isEmpty() || raw.startsWith("+")) return null
        val root = parseWkt(raw) ?: return null
        val auth = root.children.lastOrNull { it.keyword.equals("AUTHORITY", ignoreCase = true) }
        if (auth != null && auth.args.size >= 2 && auth.args[0].equals("EPSG", ignoreCase = true)) {
            return auth.args[1].trim().toIntOrNull()
        }
        return null
    }

    /**
     * Преобразует строку WKT1 (или готовую строку +proj=...) в нормализованную строку PROJ.4.
     * Возвращает null, если описание пустое, служебное ("undefined") или не распознаётся.
     */
    fun convert(definition: String?): String? {
        val raw = definition?.trim().orEmpty()
        if (raw.isEmpty() || raw.equals("undefined", ignoreCase = true)) return null
        if (raw.startsWith("+")) {
            return raw.replace(Regex("\\s+"), " ").trim()
        }

        val root = parseWkt(raw) ?: return null
        return when (root.keyword.uppercase(Locale.ROOT)) {
            "PROJCS" -> convertProjCs(root)
            "GEOGCS" -> convertGeogCs(root)
            else -> null
        }
    }

    private fun convertProjCs(node: WktNode): String? {
        val projNode = node.children.firstOrNull { it.keyword.equals("PROJECTION", ignoreCase = true) }
        val projName = projNode?.args?.firstOrNull()?.trim()?.lowercase(Locale.ROOT).orEmpty()

        val proj4Method = when {
            "transverse_mercator" in projName || projName == "tmerc" -> "tmerc"
            "mercator_1sp" in projName || "pseudo_mercator" in projName || "web_mercator" in projName || projName == "merc" -> "merc"
            "lambert_conformal_conic" in projName -> "lcc"
            "albers" in projName -> "aea"
            else -> return null
        }

        val geogcs = node.children.firstOrNull { it.keyword.equals("GEOGCS", ignoreCase = true) }
        val datumParams = extractDatumParams(geogcs)

        val params = LinkedHashMap<String, String>()
        for (child in node.children) {
            if (!child.keyword.equals("PARAMETER", ignoreCase = true) || child.args.size < 2) continue
            val pName = child.args[0].trim().lowercase(Locale.ROOT)
            val pVal = child.args[1].trim()
            when (pName) {
                "latitude_of_origin" -> params["lat_0"] = pVal
                "central_meridian" -> params["lon_0"] = pVal
                "scale_factor" -> params["k"] = pVal
                "false_easting" -> params["x_0"] = pVal
                "false_northing" -> params["y_0"] = pVal
                "standard_parallel_1" -> params["lat_1"] = pVal
                "standard_parallel_2" -> params["lat_2"] = pVal
            }
        }

        val parts = ArrayList<String>()
        parts += "+proj=$proj4Method"
        params["lat_0"]?.let { parts += "+lat_0=$it" }
        params["lon_0"]?.let { parts += "+lon_0=$it" }
        if (proj4Method == "tmerc") {
            parts += "+k=${params["k"] ?: "1"}"
        } else {
            params["k"]?.let { parts += "+k=$it" }
        }
        params["lat_1"]?.let { parts += "+lat_1=$it" }
        params["lat_2"]?.let { parts += "+lat_2=$it" }
        params["x_0"]?.let { parts += "+x_0=$it" }
        params["y_0"]?.let { parts += "+y_0=$it" }

        parts.addAll(datumParams)
        parts.add(extractUnitToken(node))
        parts += "+no_defs"
        return parts.joinToString(" ")
    }

    private fun convertGeogCs(node: WktNode): String {
        val parts = ArrayList<String>()
        parts += "+proj=longlat"
        parts.addAll(extractDatumParams(node))
        parts += "+no_defs"
        return parts.joinToString(" ")
    }

    private fun extractDatumParams(geogcs: WktNode?): List<String> {
        if (geogcs == null) return listOf("+datum=WGS84")
        val datum = geogcs.children.firstOrNull { it.keyword.equals("DATUM", ignoreCase = true) }
            ?: return listOf("+datum=WGS84")

        val datumName = datum.args.firstOrNull()?.lowercase(Locale.ROOT).orEmpty()
        val spheroid = datum.children.firstOrNull { it.keyword.equals("SPHEROID", ignoreCase = true) }
        val toWgsNode = datum.children.firstOrNull { it.keyword.equals("TOWGS84", ignoreCase = true) }

        val out = ArrayList<String>()
        if (toWgsNode != null && toWgsNode.args.size >= 7) {
            if (spheroid != null && spheroid.args.size >= 3) {
                val aVal = spheroid.args[1].trim().toDoubleOrNull()
                val rfVal = spheroid.args[2].trim().toDoubleOrNull()
                val aStr = spheroid.args[1].trim()
                out += "+a=$aStr"
                if (rfVal == 0.0) {
                    out += "+b=$aStr"
                } else if (aVal != null && rfVal != null && rfVal > 0.0) {
                    val bVal = aVal * (1.0 - 1.0 / rfVal)
                    out += "+b=${java.math.BigDecimal.valueOf(bVal).toPlainString()}"
                } else {
                    out += "+rf=${spheroid.args[2].trim()}"
                }
            } else {
                out += "+ellps=WGS84"
            }
            val vals = toWgsNode.args.take(7).joinToString(",") { it.trim() }
            out += "+towgs84=$vals"
            return out
        }

        if ("wgs_1984" in datumName || "wgs 84" in datumName || "wgs84" in datumName) {
            return listOf("+datum=WGS84")
        }

        if ("pulkovo" in datumName && "1942" in datumName) {
            // При отсутствии явного TOWGS84 в WKT используем ГОСТ 32453-2017 для Пулково-1942
            return listOf(
                "+ellps=krass",
                "+towgs84=23.57,-140.95,-79.8,0,0.35,0.79,-0.22",
            )
        }

        if (spheroid != null && spheroid.args.size >= 3) {
            val aVal = spheroid.args[1].trim().toDoubleOrNull()
            val rfVal = spheroid.args[2].trim().toDoubleOrNull()
            val aStr = spheroid.args[1].trim()
            out += "+a=$aStr"
            if (rfVal == 0.0) {
                out += "+b=$aStr"
            } else if (aVal != null && rfVal != null && rfVal > 0.0) {
                val bVal = aVal * (1.0 - 1.0 / rfVal)
                out += "+b=${java.math.BigDecimal.valueOf(bVal).toPlainString()}"
            } else {
                out += "+rf=${spheroid.args[2].trim()}"
            }
            // Если ГСК-2011 / ПЗ-90 с разностью ~0 м относительно ITRF/WGS84 без TOWGS84
            out += "+towgs84=0,0,0,0,0,0,0"
            return out
        }

        return listOf("+datum=WGS84")
    }

    private fun extractUnitToken(projCs: WktNode): String {
        val unitNode = projCs.children.lastOrNull { it.keyword.equals("UNIT", ignoreCase = true) }
            ?: return "+units=m"
        val unitName = unitNode.args.firstOrNull()?.lowercase(Locale.ROOT).orEmpty()
        val factor = unitNode.args.getOrNull(1)?.trim()?.toDoubleOrNull()
        return when {
            factor == null || kotlin.math.abs(factor - 1.0) < 1e-9 || "metre" in unitName || "meter" in unitName -> "+units=m"
            else -> "+to_meter=$factor"
        }
    }

    internal fun parseWkt(wkt: String): WktNode? {
        val openIdx = wkt.indexOf('[')
        if (openIdx <= 0) return null
        val closeIdx = findMatchingBracket(wkt, openIdx)
        if (closeIdx <= openIdx) return null
        val keyword = wkt.substring(0, openIdx).trim()
        val body = wkt.substring(openIdx + 1, closeIdx)
        return parseNodeBody(keyword, body)
    }

    private fun parseNodeBody(keyword: String, body: String): WktNode {
        val args = ArrayList<String>()
        val children = ArrayList<WktNode>()
        var i = 0
        val token = StringBuilder()
        var inQuotes = false
        var depth = 0

        fun flushToken() {
            val s = token.toString().trim()
            token.setLength(0)
            if (s.isNotEmpty()) {
                val child = if ('[' in s) parseWkt(s) else null
                if (child != null) {
                    children += child
                } else {
                    args += s.removeSurrounding("\"")
                }
            }
        }

        while (i < body.length) {
            val ch = body[i]
            when {
                ch == '"' -> {
                    inQuotes = !inQuotes
                    token.append(ch)
                }
                !inQuotes && ch == '[' -> {
                    depth++
                    token.append(ch)
                }
                !inQuotes && ch == ']' -> {
                    depth = (depth - 1).coerceAtLeast(0)
                    token.append(ch)
                }
                !inQuotes && depth == 0 && ch == ',' -> flushToken()
                else -> token.append(ch)
            }
            i++
        }
        flushToken()
        return WktNode(keyword = keyword, args = args, children = children)
    }

    private fun findMatchingBracket(text: String, openIdx: Int): Int {
        var depth = 0
        var inQuotes = false
        for (i in openIdx until text.length) {
            val ch = text[i]
            when {
                ch == '"' -> inQuotes = !inQuotes
                !inQuotes && ch == '[' -> depth++
                !inQuotes && ch == ']' -> {
                    depth--
                    if (depth == 0) return i
                }
            }
        }
        return -1
    }
}
