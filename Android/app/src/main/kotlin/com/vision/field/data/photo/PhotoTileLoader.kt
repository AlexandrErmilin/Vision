package com.vision.field.data.photo

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapRegionDecoder
import android.graphics.Matrix
import android.graphics.Rect
import android.os.Build
import android.util.LruCache
import androidx.exifinterface.media.ExifInterface
import java.io.File
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

data class ImageMeta(
    val rawWidth: Int,
    val rawHeight: Int,
    val displayWidth: Int,
    val displayHeight: Int,
    val exifOrientation: Int,
    val fileSizeBytes: Long,
)

data class NormalizedRect(
    val left: Float,
    val top: Float,
    val right: Float,
    val bottom: Float,
)

data class TileCropResult(
    val bitmap: Bitmap,
    val normalizedRect: NormalizedRect,
)

/**
 * Безопасный по памяти загрузчик фотографий высокого разрешения и готовых масок (Android 7.0+ / 2 ГБ ОЗУ):
 * - учитывает EXIF-ориентацию камеры;
 * - строит облегчённый обзорный снимок (inSampleSize + RGB_565 для фото, ARGB_8888 для масок);
 * - при сильном увеличении декодирует только видимую область через BitmapRegionDecoder;
 * - ограничивает размер LruCache в пределах 24 МБ.
 */
object PhotoTileLoader {

    private const val MAX_CACHE_BYTES = 24 * 1024 * 1024

    private val memoryCache: LruCache<String, Bitmap> by lazy {
        val maxAppMem = Runtime.getRuntime().maxMemory().coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
        val cacheBytes = min(MAX_CACHE_BYTES, max(4 * 1024 * 1024, maxAppMem / 8))
        object : LruCache<String, Bitmap>(cacheBytes) {
            override fun sizeOf(key: String, value: Bitmap): Int =
                value.allocationByteCount.coerceAtLeast(1024)
        }
    }

    fun clearCache() {
        memoryCache.evictAll()
    }

    fun readImageMeta(file: File): ImageMeta? {
        if (!file.exists() || !file.isFile) return null
        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, opts)
        val rawW = opts.outWidth
        val rawH = opts.outHeight
        if (rawW <= 0 || rawH <= 0) return null

        val exifOrientation = runCatching {
            ExifInterface(file.absolutePath).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)

        val swapped = exifOrientation == ExifInterface.ORIENTATION_ROTATE_90 ||
            exifOrientation == ExifInterface.ORIENTATION_ROTATE_270 ||
            exifOrientation == ExifInterface.ORIENTATION_TRANSPOSE ||
            exifOrientation == ExifInterface.ORIENTATION_TRANSVERSE

        return ImageMeta(
            rawWidth = rawW,
            rawHeight = rawH,
            displayWidth = if (swapped) rawH else rawW,
            displayHeight = if (swapped) rawW else rawH,
            exifOrientation = exifOrientation,
            fileSizeBytes = file.length(),
        )
    }

    fun loadPreviewBitmap(
        file: File,
        maxSidePx: Int = 1920,
        isMask: Boolean = false,
    ): Bitmap? {
        if (!file.exists() || !file.isFile) return null
        val key = "${file.absolutePath}|${file.lastModified()}|$maxSidePx|$isMask"
        memoryCache.get(key)?.takeIf { !it.isRecycled }?.let { return it }

        val meta = readImageMeta(file) ?: return null
        val sample = computeInSampleSize(meta.rawWidth, meta.rawHeight, maxSidePx, maxSidePx)
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inPreferredConfig = if (isMask) Bitmap.Config.ARGB_8888 else Bitmap.Config.RGB_565
        }
        val decoded = BitmapFactory.decodeFile(file.absolutePath, opts) ?: return null
        val oriented = applyExifOrientation(decoded, meta.exifOrientation)
        memoryCache.put(key, oriented)
        return oriented
    }

    fun loadThumbnail(file: File, maxSidePx: Int = 256): Bitmap? =
        loadPreviewBitmap(file = file, maxSidePx = maxSidePx, isMask = false)

    /**
     * Загружает фрагмент исходного снимка высокого разрешения в координатах [displayNormRect]
     * отображаемого (уже повёрнутого по EXIF) изображения.
     */
    fun loadHighResTile(
        file: File,
        displayNormRect: NormalizedRect,
        meta: ImageMeta,
        targetViewportPx: Int = 1440,
    ): TileCropResult? {
        if (!file.exists() || !file.isFile) return null
        val clamped = NormalizedRect(
            left = displayNormRect.left.coerceIn(0f, 1f),
            top = displayNormRect.top.coerceIn(0f, 1f),
            right = displayNormRect.right.coerceIn(0f, 1f),
            bottom = displayNormRect.bottom.coerceIn(0f, 1f),
        )
        if (clamped.right - clamped.left <= 0.01f || clamped.bottom - clamped.top <= 0.01f) return null

        val rawRect = mapDisplayNormRectToRawRect(clamped, meta)
        if (rawRect.width() <= 4 || rawRect.height() <= 4) return null

        var decoder: BitmapRegionDecoder? = null
        return try {
            decoder = if (Build.VERSION.SDK_INT >= 31) {
                BitmapRegionDecoder.newInstance(file.absolutePath)
            } else {
                @Suppress("DEPRECATION")
                BitmapRegionDecoder.newInstance(file.absolutePath, false)
            }
            val sample = computeInSampleSize(
                rawRect.width(),
                rawRect.height(),
                targetViewportPx,
                targetViewportPx,
            )
            val opts = BitmapFactory.Options().apply {
                inSampleSize = sample
                inPreferredConfig = Bitmap.Config.RGB_565
            }
            val regionBmp = decoder?.decodeRegion(rawRect, opts) ?: return null
            val orientedBmp = applyExifOrientation(regionBmp, meta.exifOrientation)
            val actualDisplayNorm = mapRawRectToDisplayNormRect(rawRect, meta)
            TileCropResult(bitmap = orientedBmp, normalizedRect = actualDisplayNorm)
        } catch (_: Throwable) {
            null
        } finally {
            runCatching { decoder?.recycle() }
        }
    }

    private fun computeInSampleSize(
        width: Int,
        height: Int,
        reqWidth: Int,
        reqHeight: Int,
    ): Int {
        var inSampleSize = 1
        while ((width / inSampleSize) > reqWidth || (height / inSampleSize) > reqHeight) {
            inSampleSize *= 2
        }
        return inSampleSize.coerceAtLeast(1)
    }

    private fun applyExifOrientation(source: Bitmap, orientation: Int): Bitmap {
        val matrix = Matrix()
        when (orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.setScale(-1f, 1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.setRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> {
                matrix.setRotate(180f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_TRANSPOSE -> {
                matrix.setRotate(90f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.setRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> {
                matrix.setRotate(-90f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.setRotate(-90f)
            else -> return source
        }
        return try {
            val rotated = Bitmap.createBitmap(source, 0, 0, source.width, source.height, matrix, true)
            if (rotated != source) source.recycle()
            rotated
        } catch (_: OutOfMemoryError) {
            source
        }
    }

    private fun mapDisplayNormRectToRawRect(d: NormalizedRect, meta: ImageMeta): Rect {
        val p1 = displayNormToRawNorm(d.left, d.top, meta.exifOrientation)
        val p2 = displayNormToRawNorm(d.right, d.bottom, meta.exifOrientation)
        val minRx = min(p1.first, p2.first).coerceIn(0f, 1f)
        val maxRx = max(p1.first, p2.first).coerceIn(0f, 1f)
        val minRy = min(p1.second, p2.second).coerceIn(0f, 1f)
        val maxRy = max(p1.second, p2.second).coerceIn(0f, 1f)

        val l = floor(minRx * meta.rawWidth).toInt().coerceIn(0, meta.rawWidth - 1)
        val t = floor(minRy * meta.rawHeight).toInt().coerceIn(0, meta.rawHeight - 1)
        val r = ceil(maxRx * meta.rawWidth).roundToInt().coerceIn(l + 1, meta.rawWidth)
        val b = ceil(maxRy * meta.rawHeight).roundToInt().coerceIn(t + 1, meta.rawHeight)
        return Rect(l, t, r, b)
    }

    private fun mapRawRectToDisplayNormRect(raw: Rect, meta: ImageMeta): NormalizedRect {
        val rx0 = raw.left.toFloat() / meta.rawWidth.toFloat()
        val ry0 = raw.top.toFloat() / meta.rawHeight.toFloat()
        val rx1 = raw.right.toFloat() / meta.rawWidth.toFloat()
        val ry1 = raw.bottom.toFloat() / meta.rawHeight.toFloat()
        val d1 = rawNormToDisplayNorm(rx0, ry0, meta.exifOrientation)
        val d2 = rawNormToDisplayNorm(rx1, ry1, meta.exifOrientation)
        return NormalizedRect(
            left = min(d1.first, d2.first).coerceIn(0f, 1f),
            top = min(d1.second, d2.second).coerceIn(0f, 1f),
            right = max(d1.first, d2.first).coerceIn(0f, 1f),
            bottom = max(d1.second, d2.second).coerceIn(0f, 1f),
        )
    }

    private fun displayNormToRawNorm(dx: Float, dy: Float, orientation: Int): Pair<Float, Float> =
        when (orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> (1f - dx) to dy
            ExifInterface.ORIENTATION_ROTATE_180 -> (1f - dx) to (1f - dy)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> dx to (1f - dy)
            ExifInterface.ORIENTATION_TRANSPOSE -> dy to dx
            ExifInterface.ORIENTATION_ROTATE_90 -> dy to (1f - dx)
            ExifInterface.ORIENTATION_TRANSVERSE -> (1f - dy) to (1f - dx)
            ExifInterface.ORIENTATION_ROTATE_270 -> (1f - dy) to dx
            else -> dx to dy
        }

    private fun rawNormToDisplayNorm(rx: Float, ry: Float, orientation: Int): Pair<Float, Float> =
        when (orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> (1f - rx) to ry
            ExifInterface.ORIENTATION_ROTATE_180 -> (1f - rx) to (1f - ry)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> rx to (1f - ry)
            ExifInterface.ORIENTATION_TRANSPOSE -> ry to rx
            ExifInterface.ORIENTATION_ROTATE_90 -> (1f - ry) to rx
            ExifInterface.ORIENTATION_TRANSVERSE -> (1f - ry) to (1f - rx)
            ExifInterface.ORIENTATION_ROTATE_270 -> ry to (1f - rx)
            else -> rx to ry
        }
}
