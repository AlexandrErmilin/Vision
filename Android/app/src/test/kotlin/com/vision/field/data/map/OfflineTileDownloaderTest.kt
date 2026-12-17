package com.vision.field.data.map

import com.vision.field.data.crs.GeoBounds
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OfflineTileDownloaderTest {

    @Test
    fun estimateAndEnumerateMatchBoundsAndZoomRange() {
        val bounds = GeoBounds(
            minLat = 60.010,
            maxLat = 60.015,
            minLon = 30.240,
            maxLon = 30.250,
        )
        val estimate = OfflineTileDownloader.estimateTiles(
            bounds = bounds,
            layer = MapBaseLayer.OSM,
            minZoom = 14,
            maxZoom = 16,
        )
        val enumerated = OfflineTileDownloader.enumerateTiles(bounds, 14, 16)
        assertEquals(estimate.tileCount, enumerated.size.toLong())
        assertTrue(estimate.tileCount in 4L..30L)
        assertFalse(estimate.exceedsCap)
        assertTrue(estimate.estimatedMb > 0.0)
    }
}
