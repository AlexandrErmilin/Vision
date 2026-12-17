package com.vision.field.data.map

import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.Wgs84Point
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WebMercatorTest {

    @Test
    fun roundTripNormCoordinatesAndTilesForStPetersburg() {
        val lat = 60.0145
        val lon = 30.2412
        val nx = WebMercator.lonToNormX(lon)
        val ny = WebMercator.latToNormY(lat)

        assertEquals(lon, WebMercator.normXToLon(nx), 1e-6)
        assertEquals(lat, WebMercator.normYToLat(ny), 1e-6)

        val z = 16
        val tx = WebMercator.lonToTileX(lon, z)
        val ty = WebMercator.latToTileY(lat, z)
        val tileBounds = WebMercator.tileToBounds(z, tx, ty)
        assertTrue(lat in tileBounds.minLat..tileBounds.maxLat)
        assertTrue(lon in tileBounds.minLon..tileBounds.maxLon)
    }

    @Test
    fun bearingAndCardinalDirectionsAreAccurate() {
        val origin = Wgs84Point(lat = 60.000, lon = 30.000)
        val north = Wgs84Point(lat = 60.010, lon = 30.000)
        val east = Wgs84Point(lat = 60.000, lon = 30.020)
        val south = Wgs84Point(lat = 59.990, lon = 30.000)
        val west = Wgs84Point(lat = 60.000, lon = 29.980)

        assertEquals(0.0, WebMercator.bearingDegrees(origin, north), 0.5)
        assertEquals("С", WebMercator.azimuthToCardinalRu(WebMercator.bearingDegrees(origin, north)))

        assertEquals(90.0, WebMercator.bearingDegrees(origin, east), 0.5)
        assertEquals("В", WebMercator.azimuthToCardinalRu(WebMercator.bearingDegrees(origin, east)))

        assertEquals(180.0, WebMercator.bearingDegrees(origin, south), 0.5)
        assertEquals("Ю", WebMercator.azimuthToCardinalRu(WebMercator.bearingDegrees(origin, south)))

        assertEquals(270.0, WebMercator.bearingDegrees(origin, west), 0.5)
        assertEquals("З", WebMercator.azimuthToCardinalRu(WebMercator.bearingDegrees(origin, west)))
    }

    @Test
    fun scaleBarAndExpandBoundsBehaveReasonably() {
        val bar = WebMercator.computeScaleBar(lat = 60.0, zoom = 17.0, maxBarPx = 180f)
        assertTrue(bar.widthPx in 16f..180f)
        assertTrue(bar.labelRu.endsWith("м") || bar.labelRu.endsWith("км"))

        val bounds = GeoBounds(minLat = 60.0, maxLat = 60.001, minLon = 30.2, maxLon = 30.201)
        val expanded = WebMercator.expandBoundsMeters(bounds, 500.0)
        assertTrue(expanded.minLat < bounds.minLat)
        assertTrue(expanded.maxLat > bounds.maxLat)
        assertTrue(expanded.minLon < bounds.minLon)
        assertTrue(expanded.maxLon > bounds.maxLon)
    }
}
