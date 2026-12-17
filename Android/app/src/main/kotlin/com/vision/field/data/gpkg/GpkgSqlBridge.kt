package com.vision.field.data.gpkg

import io.requery.android.database.sqlite.SQLiteDatabase
import io.requery.android.database.sqlite.SQLiteDatabaseConfiguration
import io.requery.android.database.sqlite.SQLiteFunction
import java.io.Closeable
import java.io.File

/**
 * Результат SQL-запроса по GeoPackage без зависимости от android.database.Cursor.
 */
data class GpkgQueryResult(
    val columns: List<String>,
    val rows: List<List<Any?>>,
)

interface GpkgDatabase : Closeable {
    fun query(sql: String, args: List<Any?> = emptyList()): GpkgQueryResult
    fun execute(sql: String, args: List<Any?> = emptyList())
    fun beginTransaction()
    fun setTransactionSuccessful()
    fun endTransaction()
}

interface GpkgSqlBridge {
    fun open(file: File, readOnly: Boolean): GpkgDatabase
}

/**
 * Реализация моста GeoPackage для Android 7.0+ (API 24+) на базе io.requery sqlite-android
 * со встроенным модулем R-Tree и зарегистрированными функциями ST_IsEmpty / ST_Min* / ST_Max*.
 */
class AndroidRequeryGpkgBridge : GpkgSqlBridge {

    override fun open(file: File, readOnly: Boolean): GpkgDatabase {
        val flags = if (readOnly) {
            SQLiteDatabase.OPEN_READONLY
        } else {
            SQLiteDatabase.OPEN_READWRITE
        }
        val config = SQLiteDatabaseConfiguration(file.absolutePath, flags)
        registerSpatialFunctions(config)
        val db = SQLiteDatabase.openDatabase(config, null, null)
        return RequeryGpkgDatabase(db)
    }

    private fun registerSpatialFunctions(config: SQLiteDatabaseConfiguration) {
        val detFlag = SQLiteDatabase.Function.FLAG_DETERMINISTIC
        config.functions.add(
            SQLiteFunction(
                "ST_IsEmpty",
                1,
                SQLiteDatabase.Function { args, result ->
                    val blob = args.getBlob(0)
                    result.set(GpkgGeometryCodec.stIsEmpty(blob))
                },
                detFlag,
            )
        )
        config.functions.add(
            SQLiteFunction(
                "ST_MinX",
                1,
                SQLiteDatabase.Function { args, result ->
                    val v = GpkgGeometryCodec.stMinX(args.getBlob(0))
                    if (v != null && v.isFinite()) result.set(v) else result.setNull()
                },
                detFlag,
            )
        )
        config.functions.add(
            SQLiteFunction(
                "ST_MaxX",
                1,
                SQLiteDatabase.Function { args, result ->
                    val v = GpkgGeometryCodec.stMaxX(args.getBlob(0))
                    if (v != null && v.isFinite()) result.set(v) else result.setNull()
                },
                detFlag,
            )
        )
        config.functions.add(
            SQLiteFunction(
                "ST_MinY",
                1,
                SQLiteDatabase.Function { args, result ->
                    val v = GpkgGeometryCodec.stMinY(args.getBlob(0))
                    if (v != null && v.isFinite()) result.set(v) else result.setNull()
                },
                detFlag,
            )
        )
        config.functions.add(
            SQLiteFunction(
                "ST_MaxY",
                1,
                SQLiteDatabase.Function { args, result ->
                    val v = GpkgGeometryCodec.stMaxY(args.getBlob(0))
                    if (v != null && v.isFinite()) result.set(v) else result.setNull()
                },
                detFlag,
            )
        )
    }

    private class RequeryGpkgDatabase(
        private val db: SQLiteDatabase,
    ) : GpkgDatabase {

        override fun query(sql: String, args: List<Any?>): GpkgQueryResult {
            val strArgs = args.map { it?.toString() }.toTypedArray()
            db.rawQuery(sql, strArgs).use { cursor ->
                val cols = cursor.columnNames.toList()
                val rows = ArrayList<List<Any?>>()
                while (cursor.moveToNext()) {
                    val row = ArrayList<Any?>(cols.size)
                    for (c in cols.indices) {
                        val value: Any? = when (cursor.getType(c)) {
                            android.database.Cursor.FIELD_TYPE_NULL -> null
                            android.database.Cursor.FIELD_TYPE_INTEGER -> cursor.getLong(c)
                            android.database.Cursor.FIELD_TYPE_FLOAT -> cursor.getDouble(c)
                            android.database.Cursor.FIELD_TYPE_STRING -> cursor.getString(c)
                            android.database.Cursor.FIELD_TYPE_BLOB -> cursor.getBlob(c)
                            else -> cursor.getString(c)
                        }
                        row.add(value)
                    }
                    rows.add(row)
                }
                return GpkgQueryResult(cols, rows)
            }
        }

        override fun execute(sql: String, args: List<Any?>) {
            if (args.isEmpty()) {
                db.execSQL(sql)
                return
            }
            val stmt = db.compileStatement(sql)
            try {
                for (idx in args.indices) {
                    val bindIdx = idx + 1
                    when (val v = args[idx]) {
                        null -> stmt.bindNull(bindIdx)
                        is ByteArray -> stmt.bindBlob(bindIdx, v)
                        is Long -> stmt.bindLong(bindIdx, v)
                        is Int -> stmt.bindLong(bindIdx, v.toLong())
                        is Double -> stmt.bindDouble(bindIdx, v)
                        is Float -> stmt.bindDouble(bindIdx, v.toDouble())
                        is Boolean -> stmt.bindLong(bindIdx, if (v) 1L else 0L)
                        else -> stmt.bindString(bindIdx, v.toString())
                    }
                }
                stmt.execute()
            } finally {
                stmt.close()
            }
        }

        override fun beginTransaction() {
            db.beginTransaction()
        }

        override fun setTransactionSuccessful() {
            db.setTransactionSuccessful()
        }

        override fun endTransaction() {
            db.endTransaction()
        }

        override fun close() {
            db.close()
        }
    }
}
