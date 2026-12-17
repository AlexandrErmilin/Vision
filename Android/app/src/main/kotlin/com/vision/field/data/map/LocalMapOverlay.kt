package com.vision.field.data.map

import com.vision.field.data.crs.CrsTransformer
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.gpkg.AndroidRequeryGpkgBridge
import com.vision.field.data.gpkg.GpkgSqlBridge
import java.io.File
import java.util.Locale

enum class LocalOverlayKind(val titleRu: String) {
    MBTILES("Плитки MBTiles"),
    GEOTIFF("Ортофотоплан GeoTIFF"),
}

data class LocalMapOverlay(
    val id: String,
    val file: File,
    val displayName: String,
    val kind: LocalOverlayKind,
    val bounds: GeoBounds?,
    val minZoom: Int,
    val maxZoom: Int,
    val detailsRu: String,
    val enabled: Boolean = true,
    val opacity: Float = 0.85f,
)

/**
 * Поиск и чтение метаданных локальных офлайн-подложек (.mbtiles и .tif/.tiff)
 * в папке проекта (<проект>/basemaps, maps, ortho и корень проекта).
 */
object OfflineBasemapScanner {

    fun scanProject(
        projectDir: File,
        fallbackCrs: CrsTransformer? = null,
        sqlBridge: GpkgSqlBridge = AndroidRequeryGpkgBridge(),
    ): List<LocalMapOverlay> {
        if (!projectDir.exists() || !projectDir.isDirectory) return emptyList()

        val searchDirs = listOf(
            File(projectDir, "basemaps"),
            File(projectDir, "maps"),
            File(projectDir, "ortho"),
            projectDir,
        )

        val seenPaths = HashSet<String>()
        val overlays = ArrayList<LocalMapOverlay>()

        for (dir in searchDirs) {
            if (!dir.exists() || !dir.isDirectory) continue
            val children = dir.listFiles()?.sortedBy { it.name.lowercase(Locale.ROOT) } ?: continue
            for (file in children) {
                if (!file.isFile || file.name.startsWith(".")) continue
                val canonical = runCatching { file.canonicalPath }.getOrElse { file.absolutePath }
                if (!seenPaths.add(canonical)) continue
                inspectFile(file, fallbackCrs, sqlBridge)?.let { overlays.add(it) }
            }
        }
        return overlays
    }

    fun inspectFile(
        file: File,
        fallbackCrs: CrsTransformer? = null,
        sqlBridge: GpkgSqlBridge = AndroidRequeryGpkgBridge(),
    ): LocalMapOverlay? {
        val ext = file.extension.lowercase(Locale.ROOT)
        return when (ext) {
            "mbtiles" -> inspectMbtiles(file, sqlBridge)
            "tif", "tiff" -> inspectGeoTiff(file, fallbackCrs)
            else -> null
        }
    }

    private fun inspectMbtiles(file: File, sqlBridge: GpkgSqlBridge): LocalMapOverlay {
        val meta = runCatching { MbtilesTileSource.inspectMetadata(file, sqlBridge) }.getOrNull()
        val details = if (meta == null) {
            "Ошибка чтения MBTiles"
        } else if (meta.isVectorFormat) {
            "Векторный формат ${meta.format} (не поддерживается растром)"
        } else {
            "z${meta.minZoom}..z${meta.maxZoom} • ${meta.format.uppercase(Locale.ROOT)}"
        }
        return LocalMapOverlay(
            id = "mbtiles:${file.absolutePath}",
            file = file,
            displayName = meta?.name ?: file.nameWithoutExtension,
            kind = LocalOverlayKind.MBTILES,
            bounds = meta?.bounds,
            minZoom = meta?.minZoom ?: 0,
            maxZoom = meta?.maxZoom ?: 19,
            detailsRu = details,
            enabled = meta != null && !meta.isVectorFormat,
            opacity = 0.85f,
        )
    }

    private fun inspectGeoTiff(file: File, fallbackCrs: CrsTransformer?): LocalMapOverlay {
        val info = runCatching { GeoTiffReader.inspect(file, fallbackCrs) }.getOrNull()
        val details = when {
            info == null -> "Ошибка чтения TIFF"
            !info.hasGeoreference -> "${info.width}×${info.height} • нет геопривязки"
            else -> "${info.width}×${info.height} • ${info.crsLabel}"
        }
        return LocalMapOverlay(
            id = "geotiff:${file.absolutePath}",
            file = file,
            displayName = file.nameWithoutExtension,
            kind = LocalOverlayKind.GEOTIFF,
            bounds = info?.wgs84Bounds,
            minZoom = 12,
            maxZoom = 21,
            detailsRu = details,
            enabled = info?.hasGeoreference == true,
            opacity = 0.85f,
        )
    }
}
