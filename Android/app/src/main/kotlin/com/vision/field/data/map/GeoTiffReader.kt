package com.vision.field.data.map

import com.vision.field.data.crs.CrsTransformer
import com.vision.field.data.crs.GeoBounds
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.zip.Inflater
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

data class TiffIfdInfo(
    val index: Int,
    val width: Int,
    val height: Int,
    val compression: Int,
    val samplesPerPixel: Int,
    val bitsPerSample: Int,
    val photometric: Int,
    val planarConfig: Int,
    val rowsPerStrip: Int,
    val stripOffsets: LongArray,
    val stripByteCounts: LongArray,
    val tileWidth: Int,
    val tileLength: Int,
    val tileOffsets: LongArray,
    val tileByteCounts: LongArray,
    val jpegTables: ByteArray?,
) {
    val isTiled: Boolean get() = tileWidth > 0 && tileLength > 0 && tileOffsets.isNotEmpty()
}

data class GeoTiffAffine(
    val originX: Double,
    val originY: Double,
    val pixelScaleX: Double,
    val pixelScaleY: Double, // Отрицательное значение означает ось Y сверху вниз (стандарт ГИС)
    val rotX: Double = 0.0,
    val rotY: Double = 0.0,
) {
    fun pixelToModel(px: Double, py: Double): Pair<Double, Double> {
        val mx = originX + px * pixelScaleX + py * rotX
        val my = originY + px * rotY + py * pixelScaleY
        return mx to my
    }
}

data class GeoTiffInfo(
    val file: File,
    val width: Int,
    val height: Int,
    val byteOrder: ByteOrder,
    val ifds: List<TiffIfdInfo>,
    val epsgCode: Int?,
    val crsLabel: String,
    val affine: GeoTiffAffine?,
    val wgs84Bounds: GeoBounds?,
    val hasGeoreference: Boolean,
)

data class DecodedRasterArgb(
    val width: Int,
    val height: Int,
    val pixels: IntArray,
)

/**
 * Потоковый низкоуровневый читатель ортофотопланов GeoTIFF (.tif / .tiff) и сопутствующих .tfw файлов.
 * Читает только необходимые тайлы или полосы (Strips) в пределах бюджета ОЗУ, без полной распаковки снимка.
 */
object GeoTiffReader {

    private const val TAG_IMAGE_WIDTH = 256
    private const val TAG_IMAGE_LENGTH = 257
    private const val TAG_BITS_PER_SAMPLE = 258
    private const val TAG_COMPRESSION = 259
    private const val TAG_PHOTOMETRIC = 262
    private const val TAG_STRIP_OFFSETS = 273
    private const val TAG_SAMPLES_PER_PIXEL = 277
    private const val TAG_ROWS_PER_STRIP = 278
    private const val TAG_STRIP_BYTE_COUNTS = 279
    private const val TAG_PLANAR_CONFIG = 284
    private const val TAG_TILE_WIDTH = 322
    private const val TAG_TILE_LENGTH = 323
    private const val TAG_TILE_OFFSETS = 324
    private const val TAG_TILE_BYTE_COUNTS = 325
    private const val TAG_JPEG_TABLES = 347

    private const val TAG_MODEL_PIXEL_SCALE = 33550
    private const val TAG_MODEL_TIEPOINT = 33922
    private const val TAG_MODEL_TRANSFORM = 34264
    private const val TAG_GEO_KEY_DIRECTORY = 34735

    private const val GEOKEY_GEOGRAPHIC_TYPE = 2048
    private const val GEOKEY_PROJECTED_CS_TYPE = 3072

    fun inspect(file: File, fallbackCrs: CrsTransformer? = null): GeoTiffInfo {
        RandomAccessFile(file, "r").use { raf ->
            val len = raf.length()
            if (len < 8L) {
                throw IllegalArgumentException("Файл слишком мал для формата TIFF: ${file.name}")
            }
            val header = ByteArray(8)
            raf.seek(0L)
            raf.readFully(header)

            val order = when {
                header[0] == 'I'.code.toByte() && header[1] == 'I'.code.toByte() -> ByteOrder.LITTLE_ENDIAN
                header[0] == 'M'.code.toByte() && header[1] == 'M'.code.toByte() -> ByteOrder.BIG_ENDIAN
                else -> throw IllegalArgumentException("Неизвестная сигнатура заголовка TIFF в ${file.name}")
            }
            val hdrBuf = ByteBuffer.wrap(header).order(order)
            val magic = hdrBuf.getShort(2).toInt() and 0xFFFF
            if (magic != 42) {
                throw IllegalArgumentException("Поддерживается классический формат TIFF (42), получен $magic")
            }

            var ifdOffset = (hdrBuf.getInt(4).toLong() and 0xFFFFFFFFL)
            val ifds = ArrayList<TiffIfdInfo>(4)
            var modelPixelScale: DoubleArray? = null
            var modelTiepoint: DoubleArray? = null
            var modelTransform: DoubleArray? = null
            var geoKeys: IntArray? = null

            val visitedOffsets = HashSet<Long>()
            while (ifdOffset in 8L until len && visitedOffsets.add(ifdOffset) && ifds.size < 16) {
                raf.seek(ifdOffset)
                val countBytes = ByteArray(2)
                raf.readFully(countBytes)
                val numEntries = ByteBuffer.wrap(countBytes).order(order).getShort(0).toInt() and 0xFFFF
                if (numEntries <= 0 || numEntries > 512) break

                val tableBytes = ByteArray(numEntries * 12)
                raf.readFully(tableBytes)
                val nextBytes = ByteArray(4)
                raf.readFully(nextBytes)
                val nextIfdOffset = (ByteBuffer.wrap(nextBytes).order(order).getInt(0).toLong() and 0xFFFFFFFFL)

                val tags = HashMap<Int, TiffTagRaw>(numEntries)
                val tb = ByteBuffer.wrap(tableBytes).order(order)
                for (i in 0 until numEntries) {
                    val base = i * 12
                    val tagId = tb.getShort(base).toInt() and 0xFFFF
                    val fieldType = tb.getShort(base + 2).toInt() and 0xFFFF
                    val count = (tb.getInt(base + 4).toLong() and 0xFFFFFFFFL)
                    val inlineOrOffset = ByteArray(4)
                    System.arraycopy(tableBytes, base + 8, inlineOrOffset, 0, 4)
                    tags[tagId] = TiffTagRaw(tagId, fieldType, count, inlineOrOffset)
                }

                val width = readLongArray(raf, order, tags[TAG_IMAGE_WIDTH]).firstOrNull()?.toInt() ?: 0
                val height = readLongArray(raf, order, tags[TAG_IMAGE_LENGTH]).firstOrNull()?.toInt() ?: 0
                if (width > 0 && height > 0) {
                    val bps = readLongArray(raf, order, tags[TAG_BITS_PER_SAMPLE]).firstOrNull()?.toInt() ?: 8
                    val comp = readLongArray(raf, order, tags[TAG_COMPRESSION]).firstOrNull()?.toInt() ?: 1
                    val photo = readLongArray(raf, order, tags[TAG_PHOTOMETRIC]).firstOrNull()?.toInt() ?: 2
                    val spp = readLongArray(raf, order, tags[TAG_SAMPLES_PER_PIXEL]).firstOrNull()?.toInt() ?: 1
                    val rps = readLongArray(raf, order, tags[TAG_ROWS_PER_STRIP]).firstOrNull()?.toInt() ?: height
                    val planar = readLongArray(raf, order, tags[TAG_PLANAR_CONFIG]).firstOrNull()?.toInt() ?: 1

                    val stripOffsets = readLongArray(raf, order, tags[TAG_STRIP_OFFSETS])
                    val stripCounts = readLongArray(raf, order, tags[TAG_STRIP_BYTE_COUNTS])
                    val tileW = readLongArray(raf, order, tags[TAG_TILE_WIDTH]).firstOrNull()?.toInt() ?: 0
                    val tileH = readLongArray(raf, order, tags[TAG_TILE_LENGTH]).firstOrNull()?.toInt() ?: 0
                    val tileOffsets = readLongArray(raf, order, tags[TAG_TILE_OFFSETS])
                    val tileCounts = readLongArray(raf, order, tags[TAG_TILE_BYTE_COUNTS])
                    val jpegTables = readByteArrayTag(raf, order, tags[TAG_JPEG_TABLES])

                    ifds.add(
                        TiffIfdInfo(
                            index = ifds.size,
                            width = width,
                            height = height,
                            compression = comp,
                            samplesPerPixel = spp,
                            bitsPerSample = bps,
                            photometric = photo,
                            planarConfig = planar,
                            rowsPerStrip = rps.coerceAtLeast(1),
                            stripOffsets = stripOffsets,
                            stripByteCounts = stripCounts,
                            tileWidth = tileW,
                            tileLength = tileH,
                            tileOffsets = tileOffsets,
                            tileByteCounts = tileCounts,
                            jpegTables = jpegTables,
                        )
                    )
                }

                if (ifds.size == 1) {
                    modelPixelScale = readDoubleArray(raf, order, tags[TAG_MODEL_PIXEL_SCALE])
                    modelTiepoint = readDoubleArray(raf, order, tags[TAG_MODEL_TIEPOINT])
                    modelTransform = readDoubleArray(raf, order, tags[TAG_MODEL_TRANSFORM])
                    geoKeys = readLongArray(raf, order, tags[TAG_GEO_KEY_DIRECTORY]).map { it.toInt() }.toIntArray()
                }
                ifdOffset = nextIfdOffset
            }

            if (ifds.isEmpty()) {
                throw IllegalArgumentException("В файле TIFF не найдены слои изображения: ${file.name}")
            }

            val main = ifds[0]
            val epsg = extractEpsgFromGeoKeys(geoKeys)
            val affine = extractAffine(modelPixelScale, modelTiepoint, modelTransform)
                ?: readWorldFileAffine(file)

            val crsTransformer = when {
                epsg != null -> CrsTransformer.fromEpsgCode(epsg)
                fallbackCrs != null -> fallbackCrs
                else -> null
            }

            val wgsBounds = if (affine != null) {
                computeWgs84Bounds(main.width, main.height, affine, crsTransformer)
            } else {
                null
            }

            val crsLabel = when {
                epsg != null -> "EPSG:$epsg"
                crsTransformer != null -> crsTransformer.label
                wgsBounds != null -> "WGS 84 (по геопривязке)"
                else -> "Без координатной привязки"
            }

            return GeoTiffInfo(
                file = file,
                width = main.width,
                height = main.height,
                byteOrder = order,
                ifds = ifds,
                epsgCode = epsg,
                crsLabel = crsLabel,
                affine = affine,
                wgs84Bounds = wgsBounds,
                hasGeoreference = wgsBounds != null,
            )
        }
    }

    /**
     * Декодирует обзорное изображение (или фрагмент) в ARGB-массив ограниченного размера [maxTargetDim].
     */
    fun decodeOverviewArgb(
        info: GeoTiffInfo,
        maxTargetDim: Int = 768,
        jpegChunkDecoder: ((ByteArray) -> DecodedRasterArgb?)? = null,
    ): DecodedRasterArgb? {
        if (info.ifds.isEmpty()) return null
        val targetMax = maxTargetDim.coerceIn(64, 1536)

        // Выбираем оптимальный обзорный слой IFD: наименьший слой, чей max(w, h) >= targetMax * 0.75,
        // либо самый крупный обзорный слой.
        val chosen = info.ifds
            .filter { max(it.width, it.height) >= (targetMax * 3) / 4 }
            .minByOrNull { max(it.width, it.height) }
            ?: info.ifds.maxByOrNull { max(it.width, it.height) }
            ?: info.ifds[0]

        val aspect = chosen.width.toDouble() / chosen.height.coerceAtLeast(1).toDouble()
        val outW: Int
        val outH: Int
        if (chosen.width <= targetMax && chosen.height <= targetMax) {
            outW = chosen.width
            outH = chosen.height
        } else if (aspect >= 1.0) {
            outW = targetMax
            outH = (targetMax / aspect).roundToInt().coerceAtLeast(1)
        } else {
            outH = targetMax
            outW = (targetMax * aspect).roundToInt().coerceAtLeast(1)
        }

        RandomAccessFile(info.file, "r").use { raf ->
            return if (chosen.isTiled) {
                decodeTiledIfdSubsampled(raf, chosen, outW, outH, info.byteOrder, jpegChunkDecoder)
            } else {
                decodeStrippedIfdSubsampled(raf, chosen, outW, outH, info.byteOrder, jpegChunkDecoder)
            }
        }
    }

    private fun decodeStrippedIfdSubsampled(
        raf: RandomAccessFile,
        ifd: TiffIfdInfo,
        outW: Int,
        outH: Int,
        order: ByteOrder,
        jpegChunkDecoder: ((ByteArray) -> DecodedRasterArgb?)?,
    ): DecodedRasterArgb? {
        if (ifd.stripOffsets.isEmpty() || ifd.stripByteCounts.isEmpty()) return null
        if (ifd.planarConfig != 1) return null

        val outPixels = IntArray(outW * outH)
        var lastStripIdx = -1
        var lastStripData: ByteArray? = null
        var lastStripJpeg: DecodedRasterArgb? = null

        val bytesPerSample = when (ifd.bitsPerSample) {
            16 -> 2
            else -> 1
        }
        val rowStride = ifd.width * ifd.samplesPerPixel * bytesPerSample

        for (oy in 0 until outH) {
            val srcY = ((oy.toLong() * ifd.height) / outH).toInt().coerceIn(0, ifd.height - 1)
            val stripIdx = (srcY / ifd.rowsPerStrip).coerceIn(0, ifd.stripOffsets.lastIndex)
            val rowInStrip = srcY - stripIdx * ifd.rowsPerStrip

            if (stripIdx != lastStripIdx) {
                lastStripIdx = stripIdx
                lastStripData = null
                lastStripJpeg = null
                val raw = readRawChunk(raf, ifd.stripOffsets[stripIdx], ifd.stripByteCounts[stripIdx]) ?: continue
                if (ifd.compression == 7 && jpegChunkDecoder != null) {
                    lastStripJpeg = jpegChunkDecoder(mergeJpegTables(ifd.jpegTables, raw))
                } else {
                    val rowsThisStrip = min(ifd.rowsPerStrip, ifd.height - stripIdx * ifd.rowsPerStrip)
                    val expectedSize = rowsThisStrip * rowStride
                    lastStripData = decompressChunk(raw, ifd.compression, expectedSize)
                }
            }

            val jpegDecoded = lastStripJpeg
            if (jpegDecoded != null) {
                val jy = rowInStrip.coerceIn(0, jpegDecoded.height - 1)
                for (ox in 0 until outW) {
                    val srcX = ((ox.toLong() * ifd.width) / outW).toInt().coerceIn(0, jpegDecoded.width - 1)
                    outPixels[oy * outW + ox] = jpegDecoded.pixels[jy * jpegDecoded.width + srcX]
                }
                continue
            }

            val rawRowData = lastStripData ?: continue
            val rowStart = rowInStrip * rowStride
            if (rowStart + rowStride > rawRowData.size) continue

            for (ox in 0 until outW) {
                val srcX = ((ox.toLong() * ifd.width) / outW).toInt().coerceIn(0, ifd.width - 1)
                val pixOff = rowStart + srcX * ifd.samplesPerPixel * bytesPerSample
                outPixels[oy * outW + ox] = samplePixelArgb(
                    data = rawRowData,
                    offset = pixOff,
                    samples = ifd.samplesPerPixel,
                    bitsPerSample = ifd.bitsPerSample,
                    photometric = ifd.photometric,
                    order = order,
                )
            }
        }
        return DecodedRasterArgb(outW, outH, outPixels)
    }

    private fun decodeTiledIfdSubsampled(
        raf: RandomAccessFile,
        ifd: TiffIfdInfo,
        outW: Int,
        outH: Int,
        order: ByteOrder,
        jpegChunkDecoder: ((ByteArray) -> DecodedRasterArgb?)?,
    ): DecodedRasterArgb? {
        val tw = ifd.tileWidth
        val th = ifd.tileLength
        if (tw <= 0 || th <= 0 || ifd.tileOffsets.isEmpty()) return null
        if (ifd.planarConfig != 1) return null

        val tilesAcross = ceil(ifd.width.toDouble() / tw.toDouble()).toInt().coerceAtLeast(1)
        val outPixels = IntArray(outW * outH)

        val bytesPerSample = if (ifd.bitsPerSample == 16) 2 else 1
        val tileRowStride = tw * ifd.samplesPerPixel * bytesPerSample
        val expectedTileBytes = th * tileRowStride

        val tileRawCache = LinkedHashMap<Int, ByteArray?>(8, 0.75f, true)
        val tileJpegCache = LinkedHashMap<Int, DecodedRasterArgb?>(8, 0.75f, true)

        for (oy in 0 until outH) {
            val srcY = ((oy.toLong() * ifd.height) / outH).toInt().coerceIn(0, ifd.height - 1)
            val ty = srcY / th
            val inTileY = srcY % th

            for (ox in 0 until outW) {
                val srcX = ((ox.toLong() * ifd.width) / outW).toInt().coerceIn(0, ifd.width - 1)
                val tx = srcX / tw
                val inTileX = srcX % tw
                val tileIdx = ty * tilesAcross + tx
                if (tileIdx !in ifd.tileOffsets.indices || tileIdx !in ifd.tileByteCounts.indices) continue

                if (ifd.compression == 7 && jpegChunkDecoder != null) {
                    val decoded = tileJpegCache.getOrPut(tileIdx) {
                        if (tileJpegCache.size > 16) {
                            val oldest = tileJpegCache.keys.firstOrNull()
                            if (oldest != null) tileJpegCache.remove(oldest)
                        }
                        val raw = readRawChunk(raf, ifd.tileOffsets[tileIdx], ifd.tileByteCounts[tileIdx])
                        raw?.let { jpegChunkDecoder(mergeJpegTables(ifd.jpegTables, it)) }
                    }
                    if (decoded != null && inTileX < decoded.width && inTileY < decoded.height) {
                        outPixels[oy * outW + ox] = decoded.pixels[inTileY * decoded.width + inTileX]
                    }
                } else {
                    val data = tileRawCache.getOrPut(tileIdx) {
                        if (tileRawCache.size > 16) {
                            val oldest = tileRawCache.keys.firstOrNull()
                            if (oldest != null) tileRawCache.remove(oldest)
                        }
                        val raw = readRawChunk(raf, ifd.tileOffsets[tileIdx], ifd.tileByteCounts[tileIdx])
                        raw?.let { decompressChunk(it, ifd.compression, expectedTileBytes) }
                    } ?: continue

                    val pixOff = (inTileY * tileRowStride) + inTileX * ifd.samplesPerPixel * bytesPerSample
                    if (pixOff + ifd.samplesPerPixel * bytesPerSample <= data.size) {
                        outPixels[oy * outW + ox] = samplePixelArgb(
                            data = data,
                            offset = pixOff,
                            samples = ifd.samplesPerPixel,
                            bitsPerSample = ifd.bitsPerSample,
                            photometric = ifd.photometric,
                            order = order,
                        )
                    }
                }
            }
        }
        return DecodedRasterArgb(outW, outH, outPixels)
    }

    private fun samplePixelArgb(
        data: ByteArray,
        offset: Int,
        samples: Int,
        bitsPerSample: Int,
        photometric: Int,
        order: ByteOrder,
    ): Int {
        fun sample8(idx: Int): Int {
            return if (bitsPerSample == 16) {
                val p = offset + idx * 2
                if (order == ByteOrder.LITTLE_ENDIAN) {
                    data[p + 1].toInt() and 0xFF
                } else {
                    data[p].toInt() and 0xFF
                }
            } else {
                data[offset + idx].toInt() and 0xFF
            }
        }

        return when {
            samples >= 4 -> {
                val r = sample8(0)
                val g = sample8(1)
                val b = sample8(2)
                val a = sample8(3)
                (a shl 24) or (r shl 16) or (g shl 8) or b
            }
            samples == 3 -> {
                val r = sample8(0)
                val g = sample8(1)
                val b = sample8(2)
                (0xFF shl 24) or (r shl 16) or (g shl 8) or b
            }
            else -> {
                var v = sample8(0)
                if (photometric == 0) v = 255 - v
                (0xFF shl 24) or (v shl 16) or (v shl 8) or v
            }
        }
    }

    private fun readRawChunk(raf: RandomAccessFile, offset: Long, count: Long): ByteArray? {
        if (offset <= 0L || count <= 0L || count > 64L * 1024L * 1024L) return null
        return runCatching {
            val bytes = ByteArray(count.toInt())
            raf.seek(offset)
            raf.readFully(bytes)
            bytes
        }.getOrNull()
    }

    internal fun decompressChunk(raw: ByteArray, compression: Int, expectedSize: Int): ByteArray? {
        return when (compression) {
            1 -> raw
            8, 32946 -> inflateZlib(raw, expectedSize)
            32773 -> decodePackBits(raw, expectedSize)
            else -> null
        }
    }

    private fun inflateZlib(input: ByteArray, expectedSize: Int): ByteArray? {
        val inflater = Inflater()
        return try {
            inflater.setInput(input)
            val out = ByteArrayOutputStream(expectedSize.coerceAtLeast(input.size * 2))
            val buf = ByteArray(8_192)
            while (!inflater.finished()) {
                val n = inflater.inflate(buf)
                if (n > 0) {
                    out.write(buf, 0, n)
                } else if (inflater.needsInput() || inflater.needsDictionary()) {
                    break
                }
            }
            out.toByteArray()
        } catch (_: Throwable) {
            null
        } finally {
            inflater.end()
        }
    }

    private fun decodePackBits(input: ByteArray, expectedSize: Int): ByteArray {
        val out = ByteArrayOutputStream(expectedSize.coerceAtLeast(input.size))
        var i = 0
        while (i < input.size) {
            val n = input[i++].toInt() // signed byte -128..127
            when {
                n >= 0 -> {
                    val count = n + 1
                    val avail = min(count, input.size - i)
                    out.write(input, i, avail)
                    i += avail
                }
                n != -128 -> {
                    val count = 1 - n
                    if (i < input.size) {
                        val b = input[i++].toInt() and 0xFF
                        repeat(count) { out.write(b) }
                    }
                }
            }
        }
        return out.toByteArray()
    }

    private fun mergeJpegTables(tables: ByteArray?, chunk: ByteArray): ByteArray {
        if (tables == null || tables.size < 4 || chunk.size < 2) return chunk
        // Стандарт TIFF JPEG: tables = SOI .. tables .. EOI(FF D9); chunk начинается с SOI(FF D8)
        val tableEnd = if (tables[tables.size - 2] == 0xFF.toByte() && tables[tables.size - 1] == 0xD9.toByte()) {
            tables.size - 2
        } else {
            tables.size
        }
        val chunkStart = if (chunk[0] == 0xFF.toByte() && chunk[1] == 0xD8.toByte()) 2 else 0
        val out = ByteArray(tableEnd + (chunk.size - chunkStart))
        System.arraycopy(tables, 0, out, 0, tableEnd)
        System.arraycopy(chunk, chunkStart, out, tableEnd, chunk.size - chunkStart)
        return out
    }

    internal fun extractEpsgFromGeoKeys(keys: IntArray?): Int? {
        if (keys == null || keys.size < 4) return null
        val numKeys = keys[3]
        var geographic: Int? = null
        var projected: Int? = null
        var idx = 4
        var parsed = 0
        while (parsed < numKeys && idx + 3 < keys.size) {
            val keyId = keys[idx]
            val tiffTagLocation = keys[idx + 1]
            val valueOrOffset = keys[idx + 3]
            if (tiffTagLocation == 0 && valueOrOffset > 0 && valueOrOffset != 32767) {
                when (keyId) {
                    GEOKEY_PROJECTED_CS_TYPE -> projected = valueOrOffset
                    GEOKEY_GEOGRAPHIC_TYPE -> geographic = valueOrOffset
                }
            }
            idx += 4
            parsed++
        }
        return projected ?: geographic
    }

    private fun extractAffine(
        pixelScale: DoubleArray?,
        tiepoint: DoubleArray?,
        transformMatrix: DoubleArray?,
    ): GeoTiffAffine? {
        if (pixelScale != null && pixelScale.size >= 2 && tiepoint != null && tiepoint.size >= 6) {
            val sx = pixelScale[0]
            val sy = pixelScale[1]
            if (sx > 0.0 && sy > 0.0) {
                val i = tiepoint[0]
                val j = tiepoint[1]
                val mx = tiepoint[3]
                val my = tiepoint[4]
                val originX = mx - i * sx
                val originY = my + j * sy
                return GeoTiffAffine(
                    originX = originX,
                    originY = originY,
                    pixelScaleX = sx,
                    pixelScaleY = -sy,
                )
            }
        }
        if (transformMatrix != null && transformMatrix.size >= 8) {
            val a = transformMatrix[0]
            val b = transformMatrix[1]
            val c = transformMatrix[3]
            val d = transformMatrix[4]
            val e = transformMatrix[5]
            val f = transformMatrix[7]
            if (a != 0.0 || e != 0.0) {
                return GeoTiffAffine(
                    originX = c,
                    originY = f,
                    pixelScaleX = a,
                    pixelScaleY = e,
                    rotX = b,
                    rotY = d,
                )
            }
        }
        return null
    }

    private fun readWorldFileAffine(tiffFile: File): GeoTiffAffine? {
        val parent = tiffFile.parentFile ?: return null
        val stem = tiffFile.nameWithoutExtension
        val candidates = listOf(
            File(parent, "$stem.tfw"),
            File(parent, "$stem.tifw"),
            File(parent, "$stem.wld"),
            File(parent, "$stem.TFW"),
            File(parent, "$stem.WLD"),
        )
        val wf = candidates.firstOrNull { it.isFile && it.length() > 0L } ?: return null
        val nums = runCatching {
            wf.readLines()
                .map { it.trim().replace(',', '.') }
                .filter { it.isNotEmpty() }
                .mapNotNull { it.toDoubleOrNull() }
        }.getOrNull() ?: return null
        if (nums.size < 6) return null
        val a = nums[0]
        val d = nums[1]
        val b = nums[2]
        val e = nums[3]
        val c = nums[4] - 0.5 * a - 0.5 * b
        val f = nums[5] - 0.5 * d - 0.5 * e
        return GeoTiffAffine(
            originX = c,
            originY = f,
            pixelScaleX = a,
            pixelScaleY = e,
            rotX = b,
            rotY = d,
        )
    }

    private fun computeWgs84Bounds(
        width: Int,
        height: Int,
        affine: GeoTiffAffine,
        crs: CrsTransformer?,
    ): GeoBounds? {
        val cornersModel = listOf(
            affine.pixelToModel(0.0, 0.0),
            affine.pixelToModel(width.toDouble(), 0.0),
            affine.pixelToModel(width.toDouble(), height.toDouble()),
            affine.pixelToModel(0.0, height.toDouble()),
        )

        val looksLikeDegrees = cornersModel.all { (mx, my) ->
            mx in -180.0..180.0 && my in -90.0..90.0 && (mx != 0.0 || my != 0.0)
        }

        val pts = cornersModel.mapNotNull { (mx, my) ->
            when {
                crs != null -> crs.toWgs84(mx, my)
                looksLikeDegrees -> com.vision.field.data.crs.Wgs84Point(lat = my, lon = mx).takeIf { it.isValid() }
                else -> null
            }
        }
        if (pts.size < 4) return null

        val minLat = pts.minOf { it.lat }.coerceIn(-WebMercator.MAX_LAT, WebMercator.MAX_LAT)
        val maxLat = pts.maxOf { it.lat }.coerceIn(-WebMercator.MAX_LAT, WebMercator.MAX_LAT)
        val minLon = pts.minOf { it.lon }.coerceIn(-180.0, 180.0)
        val maxLon = pts.maxOf { it.lon }.coerceIn(-180.0, 180.0)
        if (!minLat.isFinite() || !maxLat.isFinite() || minLat >= maxLat || minLon >= maxLon) return null
        return GeoBounds(minLat = minLat, maxLat = maxLat, minLon = minLon, maxLon = maxLon)
    }

    private fun readLongArray(raf: RandomAccessFile, order: ByteOrder, tag: TiffTagRaw?): LongArray {
        if (tag == null || tag.count <= 0L) return LongArray(0)
        val elemSize = tiffTypeSize(tag.fieldType)
        if (elemSize <= 0) return LongArray(0)
        val count = tag.count.toInt().coerceAtMost(100_000)
        val totalBytes = count * elemSize
        val raw = if (totalBytes <= 4) {
            tag.inlineOrOffset
        } else {
            val offset = (ByteBuffer.wrap(tag.inlineOrOffset).order(order).getInt(0).toLong() and 0xFFFFFFFFL)
            if (offset <= 0L || offset + totalBytes > raf.length()) return LongArray(0)
            ByteArray(totalBytes).also {
                raf.seek(offset)
                raf.readFully(it)
            }
        }
        val buf = ByteBuffer.wrap(raw).order(order)
        val out = LongArray(count)
        for (i in 0 until count) {
            val off = i * elemSize
            out[i] = when (tag.fieldType) {
                1, 7 -> buf.get(off).toLong() and 0xFFL
                3 -> buf.getShort(off).toLong() and 0xFFFFL
                4, 13 -> buf.getInt(off).toLong() and 0xFFFFFFFFL
                8 -> buf.getShort(off).toLong()
                9 -> buf.getInt(off).toLong()
                else -> 0L
            }
        }
        return out
    }

    private fun readDoubleArray(raf: RandomAccessFile, order: ByteOrder, tag: TiffTagRaw?): DoubleArray? {
        if (tag == null || tag.count <= 0L) return null
        val elemSize = tiffTypeSize(tag.fieldType)
        if (elemSize <= 0) return null
        val count = tag.count.toInt().coerceAtMost(4_096)
        val totalBytes = count * elemSize
        val raw = if (totalBytes <= 4) {
            tag.inlineOrOffset
        } else {
            val offset = (ByteBuffer.wrap(tag.inlineOrOffset).order(order).getInt(0).toLong() and 0xFFFFFFFFL)
            if (offset <= 0L || offset + totalBytes > raf.length()) return null
            ByteArray(totalBytes).also {
                raf.seek(offset)
                raf.readFully(it)
            }
        }
        val buf = ByteBuffer.wrap(raw).order(order)
        val out = DoubleArray(count)
        for (i in 0 until count) {
            val off = i * elemSize
            out[i] = when (tag.fieldType) {
                11 -> buf.getFloat(off).toDouble()
                12 -> buf.getDouble(off)
                5 -> {
                    val num = (buf.getInt(off).toLong() and 0xFFFFFFFFL).toDouble()
                    val den = (buf.getInt(off + 4).toLong() and 0xFFFFFFFFL).toDouble()
                    if (den == 0.0) 0.0 else num / den
                }
                else -> 0.0
            }
        }
        return out
    }

    private fun readByteArrayTag(raf: RandomAccessFile, order: ByteOrder, tag: TiffTagRaw?): ByteArray? {
        if (tag == null || tag.count <= 0L || tag.count > 2L * 1024L * 1024L) return null
        val count = tag.count.toInt()
        if (count <= 4) return tag.inlineOrOffset.copyOf(count)
        val offset = (ByteBuffer.wrap(tag.inlineOrOffset).order(order).getInt(0).toLong() and 0xFFFFFFFFL)
        if (offset <= 0L || offset + count > raf.length()) return null
        return ByteArray(count).also {
            raf.seek(offset)
            raf.readFully(it)
        }
    }

    private fun tiffTypeSize(fieldType: Int): Int = when (fieldType) {
        1, 2, 6, 7 -> 1
        3, 8 -> 2
        4, 9, 11, 13 -> 4
        5, 10, 12 -> 8
        else -> 0
    }

    private data class TiffTagRaw(
        val tagId: Int,
        val fieldType: Int,
        val count: Long,
        val inlineOrOffset: ByteArray,
    )
}
