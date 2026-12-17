package com.vision.field.data.gpkg

import org.sqlite.Function
import java.io.File
import java.sql.Connection
import java.sql.DriverManager
import java.sql.Types

/**
 * JVM-реализация GpkgSqlBridge поверх org.xerial:sqlite-jdbc для модульных тестов
 * (с регистрацией ST_IsEmpty / ST_MinX / ST_MaxX / ST_MinY / ST_MaxY для триггеров R-Tree).
 */
class JdbcGpkgBridge : GpkgSqlBridge {

    override fun open(file: File, readOnly: Boolean): GpkgDatabase {
        val url = "jdbc:sqlite:${file.absolutePath}"
        val conn = DriverManager.getConnection(url)
        registerSpatialFunctions(conn)
        return JdbcGpkgDatabase(conn)
    }

    private fun registerSpatialFunctions(conn: Connection) {
        Function.create(
            conn,
            "ST_IsEmpty",
            object : Function() {
                override fun xFunc() {
                    val blob = value_blob(0)
                    result(GpkgGeometryCodec.stIsEmpty(blob))
                }
            },
            1,
            Function.FLAG_DETERMINISTIC,
        )
        fun registerDoubleFn(name: String, extractor: (ByteArray?) -> Double?) {
            Function.create(
                conn,
                name,
                object : Function() {
                    override fun xFunc() {
                        val v = extractor(value_blob(0))
                        if (v != null && v.isFinite()) result(v) else result()
                    }
                },
                1,
                Function.FLAG_DETERMINISTIC,
            )
        }
        registerDoubleFn("ST_MinX", GpkgGeometryCodec::stMinX)
        registerDoubleFn("ST_MaxX", GpkgGeometryCodec::stMaxX)
        registerDoubleFn("ST_MinY", GpkgGeometryCodec::stMinY)
        registerDoubleFn("ST_MaxY", GpkgGeometryCodec::stMaxY)
    }

    private class JdbcGpkgDatabase(
        private val conn: Connection,
    ) : GpkgDatabase {
        private var txCommitted = false

        override fun query(sql: String, args: List<Any?>): GpkgQueryResult {
            conn.prepareStatement(sql).use { stmt ->
                bindParams(stmt, args)
                stmt.executeQuery().use { rs ->
                    val meta = rs.metaData
                    val cols = (1..meta.columnCount).map { meta.getColumnLabel(it) }
                    val rows = ArrayList<List<Any?>>()
                    while (rs.next()) {
                        val row = (1..meta.columnCount).map { idx -> rs.getObject(idx) }
                        rows.add(row)
                    }
                    return GpkgQueryResult(cols, rows)
                }
            }
        }

        override fun execute(sql: String, args: List<Any?>) {
            if (args.isEmpty()) {
                conn.createStatement().use { st -> st.execute(sql) }
                return
            }
            conn.prepareStatement(sql).use { stmt ->
                bindParams(stmt, args)
                stmt.execute()
            }
        }

        override fun beginTransaction() {
            conn.autoCommit = false
            txCommitted = false
        }

        override fun setTransactionSuccessful() {
            txCommitted = true
        }

        override fun endTransaction() {
            try {
                if (txCommitted) {
                    conn.commit()
                } else {
                    conn.rollback()
                }
            } finally {
                conn.autoCommit = true
                txCommitted = false
            }
        }

        override fun close() {
            conn.close()
        }

        private fun bindParams(stmt: java.sql.PreparedStatement, args: List<Any?>) {
            for (i in args.indices) {
                val pIdx = i + 1
                when (val v = args[i]) {
                    null -> stmt.setNull(pIdx, Types.NULL)
                    is ByteArray -> stmt.setBytes(pIdx, v)
                    is Long -> stmt.setLong(pIdx, v)
                    is Int -> stmt.setInt(pIdx, v)
                    is Double -> stmt.setDouble(pIdx, v)
                    is Float -> stmt.setDouble(pIdx, v.toDouble())
                    is Boolean -> stmt.setInt(pIdx, if (v) 1 else 0)
                    else -> stmt.setString(pIdx, v.toString())
                }
            }
        }
    }
}
