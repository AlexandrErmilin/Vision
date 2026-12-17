package com.vision.field.data.crs

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WktToProj4ConverterTest {

    @Test
    fun convertsUtm36NAndExtractsEpsgCode() {
        val wkt = """
            PROJCS["WGS 84 / UTM zone 36N",
                GEOGCS["WGS 84",
                    DATUM["WGS_1984",
                        SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],
                        AUTHORITY["EPSG","6326"]],
                    PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],
                    UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],
                    AUTHORITY["EPSG","4326"]],
                PROJECTION["Transverse_Mercator"],
                PARAMETER["latitude_of_origin",0],
                PARAMETER["central_meridian",33],
                PARAMETER["scale_factor",0.9996],
                PARAMETER["false_easting",500000],
                PARAMETER["false_northing",0],
                UNIT["metre",1,AUTHORITY["EPSG","9001"]],
                AUTHORITY["EPSG","32636"]]
        """.trimIndent()

        assertEquals(32636, WktToProj4Converter.extractEpsgCode(wkt))
        val proj4 = WktToProj4Converter.convert(wkt)
        assertNotNull(proj4)
        assertTrue("+proj=tmerc" in proj4!!)
        assertTrue("+lon_0=33" in proj4)
        assertTrue("+k=0.9996" in proj4)
        assertTrue("+x_0=500000" in proj4)
        assertTrue("+datum=WGS84" in proj4)
    }

    @Test
    fun preservesExplicitTowgs84InLocalMskWithoutAuthority() {
        val wkt = """
            PROJCS["MSK-78 Saint Petersburg",
                GEOGCS["Pulkovo 1942",
                    DATUM["Pulkovo_1942",
                        SPHEROID["Krassowsky 1940",6378245,298.3],
                        TOWGS84[23.57,-140.95,-79.8,0,0.35,0.79,-0.22]],
                    PRIMEM["Greenwich",0],
                    UNIT["degree",0.0174532925199433]],
                PROJECTION["Transverse_Mercator"],
                PARAMETER["latitude_of_origin",0],
                PARAMETER["central_meridian",30],
                PARAMETER["scale_factor",1],
                PARAMETER["false_easting",95942.17],
                PARAMETER["false_northing",-6552810.0],
                UNIT["metre",1]]
        """.trimIndent()

        assertNull(WktToProj4Converter.extractEpsgCode(wkt))
        val proj4 = WktToProj4Converter.convert(wkt)
        assertNotNull(proj4)
        assertTrue("+x_0=95942.17" in proj4!!)
        assertTrue("+y_0=-6552810.0" in proj4)
        assertTrue("+towgs84=23.57,-140.95,-79.8,0,0.35,0.79,-0.22" in proj4)
    }

    @Test
    fun passesThroughProj4StringsAndRejectsUndefined() {
        assertNull(WktToProj4Converter.convert("undefined"))
        assertNull(WktToProj4Converter.convert("  "))
        assertEquals(
            "+proj=tmerc +lon_0=33 +k=0.9996 +units=m +no_defs",
            WktToProj4Converter.convert("  +proj=tmerc   +lon_0=33\n+k=0.9996 +units=m +no_defs  "),
        )
    }
}
