package com.vision.field.data.map

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.Deflater

class GeoTiffReaderTest {

    @Rule
    @JvmField
    val tmpDir = TemporaryFolder()

    @Test
    fun inspectsGeoTiffEpsg32636AndDecodesDeflateOverview() {
        val tif = tmpDir.newFile("ortho_utm36n.tif")
        val width = 8
        val height = 8
        val rawPixels = ByteArray(width * height * 3)
        for (y in 0 until height) {
            for (x in 0 until width) {
                val p = (y * width + x) * 3
                rawPixels[p] = (x * 30).toByte()
                rawPixels[p + 1] = (y * 30).toByte()
                rawPixels[p + 2] = 200.toByte()
            }
        }

        // Сжимаем полосу алгоритмом Deflate (compression = 8)
        val compOut = ByteArrayOutputStream()
        val deflater = Deflater()
        deflater.setInput(rawPixels)
        deflater.finish()
        val buf = ByteArray(1024)
        while (!deflater.finished()) {
            val n = deflater.deflate(buf)
            compOut.write(buf, 0, n)
        }
        deflater.end()
        val compressedStrip = compOut.toByteArray()

        // Координаты EPSG:32636 (UTM 36N) в Санкт-Петербурге (~60.01 N, 30.24 E)
        writeSyntheticGeoTiff(
            outFile = tif,
            width = width,
            height = height,
            compression = 8,
            stripData = compressedStrip,
            epsgProjected = 32636,
            originEasting = 346_200.0,
            originNorthing = 6_656_200.0,
            pixelScaleM = 1.0,
        )

        val info = GeoTiffReader.inspect(tif)
        assertEquals(8, info.width)
        assertEquals(8, info.height)
        assertEquals(32636, info.epsgCode)
        assertTrue(info.hasGeoreference)
        assertNotNull(info.wgs84Bounds)
        val b = info.wgs84Bounds!!
        assertTrue("Ожидалась широта около 60.0, получено ${b.centerLat}", b.centerLat in 59.9..60.1)
        assertTrue("Ожидалась долгота около 30.24, получено ${b.centerLon}", b.centerLon in 30.1..30.4)

        val decoded = GeoTiffReader.decodeOverviewArgb(info, maxTargetDim = 64)
        assertNotNull(decoded)
        assertEquals(8, decoded!!.width)
        assertEquals(8, decoded.height)
        val lastPixel = decoded.pixels[7 * 8 + 7]
        assertEquals(210, (lastPixel ushr 16) and 0xFF)
        assertEquals(210, (lastPixel ushr 8) and 0xFF)
        assertEquals(200, lastPixel and 0xFF)
    }

    @Test
    fun fallsBackToTfwWorldFileWhenGeoTagsAbsent() {
        val tif = tmpDir.newFile("world_only.tif")
        val tfw = File(tif.parentFile, "world_only.tfw")
        val width = 4
        val height = 4
        val rawPixels = ByteArray(width * height * 3) { 120.toByte() }

        writeSyntheticGeoTiff(
            outFile = tif,
            width = width,
            height = height,
            compression = 1,
            stripData = rawPixels,
            epsgProjected = null,
            originEasting = 0.0,
            originNorthing = 0.0,
            pixelScaleM = 0.0,
        )
        // Задаём географические градусы WGS84 через .tfw
        tfw.writeText("0.0001\n0.0\n0.0\n-0.0001\n30.2400\n60.0150\n")

        val info = GeoTiffReader.inspect(tif)
        assertTrue(info.hasGeoreference)
        val b = info.wgs84Bounds!!
        assertEquals(60.01485, b.centerLat, 0.001)
        assertEquals(30.24015, b.centerLon, 0.001)

        val decoded = GeoTiffReader.decodeOverviewArgb(info, maxTargetDim = 64)
        assertNotNull(decoded)
        assertEquals(4, decoded!!.width)
    }

    private fun writeSyntheticGeoTiff(
        outFile: File,
        width: Int,
        height: Int,
        compression: Int,
        stripData: ByteArray,
        epsgProjected: Int?,
        originEasting: Double,
        originNorthing: Double,
        pixelScaleM: Double,
    ) {
        val entriesCount = if (epsgProjected != null) 12 else 9
        val headerSize = 8
        val ifdSize = 2 + entriesCount * 12 + 4
        var cursor = headerSize + ifdSize

        val bpsOffset = cursor
        cursor += 6 // 3 short = 6 байт

        var scaleOffset = 0
        var tieOffset = 0
        var geoKeysOffset = 0
        if (epsgProjected != null) {
            scaleOffset = cursor
            cursor += 24 // 3 doubles
            tieOffset = cursor
            cursor += 48 // 6 doubles
            geoKeysOffset = cursor
            cursor += 16 // 8 shorts
        }

        val stripOffset = cursor
        cursor += stripData.size

        val bytes = ByteArray(cursor)
        val buf = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)

        // Заголовок II + 42 + IFD offset = 8
        buf.put('I'.code.toByte())
        buf.put('I'.code.toByte())
        buf.putShort(42)
        buf.putInt(8)

        // IFD
        buf.putShort(entriesCount.toShort())

        fun writeTag(tag: Int, type: Int, count: Int, valOrOffset: Int) {
            buf.putShort(tag.toShort())
            buf.putShort(type.toShort())
            buf.putInt(count)
            buf.putInt(valOrOffset)
        }

        // Теги строго по возрастанию идентификаторов (требование спецификации TIFF)
        writeTag(256, 4, 1, width)
        writeTag(257, 4, 1, height)
        writeTag(258, 3, 3, bpsOffset)
        writeTag(259, 3, 1, compression)
        writeTag(262, 3, 1, 2) // RGB
        writeTag(273, 4, 1, stripOffset)
        writeTag(277, 3, 1, 3) // SamplesPerPixel = 3
        writeTag(278, 4, 1, height) // RowsPerStrip
        writeTag(279, 4, 1, stripData.size)

        if (epsgProjected != null) {
            writeTag(33550, 12, 3, scaleOffset)
            writeTag(33922, 12, 6, tieOffset)
            writeTag(34735, 3, 8, geoKeysOffset)
        }

        buf.putInt(0) // next IFD = 0

        // BitsPerSample [8, 8, 8]
        buf.position(bpsOffset)
        buf.putShort(8)
        buf.putShort(8)
        buf.putShort(8)

        if (epsgProjected != null) {
            buf.position(scaleOffset)
            buf.putDouble(pixelScaleM)
            buf.putDouble(pixelScaleM)
            buf.putDouble(0.0)

            buf.position(tieOffset)
            buf.putDouble(0.0)
            buf.putDouble(0.0)
            buf.putDouble(0.0)
            buf.putDouble(originEasting)
            buf.putDouble(originNorthing)
            buf.putDouble(0.0)

            buf.position(geoKeysOffset)
            // Header: [1, 1, 0, 1] + Key [3072, 0, 1, epsgProjected]
            buf.putShort(1)
            buf.putShort(1)
            buf.putShort(0)
            buf.putShort(1)
            buf.putShort(3072)
            buf.putShort(0)
            buf.putShort(1)
            buf.putShort(epsgProjected.toShort())
        }

        buf.position(stripOffset)
        buf.put(stripData)

        outFile.writeBytes(bytes)
    }
}
