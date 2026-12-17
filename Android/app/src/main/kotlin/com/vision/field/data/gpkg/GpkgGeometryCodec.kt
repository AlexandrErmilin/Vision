package com.vision.field.data.gpkg

import com.vision.field.core.model.GpkgGeometry
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Кодек бинарного формата геометрии OGC GeoPackage ("GP" + конверт + стандартный WKB)
 * и реализация функций ST_IsEmpty / ST_MinX / ST_MaxX / ST_MinY / ST_MaxY для триггеров R-Tree.
 */
object GpkgGeometryCodec {

    private const val WKB_POINT = 1
    private const val WKB_LINESTRING = 2
    private const val WKB_POLYGON = 3
    private const val WKB_MULTIPOINT = 4
    private const val WKB_MULTILINESTRING = 5
    private const val WKB_MULTIPOLYGON = 6
    private const val WKB_GEOMETRYCOLLECTION = 7

    fun decode(rawBlob: ByteArray?): GpkgGeometry? {
        if (rawBlob == null || rawBlob.size < 8) return null
        if (rawBlob[0] != 'G'.code.toByte() || rawBlob[1] != 'P'.code.toByte()) {
            // Иногда встречается чистый WKB без заголовка GP
            val bounds = extractWkbBounds(rawBlob, 0)
            return if (bounds != null) {
                GpkgGeometry(
                    rawBlob = rawBlob,
                    srsId = 0,
                    x = (bounds.minX + bounds.maxX) / 2.0,
                    y = (bounds.minY + bounds.maxY) / 2.0,
                    z = bounds.z,
                    minX = bounds.minX,
                    maxX = bounds.maxX,
                    minY = bounds.minY,
                    maxY = bounds.maxY,
                    isEmpty = false,
                )
            } else {
                null
            }
        }

        val flags = rawBlob[3].toInt() and 0xFF
        val headerOrder = if ((flags and 0x01) == 1) ByteOrder.LITTLE_ENDIAN else ByteOrder.BIG_ENDIAN
        val envelopeIndicator = (flags shr 1) and 0x07
        val isEmpty = ((flags shr 4) and 0x01) == 1

        val bb = ByteBuffer.wrap(rawBlob).order(headerOrder)
        val srsId = bb.getInt(4)

        val envelopeCount = when (envelopeIndicator) {
            0 -> 0
            1 -> 4 // minX, maxX, minY, maxY
            2 -> 6 // + minZ, maxZ
            3 -> 6 // + minM, maxM
            4 -> 8 // + minZ, maxZ, minM, maxM
            else -> return null
        }

        val wkbOffset = 8 + envelopeCount * 8
        var minX: Double? = null
        var maxX: Double? = null
        var minY: Double? = null
        var maxY: Double? = null
        var zVal: Double? = null

        if (envelopeCount >= 4 && rawBlob.size >= 8 + 32) {
            minX = bb.getDouble(8)
            maxX = bb.getDouble(16)
            minY = bb.getDouble(24)
            maxY = bb.getDouble(32)
            if ((envelopeIndicator == 2 || envelopeIndicator == 4) && rawBlob.size >= 8 + 48) {
                val minZ = bb.getDouble(40)
                val maxZ = bb.getDouble(48)
                zVal = if (minZ.isFinite() && maxZ.isFinite()) (minZ + maxZ) / 2.0 else null
            }
        }

        val wkbBounds = if (!isEmpty && wkbOffset < rawBlob.size) {
            extractWkbBounds(rawBlob, wkbOffset)
        } else {
            null
        }

        if (wkbBounds != null) {
            if (minX == null) minX = wkbBounds.minX
            if (maxX == null) maxX = wkbBounds.maxX
            if (minY == null) minY = wkbBounds.minY
            if (maxY == null) maxY = wkbBounds.maxY
            if (zVal == null) zVal = wkbBounds.z
        }

        val cx = if (minX != null && maxX != null && minX.isFinite() && maxX.isFinite()) {
            (minX + maxX) / 2.0
        } else {
            null
        }
        val cy = if (minY != null && maxY != null && minY.isFinite() && maxY.isFinite()) {
            (minY + maxY) / 2.0
        } else {
            null
        }

        return GpkgGeometry(
            rawBlob = rawBlob,
            srsId = srsId,
            x = cx,
            y = cy,
            z = zVal,
            minX = minX,
            maxX = maxX,
            minY = minY,
            maxY = maxY,
            isEmpty = isEmpty || (cx == null || cy == null),
        )
    }

    /**
     * Кодирует 2D точку в стандартный заголовок GeoPackage + WKB Point (Little Endian, без конверта).
     */
    fun encodePoint(x: Double, y: Double, srsId: Int = 4326): ByteArray {
        val bb = ByteBuffer.allocate(8 + 21).order(ByteOrder.LITTLE_ENDIAN)
        bb.put('G'.code.toByte())
        bb.put('P'.code.toByte())
        bb.put(0.toByte()) // version
        bb.put(1.toByte()) // flags: little-endian, envelope=none
        bb.putInt(srsId)
        bb.put(1.toByte()) // WKB little-endian
        bb.putInt(WKB_POINT)
        bb.putDouble(x)
        bb.putDouble(y)
        return bb.array()
    }

    fun stIsEmpty(blob: ByteArray?): Int {
        val decoded = decode(blob) ?: return 1
        return if (decoded.isEmpty) 1 else 0
    }

    fun stMinX(blob: ByteArray?): Double? = decode(blob)?.minX
    fun stMaxX(blob: ByteArray?): Double? = decode(blob)?.maxX
    fun stMinY(blob: ByteArray?): Double? = decode(blob)?.minY
    fun stMaxY(blob: ByteArray?): Double? = decode(blob)?.maxY

    private data class WkbBounds(
        val minX: Double,
        val maxX: Double,
        val minY: Double,
        val maxY: Double,
        val z: Double?,
    )

    private fun extractWkbBounds(data: ByteArray, startOffset: Int): WkbBounds? {
        val cursor = intArrayOf(startOffset)
        return readWkbGeometryBounds(data, cursor)
    }

    private fun readWkbGeometryBounds(data: ByteArray, cursor: IntArray): WkbBounds? {
        val off = cursor[0]
        if (off + 5 > data.size) return null

        val order = if (data[off].toInt() == 1) ByteOrder.LITTLE_ENDIAN else ByteOrder.BIG_ENDIAN
        val bb = ByteBuffer.wrap(data).order(order)
        val rawType = bb.getInt(off + 1)
        cursor[0] = off + 5

        // Обработка ISO WKB (+1000/+2000/+3000) и EWKB флагов
        val hasEwkbZ = (rawType and 0x80000000.toInt()) != 0
        val hasEwkbM = (rawType and 0x40000000) != 0
        val hasEwkbSrid = (rawType and 0x20000000) != 0
        val maskedType = rawType and 0x0FFFFFFF

        val baseType = maskedType % 1000
        val isoDim = maskedType / 1000
        val hasZ = hasEwkbZ || isoDim == 1 || isoDim == 3
        val hasM = hasEwkbM || isoDim == 2 || isoDim == 3

        if (hasEwkbSrid) {
            if (cursor[0] + 4 > data.size) return null
            cursor[0] += 4
        }

        val coordStride = 16 + (if (hasZ) 8 else 0) + (if (hasM) 8 else 0)
        var minX = Double.POSITIVE_INFINITY
        var maxX = Double.NEGATIVE_INFINITY
        var minY = Double.POSITIVE_INFINITY
        var maxY = Double.NEGATIVE_INFINITY
        var firstZ: Double? = null

        fun readPointIntoBounds(): Boolean {
            val p = cursor[0]
            if (p + coordStride > data.size) return false
            val px = bb.getDouble(p)
            val py = bb.getDouble(p + 8)
            val pz = if (hasZ) bb.getDouble(p + 16) else null
            cursor[0] = p + coordStride
            if (px.isFinite() && py.isFinite()) {
                if (px < minX) minX = px
                if (px > maxX) maxX = px
                if (py < minY) minY = py
                if (py > maxY) maxY = py
                if (firstZ == null && pz != null && pz.isFinite()) firstZ = pz
            }
            return true
        }

        fun readRingOrLinePoints(): Boolean {
            val p = cursor[0]
            if (p + 4 > data.size) return false
            val count = bb.getInt(p)
            cursor[0] = p + 4
            if (count < 0 || count > 500_000) return false
            for (i in 0 until count) {
                if (!readPointIntoBounds()) return false
            }
            return true
        }

        when (baseType) {
            WKB_POINT -> if (!readPointIntoBounds()) return null
            WKB_LINESTRING -> if (!readRingOrLinePoints()) return null
            WKB_POLYGON -> {
                val p = cursor[0]
                if (p + 4 > data.size) return null
                val ringCount = bb.getInt(p)
                cursor[0] = p + 4
                for (r in 0 until ringCount) {
                    if (!readRingOrLinePoints()) return null
                }
            }
            WKB_MULTIPOINT, WKB_MULTILINESTRING, WKB_MULTIPOLYGON, WKB_GEOMETRYCOLLECTION -> {
                val p = cursor[0]
                if (p + 4 > data.size) return null
                val geomCount = bb.getInt(p)
                cursor[0] = p + 4
                for (g in 0 until geomCount) {
                    val sub = readWkbGeometryBounds(data, cursor) ?: continue
                    if (sub.minX < minX) minX = sub.minX
                    if (sub.maxX > maxX) maxX = sub.maxX
                    if (sub.minY < minY) minY = sub.minY
                    if (sub.maxY > maxY) maxY = sub.maxY
                    if (firstZ == null && sub.z != null) firstZ = sub.z
                }
            }
            else -> return null
        }

        if (!minX.isFinite() || !maxX.isFinite() || !minY.isFinite() || !maxY.isFinite()) {
            return null
        }
        return WkbBounds(minX, maxX, minY, maxY, firstZ)
    }
}
