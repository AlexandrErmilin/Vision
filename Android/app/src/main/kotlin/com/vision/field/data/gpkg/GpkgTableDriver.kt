package com.vision.field.data.gpkg

import com.vision.field.core.model.CrsInfo
import com.vision.field.core.model.GpkgGeometry
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.storage.AtomicFileWriter
import com.vision.field.core.util.RussianTextUtils
import java.io.File
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

data class GpkgFeatureRecord(
    val fid: Long,
    val values: Map<String, String>,
    val geometry: GpkgGeometry?,
)

data class GpkgReadResult(
    val tableName: String,
    val fidColumn: String,
    val geomColumn: String,
    val columns: List<String>,
    val records: List<GpkgFeatureRecord>,
    val crsInfo: CrsInfo?,
)

/**
 * Прямой SQLite-драйвер чтения и транзакционного обновления GeoPackage (.gpkg).
 * Не пересоздаёт файл с нуля: сохраняет бинарные поля geom, триггеры, R-Tree и CRS.
 */
object GpkgTableDriver {

    fun read(file: File, bridge: GpkgSqlBridge): GpkgReadResult {
        bridge.open(file, readOnly = true).use { db ->
            val contents = db.query(
                "SELECT table_name, srs_id FROM gpkg_contents WHERE lower(data_type) = 'features' LIMIT 1"
            )
            val tableName = contents.rows.firstOrNull()?.getOrNull(0)?.toString()
                ?: findFallbackFeatureTable(db)
                ?: throw IOException("В файле GeoPackage не найдено ни одной векторной таблицы: ${file.name}")

            val contentSrsId = (contents.rows.firstOrNull()?.getOrNull(1) as? Number)?.toInt()

            val geomRes = db.query(
                "SELECT column_name, srs_id FROM gpkg_geometry_columns WHERE table_name = ? LIMIT 1",
                listOf(tableName),
            )
            val geomColumn = geomRes.rows.firstOrNull()?.getOrNull(0)?.toString() ?: "geom"
            val srsId = (geomRes.rows.firstOrNull()?.getOrNull(1) as? Number)?.toInt() ?: contentSrsId ?: 4326

            val crsInfo = readCrsInfo(db, srsId)

            val tableInfo = db.query("PRAGMA table_info(${quoteIdent(tableName)})")
            var fidColumn = "fid"
            val attrColumns = ArrayList<String>()
            for (r in tableInfo.rows) {
                val colName = r.getOrNull(1)?.toString() ?: continue
                val pkFlag = (r.getOrNull(5) as? Number)?.toInt() ?: 0
                if (pkFlag > 0) {
                    fidColumn = colName
                } else if (!colName.equals(geomColumn, ignoreCase = true)) {
                    attrColumns.add(colName)
                }
            }

            val selectCols = buildList {
                add(quoteIdent(fidColumn))
                add(quoteIdent(geomColumn))
                attrColumns.forEach { add(quoteIdent(it)) }
            }.joinToString(", ")

            val dataRes = db.query("SELECT $selectCols FROM ${quoteIdent(tableName)} ORDER BY ${quoteIdent(fidColumn)} ASC")
            val records = ArrayList<GpkgFeatureRecord>(dataRes.rows.size)
            for (r in dataRes.rows) {
                val fid = (r.getOrNull(0) as? Number)?.toLong() ?: continue
                val blob = r.getOrNull(1) as? ByteArray
                val geometry = GpkgGeometryCodec.decode(blob)?.let { decoded ->
                    if (decoded.srsId == 0 && srsId != 0) decoded.copy(srsId = srsId) else decoded
                }

                val map = LinkedHashMap<String, String>(attrColumns.size)
                for (i in attrColumns.indices) {
                    val raw = r.getOrNull(2 + i)
                    val formatted = when (raw) {
                        null -> ""
                        is Double -> RussianTextUtils.formatCanonicalDouble(raw)
                        is Float -> RussianTextUtils.formatCanonicalDouble(raw.toDouble())
                        is ByteArray -> ""
                        else -> RussianTextUtils.cleanCellText(raw.toString())
                    }
                    map[attrColumns[i]] = formatted
                }
                records.add(GpkgFeatureRecord(fid = fid, values = map, geometry = geometry))
            }

            return GpkgReadResult(
                tableName = tableName,
                fidColumn = fidColumn,
                geomColumn = geomColumn,
                columns = attrColumns,
                records = records,
                crsInfo = crsInfo,
            )
        }
    }

    /**
     * Создаёт копию sourceGpkg во временном файле stagedTmpGpkg, в одной транзакции обновляет строки,
     * добавляет недостающие столбцы, удаляет помеченные объекты, проверяет PRAGMA integrity_check.
     */
    fun writeToStagedCopy(
        sourceGpkg: File,
        stagedTmpGpkg: File,
        data: ProjectTableData,
        bridge: GpkgSqlBridge,
    ) {
        AtomicFileWriter.copyFileExact(sourceGpkg, stagedTmpGpkg)
        deleteSqliteSidecars(stagedTmpGpkg)

        bridge.open(stagedTmpGpkg, readOnly = false).use { db ->
            val tableName = data.gpkgTableName.ifBlank { "Tree" }
            val fidCol = data.gpkgFidColumn.ifBlank { "fid" }
            val geomCol = data.gpkgGeomColumn.ifBlank { "geom" }

            // Узнаём существующие колонки и их типы в таблице GeoPackage
            val colTypes = LinkedHashMap<String, String>()
            val existingCols = ArrayList<String>()
            val pragmaRows = db.query("PRAGMA table_info(${quoteIdent(tableName)})").rows
            for (r in pragmaRows) {
                val cName = r.getOrNull(1)?.toString() ?: continue
                val cType = r.getOrNull(2)?.toString()?.uppercase(Locale.ROOT).orEmpty()
                existingCols.add(cName)
                colTypes[cName] = cType
            }

            val exportCols = data.columns.filter {
                it != "geometry" && !it.equals(fidCol, ignoreCase = true) && !it.equals(geomCol, ignoreCase = true)
            }

            db.beginTransaction()
            try {
                // 1. Добавляем новые столбцы, если появились после загрузки .gpkg
                for (col in exportCols) {
                    if (existingCols.none { it == col }) {
                        val sqlType = if (col in ProjectTableSchema.NUMERIC_STANDARD_COLUMNS) "REAL" else "TEXT"
                        db.execute("ALTER TABLE ${quoteIdent(tableName)} ADD COLUMN ${quoteIdent(col)} $sqlType")
                        existingCols.add(col)
                        colTypes[col] = sqlType
                    }
                }

                // 2. Удаляем удалённые строки по fid
                val currentFids = data.rows.mapNotNull { it.gpkgFid }.toSet()
                val existingFidsRes = db.query("SELECT ${quoteIdent(fidCol)} FROM ${quoteIdent(tableName)}")
                val fidsToDelete = LinkedHashSet<Long>(data.deletedGpkgFids)
                for (r in existingFidsRes.rows) {
                    val dbFid = (r.getOrNull(0) as? Number)?.toLong() ?: continue
                    if (dbFid !in currentFids) {
                        fidsToDelete.add(dbFid)
                    }
                }
                for (delFid in fidsToDelete) {
                    db.execute(
                        "DELETE FROM ${quoteIdent(tableName)} WHERE ${quoteIdent(fidCol)} = ?",
                        listOf(delFid),
                    )
                }

                // 3. Обновляем существующие строки (НЕ трогая geomCol) и вставляем новые
                if (exportCols.isNotEmpty()) {
                    val updateSetClause = exportCols.joinToString(", ") { "${quoteIdent(it)} = ?" }
                    val updateSql = "UPDATE ${quoteIdent(tableName)} SET $updateSetClause WHERE ${quoteIdent(fidCol)} = ?"

                    val insertColsClause = (listOf(geomCol) + exportCols).joinToString(", ") { quoteIdent(it) }
                    val placeholders = List(1 + exportCols.size) { "?" }.joinToString(", ")
                    val insertSql = "INSERT INTO ${quoteIdent(tableName)} ($insertColsClause) VALUES ($placeholders)"

                    val srsId = data.crsInfo?.srsId ?: 4326
                    for (row in data.rows) {
                        val attrArgs = exportCols.map { col ->
                            bindTypedCellValue(
                                rawValue = row.getField(col),
                                columnName = col,
                                declaredSqlType = colTypes[col].orEmpty(),
                            )
                        }
                        if (row.gpkgFid != null) {
                            db.execute(updateSql, attrArgs + row.gpkgFid)
                        } else {
                            val geomBlob = row.geometry?.rawBlob ?: run {
                                val lat = row.lat
                                val lon = row.lon
                                if (srsId == 4326 &&
                                    lat in -90.0..90.0 && lon in -180.0..180.0 &&
                                    (lat != 0.0 || lon != 0.0)
                                ) {
                                    GpkgGeometryCodec.encodePoint(lon, lat, srsId)
                                } else {
                                    null
                                }
                            }
                            db.execute(insertSql, listOf(geomBlob) + attrArgs)
                        }
                    }
                }

                // 4. Актуализируем метаданные gpkg_contents / gpkg_ogr_contents
                val hasOgrContents = db.query(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='gpkg_ogr_contents'"
                ).rows.isNotEmpty()
                if (hasOgrContents) {
                    val countRow = db.query("SELECT COUNT(*) FROM ${quoteIdent(tableName)}").rows.firstOrNull()
                    val count = (countRow?.getOrNull(0) as? Number)?.toLong() ?: data.rows.size.toLong()
                    db.execute(
                        "UPDATE gpkg_ogr_contents SET feature_count = ? WHERE lower(table_name) = lower(?)",
                        listOf(count, tableName),
                    )
                }
                val isoNow = currentUtcIsoTimestamp()
                db.execute(
                    "UPDATE gpkg_contents SET last_change = ? WHERE lower(table_name) = lower(?)",
                    listOf(isoNow, tableName),
                )

                db.setTransactionSuccessful()
            } finally {
                db.endTransaction()
            }

            // 5. Проверка целостности базы SQLite перед атомарной заменой
            val checkRes = db.query("PRAGMA integrity_check")
            val status = checkRes.rows.firstOrNull()?.getOrNull(0)?.toString().orEmpty()
            if (!status.equals("ok", ignoreCase = true)) {
                throw IOException("Нарушена целостность GeoPackage после записи: $status")
            }
        }

        deleteSqliteSidecars(stagedTmpGpkg)
    }

    private fun bindTypedCellValue(
        rawValue: String,
        columnName: String,
        declaredSqlType: String,
    ): Any? {
        val isRealType = columnName in ProjectTableSchema.NUMERIC_STANDARD_COLUMNS ||
            declaredSqlType.contains("REAL") ||
            declaredSqlType.contains("DOUBLE") ||
            declaredSqlType.contains("FLOAT")
        if (isRealType) {
            return RussianTextUtils.parseFiniteDoubleOrNull(rawValue) ?: 0.0
        }
        val isIntType = declaredSqlType.contains("INT")
        if (isIntType) {
            val cleaned = rawValue.trim()
            if (cleaned.isEmpty()) return null
            cleaned.toLongOrNull()?.let { return it }
            cleaned.replace(',', '.').toDoubleOrNull()?.let { if (it.isFinite()) return it.toLong() }
            return null
        }
        return rawValue
    }

    private fun readCrsInfo(db: GpkgDatabase, srsId: Int): CrsInfo? {
        val res = db.query(
            "SELECT srs_id, srs_name, organization, organization_coordsys_id, definition FROM gpkg_spatial_ref_sys WHERE srs_id = ? LIMIT 1",
            listOf(srsId),
        )
        val r = res.rows.firstOrNull() ?: return null
        return CrsInfo(
            srsId = (r.getOrNull(0) as? Number)?.toInt() ?: srsId,
            srsName = r.getOrNull(1)?.toString().orEmpty(),
            organization = r.getOrNull(2)?.toString().orEmpty(),
            orgCoordsysId = (r.getOrNull(3) as? Number)?.toInt() ?: srsId,
            definitionWkt = r.getOrNull(4)?.toString().orEmpty(),
        )
    }

    private fun findFallbackFeatureTable(db: GpkgDatabase): String? {
        val res = db.query(
            "SELECT name FROM sqlite_master WHERE type='table' " +
                "AND name NOT LIKE 'gpkg_%' " +
                "AND name NOT LIKE 'rtree_%' " +
                "AND name NOT LIKE 'sqlite_%' " +
                "ORDER BY name LIMIT 1"
        )
        return res.rows.firstOrNull()?.getOrNull(0)?.toString()
    }

    internal fun quoteIdent(ident: String): String {
        return "\"" + ident.replace("\"", "\"\"") + "\""
    }

    private fun deleteSqliteSidecars(dbFile: File) {
        for (suffix in listOf("-wal", "-shm", "-journal")) {
            val sidecar = File(dbFile.parentFile, dbFile.name + suffix)
            if (sidecar.exists()) {
                runCatching { sidecar.delete() }
            }
        }
    }

    private fun currentUtcIsoTimestamp(): String {
        val sdf = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
        sdf.timeZone = TimeZone.getTimeZone("UTC")
        return sdf.format(Date())
    }
}
