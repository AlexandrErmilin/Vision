package com.vision.field.data.map

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.gpkg.AndroidRequeryGpkgBridge
import com.vision.field.data.gpkg.GpkgDatabase
import com.vision.field.data.gpkg.GpkgSqlBridge
import java.io.Closeable
import java.io.File
import java.util.concurrent.ConcurrentHashMap

data class MbtilesMetadata(
    val file: File,
    val name: String,
    val format: String,
    val minZoom: Int,
    val maxZoom: Int,
    val bounds: GeoBounds?,
    val isVectorFormat: Boolean,
)

/**
 * Чтение растровых офлайн-карт формата MBTiles (SQLite со схемой TMS: tmsY = 2^z - 1 - y).
 * Использует единый GpkgSqlBridge (requery sqlite-android на устройстве и xerial sqlite-jdbc в тестах).
 */
class MbtilesTileSource private constructor(
    val metadata: MbtilesMetadata,
    private val db: GpkgDatabase,
) : Closeable {

    private val queryLock = Any()

    fun readTileBytes(z: Int, x: Int, y: Int): ByteArray? {
        if (z < 0 || z > 22) return null
        val tmsY = xyzYToTmsY(z, y)
        synchronized(queryLock) {
            val res = db.query(
                "SELECT tile_data FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ? LIMIT 1",
                listOf(z, x, tmsY),
            )
            val row = res.rows.firstOrNull() ?: return null
            return row.firstOrNull() as? ByteArray
        }
    }

    override fun close() {
        synchronized(queryLock) {
            runCatching { db.close() }
        }
    }

    companion object {
        fun xyzYToTmsY(zoom: Int, xyzY: Int): Int {
            val maxIndex = (1 shl zoom.coerceIn(0, 22)) - 1
            return maxIndex - xyzY
        }

        fun open(
            file: File,
            sqlBridge: GpkgSqlBridge = AndroidRequeryGpkgBridge(),
        ): MbtilesTileSource {
            val db = sqlBridge.open(file, readOnly = true)
            try {
                val meta = readMetadataFromDb(file, db)
                return MbtilesTileSource(meta, db)
            } catch (t: Throwable) {
                runCatching { db.close() }
                throw t
            }
        }

        fun inspectMetadata(
            file: File,
            sqlBridge: GpkgSqlBridge = AndroidRequeryGpkgBridge(),
        ): MbtilesMetadata {
            sqlBridge.open(file, readOnly = true).use { db ->
                return readMetadataFromDb(file, db)
            }
        }

        private fun readMetadataFromDb(file: File, db: GpkgDatabase): MbtilesMetadata {
            val map = HashMap<String, String>()
            runCatching {
                val res = db.query("SELECT name, value FROM metadata")
                for (row in res.rows) {
                    val k = row.getOrNull(0)?.toString()?.trim()?.lowercase() ?: continue
                    val v = row.getOrNull(1)?.toString()?.trim() ?: ""
                    map[k] = v
                }
            }

            val name = map["name"]?.takeIf { it.isNotBlank() } ?: file.nameWithoutExtension
            val format = map["format"]?.takeIf { it.isNotBlank() }?.lowercase() ?: "png"
            val isVector = format == "pbf" || format == "mvt"

            var minZ = map["minzoom"]?.toIntOrNull()
            var maxZ = map["maxzoom"]?.toIntOrNull()
            if (minZ == null || maxZ == null) {
                runCatching {
                    val zRes = db.query("SELECT MIN(zoom_level), MAX(zoom_level) FROM tiles")
                    val row = zRes.rows.firstOrNull()
                    if (minZ == null) minZ = (row?.getOrNull(0) as? Number)?.toInt()
                    if (maxZ == null) maxZ = (row?.getOrNull(1) as? Number)?.toInt()
                }
            }
            val safeMinZ = (minZ ?: 0).coerceIn(0, 22)
            val safeMaxZ = (maxZ ?: 19).coerceIn(safeMinZ, 22)

            val bounds = parseBoundsCsv(map["bounds"])
            return MbtilesMetadata(
                file = file,
                name = name,
                format = format,
                minZoom = safeMinZ,
                maxZoom = safeMaxZ,
                bounds = bounds,
                isVectorFormat = isVector,
            )
        }

        internal fun parseBoundsCsv(raw: String?): GeoBounds? {
            val text = raw?.trim() ?: return null
            val parts = text.split(',').mapNotNull { it.trim().toDoubleOrNull() }
            if (parts.size < 4) return null
            val minLon = parts[0]
            val minLat = parts[1]
            val maxLon = parts[2]
            val maxLat = parts[3]
            if (!minLat.isFinite() || !maxLat.isFinite() || !minLon.isFinite() || !maxLon.isFinite()) {
                return null
            }
            if (minLat !in -90.0..90.0 || maxLat !in -90.0..90.0 ||
                minLon !in -180.0..180.0 || maxLon !in -180.0..180.0
            ) {
                return null
            }
            return GeoBounds(
                minLat = minOf(minLat, maxLat),
                maxLat = maxOf(minLat, maxLat),
                minLon = minOf(minLon, maxLon),
                maxLon = maxOf(minLon, maxLon),
            )
        }
    }
}

/**
 * Управляет открытыми архивами MBTiles и кэшем декодированных изображений в ОЗУ (до 8 МБ).
 */
class MbtilesTileCache(
    private val sqlBridge: GpkgSqlBridge = AndroidRequeryGpkgBridge(),
) : Closeable {
    private val openSources = ConcurrentHashMap<String, MbtilesTileSource>()

    private val bitmapCache = object : LruCache<String, Bitmap>(8 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount.coerceAtLeast(1)
    }

    fun getMemoryTile(filePath: String, z: Int, x: Int, y: Int): Bitmap? =
        bitmapCache.get("$filePath:$z:$x:$y")

    fun loadTile(file: File, z: Int, x: Int, y: Int): Bitmap? {
        val key = "${file.absolutePath}:$z:$x:$y"
        bitmapCache.get(key)?.let { return it }

        val src = openSources[file.absolutePath] ?: synchronized(openSources) {
            openSources[file.absolutePath] ?: runCatching { MbtilesTileSource.open(file, sqlBridge) }
                .getOrNull()
                ?.also { openSources[file.absolutePath] = it }
        } ?: return null

        if (src.metadata.isVectorFormat) return null
        val bytes = src.readTileBytes(z, x, y) ?: return null
        val bmp = runCatching { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }.getOrNull() ?: return null
        bitmapCache.put(key, bmp)
        return bmp
    }

    override fun close() {
        bitmapCache.evictAll()
        synchronized(openSources) {
            openSources.values.forEach { runCatching { it.close() } }
            openSources.clear()
        }
    }
}
