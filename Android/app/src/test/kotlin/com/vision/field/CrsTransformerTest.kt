package com.vision.field.data.crs

import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CrsTransformerTest {

    private fun assertSubCentimeterMatch(
        label: String,
        transformer: CrsTransformer,
        x: Double,
        y: Double,
        expectedLat: Double,
        expectedLon: Double,
        maxMeters: Double = 0.01,
    ) {
        val actual = transformer.toWgs84(x, y)
        assertNotNull("$label returned null point", actual)
        val distMeters = CrsTransformer.haversineDistanceMeters(
            actual!!,
            Wgs84Point(expectedLat, expectedLon),
        )
        assertTrue(
            "$label error was ${"%.5f".format(distMeters)} m (expected < $maxMeters m); got $actual vs ($expectedLat, $expectedLon)",
            distMeters < maxMeters,
        )

        // Обратное преобразование (WGS84 -> исходная СК) также должно сходиться < 1 мм
        val inv = transformer.fromWgs84(actual.lat, actual.lon)
        assertNotNull(inv)
        val dx = kotlin.math.abs(inv!!.first - x)
        val dy = kotlin.math.abs(inv.second - y)
        assertTrue("$label inverse error dx=$dx, dy=$dy", dx < 0.01 && dy < 0.01)
    }

    @Test
    fun matchesPyprojWithinSubCentimeterAccuracy() {
        // Эталонные координаты вычислены напрямую через pyproj в процессе планирования
        assertSubCentimeterMatch(
            label = "EPSG:3857",
            transformer = CrsTransformer.fromPreset(CrsCatalog.findById("web_mercator")!!),
            x = 3374740.25,
            y = 8386200.5,
            expectedLat = 59.9391398738,
            expectedLon = 30.3158074651,
        )

        assertSubCentimeterMatch(
            label = "EPSG:32636",
            transformer = CrsTransformer.fromPreset(CrsCatalog.findById("utm_36n")!!),
            x = 350000.0,
            y = 6648000.0,
            expectedLat = 59.9420468623,
            expectedLon = 30.3149566373,
        )

        assertSubCentimeterMatch(
            label = "EPSG:32637",
            transformer = CrsTransformer.fromPreset(CrsCatalog.findById("utm_37n")!!),
            x = 413500.0,
            y = 6179500.0,
            expectedLat = 55.7534513973,
            expectedLon = 37.6217787736,
        )

        assertSubCentimeterMatch(
            label = "МСК-78",
            transformer = CrsTransformer.fromPreset(CrsCatalog.findById("msk_78")!!),
            x = 113500.0,
            y = 95200.0,
            expectedLat = 59.9441386291,
            expectedLon = 30.3118682827,
        )
    }

    @Test
    fun resolvesPulkovo42EpsgAndCustomProj4FromWkt() {
        val wkt28406Explicit = """
            PROJCS["Pulkovo 1942 / Gauss-Kruger zone 6",
                GEOGCS["Pulkovo 1942",
                    DATUM["Pulkovo_1942",
                        SPHEROID["Krassowsky 1940",6378245,298.3],
                        TOWGS84[25,-141,-78.5,0,-0.35,-0.736,0]],
                    PRIMEM["Greenwich",0],
                    UNIT["degree",0.0174532925199433]],
                PROJECTION["Transverse_Mercator"],
                PARAMETER["latitude_of_origin",0],
                PARAMETER["central_meridian",33],
                PARAMETER["scale_factor",1],
                PARAMETER["false_easting",6500000],
                PARAMETER["false_northing",0],
                UNIT["metre",1]]
        """.trimIndent()

        val crsInfo = com.vision.field.core.model.CrsInfo(
            srsId = 28406,
            srsName = "Pulkovo 1942 / GK 6",
            organization = "EPSG",
            orgCoordsysId = 28406,
            definitionWkt = wkt28406Explicit,
        )
        val tr = CrsTransformer.fromCrsInfo(crsInfo)
        assertNotNull(tr)
        assertSubCentimeterMatch(
            label = "EPSG:28406 WKT",
            transformer = tr!!,
            x = 6350000.0,
            y = 6650000.0,
            expectedLat = 59.9352448529,
            expectedLon = 30.3141135304,
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsMalformedProj4String() {
        CrsTransformer.fromProj4String("invalid_string_without_proj")
    }
}
