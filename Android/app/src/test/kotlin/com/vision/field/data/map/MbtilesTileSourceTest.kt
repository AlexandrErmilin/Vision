package com.vision.field.data.map

import com.vision.field.data.gpkg.JdbcGpkgBridge
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class MbtilesTileSourceTest {

    @Rule
    @JvmField
    val tmpDir = TemporaryFolder()

    @Test
    fun readsMetadataBoundsAndTilesWithTmsFlip() {
        val mbtilesFile = tmpDir.newFile("plot_test.mbtiles")
        val bridge = JdbcGpkgBridge()

        val z = 15
        val xyzX = 19136
        val xyzY = 9532
        val tmsY = MbtilesTileSource.xyzYToTmsY(z, xyzY)
        val payload = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 1, 2, 3, 4)

        bridge.open(mbtilesFile, readOnly = false).use { db ->
            db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
            db.execute(
                "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)"
            )
            db.execute("INSERT INTO metadata VALUES (?, ?)", listOf("name", "Комендантский орто"))
            db.execute("INSERT INTO metadata VALUES (?, ?)", listOf("format", "png"))
            db.execute("INSERT INTO metadata VALUES (?, ?)", listOf("bounds", "30.20,59.98,30.28,60.04"))
            db.execute("INSERT INTO metadata VALUES (?, ?)", listOf("minzoom", "13"))
            db.execute("INSERT INTO metadata VALUES (?, ?)", listOf("maxzoom", "18"))
            db.execute(
                "INSERT INTO tiles (zoom_level, tile_column, tile_row, tile_data) VALUES (?, ?, ?, ?)",
                listOf(z, xyzX, tmsY, payload),
            )
        }

        MbtilesTileSource.open(mbtilesFile, bridge).use { source ->
            assertEquals("Комендантский орто", source.metadata.name)
            assertEquals("png", source.metadata.format)
            assertEquals(13, source.metadata.minZoom)
            assertEquals(18, source.metadata.maxZoom)
            assertNotNull(source.metadata.bounds)
            assertEquals(59.98, source.metadata.bounds!!.minLat, 1e-4)
            assertEquals(30.28, source.metadata.bounds!!.maxLon, 1e-4)

            val readBytes = source.readTileBytes(z, xyzX, xyzY)
            assertArrayEquals(payload, readBytes)
        }
    }
}
