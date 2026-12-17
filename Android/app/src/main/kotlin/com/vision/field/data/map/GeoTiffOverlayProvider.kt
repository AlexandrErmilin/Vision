package com.vision.field.data.map

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import com.vision.field.data.crs.CrsTransformer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Управляет растровыми Bitmap-представлениями ортофотопланов GeoTIFF с жёстким лимитом ОЗУ (<= 16 МБ).
 */
class GeoTiffOverlayProvider {

    private val infoCache = HashMap<String, GeoTiffInfo>()

    private val bitmapCache = object : LruCache<String, Bitmap>(16 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount.coerceAtLeast(1)
    }

    fun getMemoryBitmap(filePath: String): Bitmap? = bitmapCache.get(filePath)

    suspend fun loadOverviewBitmap(
        file: File,
        fallbackCrs: CrsTransformer? = null,
        maxTargetDim: Int = 768,
    ): Pair<GeoTiffInfo?, Bitmap?> {
        val key = file.absolutePath
        bitmapCache.get(key)?.let { bmp ->
            return infoCache[key] to bmp
        }

        return withContext(Dispatchers.IO) {
            bitmapCache.get(key)?.let { bmp ->
                return@withContext infoCache[key] to bmp
            }
            val info = infoCache[key] ?: runCatching {
                GeoTiffReader.inspect(file, fallbackCrs)
            }.getOrNull()?.also { infoCache[key] = it }
                ?: return@withContext null to null

            val decoded = runCatching {
                GeoTiffReader.decodeOverviewArgb(
                    info = info,
                    maxTargetDim = maxTargetDim,
                    jpegChunkDecoder = ::decodeJpegChunkOnAndroid,
                )
            }.getOrNull() ?: return@withContext info to null

            val bmp = Bitmap.createBitmap(
                decoded.pixels,
                decoded.width,
                decoded.height,
                Bitmap.Config.ARGB_8888,
            )
            bitmapCache.put(key, bmp)
            info to bmp
        }
    }

    private fun decodeJpegChunkOnAndroid(jpegBytes: ByteArray): DecodedRasterArgb? {
        val bmp = BitmapFactory.decodeByteArray(jpegBytes, 0, jpegBytes.size) ?: return null
        val pixels = IntArray(bmp.width * bmp.height)
        bmp.getPixels(pixels, 0, bmp.width, 0, 0, bmp.width, bmp.height)
        val w = bmp.width
        val h = bmp.height
        bmp.recycle()
        return DecodedRasterArgb(w, h, pixels)
    }

    fun clear() {
        bitmapCache.evictAll()
        infoCache.clear()
    }
}
