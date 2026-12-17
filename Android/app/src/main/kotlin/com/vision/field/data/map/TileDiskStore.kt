package com.vision.field.data.map

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.ConcurrentHashMap

/**
 * Потокобезопасное локальное хранилище картографических плиток (в ОЗУ + на диске).
 * Ограничено 16 МБ ОЗУ для стабильной работы на планшетах Android 7.0 с 2 ГБ памяти.
 */
class TileDiskStore(
    private val cacheRootDir: File,
) {
    private val tilesRoot = File(cacheRootDir, "vision_map_tiles")
    private val networkSemaphore = Semaphore(permits = 4)
    private val inFlightKeys = ConcurrentHashMap<String, Boolean>()

    private val memoryCache = object : LruCache<String, Bitmap>(16 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount.coerceAtLeast(1)
    }

    fun tileKey(layer: MapBaseLayer, z: Int, x: Int, y: Int): String = "${layer.id}:$z:$x:$y"

    fun getFromMemory(layer: MapBaseLayer, z: Int, x: Int, y: Int): Bitmap? =
        memoryCache.get(tileKey(layer, z, x, y))

    fun tileFile(layer: MapBaseLayer, z: Int, x: Int, y: Int): File =
        File(tilesRoot, "${layer.id}/$z/$x/$y.tile")

    fun hasOnDisk(layer: MapBaseLayer, z: Int, x: Int, y: Int): Boolean {
        val f = tileFile(layer, z, x, y)
        return f.isFile && f.length() > 0L
    }

    fun readBytesFromDisk(layer: MapBaseLayer, z: Int, x: Int, y: Int): ByteArray? {
        val f = tileFile(layer, z, x, y)
        if (!f.isFile || f.length() <= 0L) return null
        return runCatching { f.readBytes() }.getOrNull()
    }

    fun writeBytesToDisk(layer: MapBaseLayer, z: Int, x: Int, y: Int, bytes: ByteArray) {
        if (bytes.isEmpty()) return
        val target = tileFile(layer, z, x, y)
        target.parentFile?.mkdirs()
        val tmp = File(target.parentFile, "${target.name}.tmp_${Thread.currentThread().id}")
        try {
            tmp.writeBytes(bytes)
            if (target.exists()) target.delete()
            if (!tmp.renameTo(target)) {
                tmp.copyTo(target, overwrite = true)
                tmp.delete()
            }
        } finally {
            if (tmp.exists()) tmp.delete()
        }
    }

    suspend fun loadOrFetchTile(
        layer: MapBaseLayer,
        z: Int,
        x: Int,
        y: Int,
        allowNetwork: Boolean = true,
    ): Bitmap? {
        if (layer == MapBaseLayer.NONE_GRID) return null
        val key = tileKey(layer, z, x, y)
        memoryCache.get(key)?.let { return it }

        return withContext(Dispatchers.IO) {
            memoryCache.get(key)?.let { return@withContext it }

            val diskBytes = readBytesFromDisk(layer, z, x, y)
            if (diskBytes != null) {
                val bmp = decodeBitmap(diskBytes)
                if (bmp != null) {
                    memoryCache.put(key, bmp)
                    return@withContext bmp
                }
            }

            if (!allowNetwork) return@withContext null
            val urlStr = layer.tileUrl(z, x, y) ?: return@withContext null
            if (inFlightKeys.putIfAbsent(key, true) != null) return@withContext null

            try {
                networkSemaphore.withPermit {
                    val fetched = downloadTileBytes(urlStr) ?: return@withPermit null
                    val bmp = decodeBitmap(fetched) ?: return@withPermit null
                    writeBytesToDisk(layer, z, x, y, fetched)
                    memoryCache.put(key, bmp)
                    bmp
                }
            } finally {
                inFlightKeys.remove(key)
            }
        }
    }

    suspend fun downloadAndStoreOnly(
        layer: MapBaseLayer,
        z: Int,
        x: Int,
        y: Int,
    ): Int {
        if (layer == MapBaseLayer.NONE_GRID) return 0
        if (hasOnDisk(layer, z, x, y)) return -1
        val urlStr = layer.tileUrl(z, x, y) ?: return 0
        val bytes = downloadTileBytes(urlStr) ?: return 0
        if (!isValidImageHeader(bytes)) return 0
        writeBytesToDisk(layer, z, x, y, bytes)
        return bytes.size
    }

    fun calculateDiskCacheBytes(): Long {
        if (!tilesRoot.exists()) return 0L
        var total = 0L
        tilesRoot.walkTopDown().forEach { f ->
            if (f.isFile && !f.name.contains(".tmp_")) {
                total += f.length()
            }
        }
        return total
    }

    fun clearMemoryCache() {
        memoryCache.evictAll()
    }

    fun clearDiskCache() {
        memoryCache.evictAll()
        runCatching { tilesRoot.deleteRecursively() }
    }

    private fun downloadTileBytes(urlStr: String): ByteArray? {
        var conn: HttpURLConnection? = null
        return try {
            val url = URL(urlStr)
            conn = (url.openConnection() as HttpURLConnection).apply {
                connectTimeout = 6_000
                readTimeout = 8_000
                instanceFollowRedirects = true
                setRequestProperty("User-Agent", "VisionFieldAndroid/1.0 (+https://github.com)")
                setRequestProperty("Accept", "image/png,image/jpeg,image/webp,image/*;q=0.8")
            }
            if (conn.responseCode != HttpURLConnection.HTTP_OK) return null
            conn.inputStream.use { input ->
                val out = ByteArrayOutputStream(16_384)
                val buf = ByteArray(8_192)
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    out.write(buf, 0, read)
                }
                out.toByteArray().takeIf { it.isNotEmpty() }
            }
        } catch (_: Throwable) {
            null
        } finally {
            conn?.disconnect()
        }
    }

    private fun decodeBitmap(bytes: ByteArray): Bitmap? {
        val opts = BitmapFactory.Options().apply {
            inPreferredConfig = Bitmap.Config.RGB_565
        }
        return runCatching { BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts) }.getOrNull()
    }

    private fun isValidImageHeader(bytes: ByteArray): Boolean {
        if (bytes.size < 12) return false
        val isPng = bytes[0] == 0x89.toByte() && bytes[1] == 0x50.toByte() && bytes[2] == 0x4E.toByte()
        val isJpg = bytes[0] == 0xFF.toByte() && bytes[1] == 0xD8.toByte()
        val isWebp = bytes[0] == 'R'.code.toByte() && bytes[1] == 'I'.code.toByte() &&
            bytes[2] == 'F'.code.toByte() && bytes[3] == 'F'.code.toByte()
        return isPng || isJpg || isWebp
    }
}
