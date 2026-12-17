package com.vision.field.data.map

import com.vision.field.core.model.VisionObjectClass
import com.vision.field.data.crs.Wgs84Point
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class NearestObjectFinderTest {

    private fun marker(id: Long, lat: Double, lon: Double, isUnfilled: Boolean): IndexedMarker {
        return IndexedMarker(
            rowId = id,
            lat = lat,
            lon = lon,
            normX = WebMercator.lonToNormX(lon),
            normY = WebMercator.latToNormY(lat),
            fileName = "t_$id.las",
            shortLabel = "t_$id",
            species = if (isUnfilled) "" else "Сосна",
            diamCm = if (isUnfilled) 0.0 else 20.0,
            status = "Хорошее",
            objectClass = VisionObjectClass.TREE,
            isUnfilled = isUnfilled,
            statusColorArgb = 0xFF2E7D32,
            classColorArgb = 0xFF52B788,
        )
    }

    @Test
    fun findsNearestOverallAndNearestUnfilled() {
        val origin = Wgs84Point(lat = 60.0000, lon = 30.2000)
        val markers = listOf(
            marker(1L, lat = 60.0001, lon = 30.2000, isUnfilled = false), // ~11 м север
            marker(2L, lat = 60.0003, lon = 30.2003, isUnfilled = true),  // ~37 м СВ
            marker(3L, lat = 60.0020, lon = 30.2000, isUnfilled = true),  // ~222 м север
        )

        val anyMatch = NearestObjectFinder.findNearest(origin, markers, onlyUnfilled = false)
        assertNotNull(anyMatch)
        assertEquals(1L, anyMatch?.marker?.rowId)
        assertEquals("С", anyMatch?.cardinalRu)

        val unfilledMatch = NearestObjectFinder.findNearest(origin, markers, onlyUnfilled = true)
        assertNotNull(unfilledMatch)
        assertEquals(2L, unfilledMatch?.marker?.rowId)
        assertEquals("СВ", unfilledMatch?.cardinalRu)

        assertNull(NearestObjectFinder.findNearest(origin, listOf(markers[0]), onlyUnfilled = true))
    }
}
