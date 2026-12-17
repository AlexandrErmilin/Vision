package com.vision.field.data.map

import java.util.Locale

/**
 * Доступные слои картографических подложек (полностью соответствуют настольному Vision + спутник Esri).
 */
enum class MapBaseLayer(
    val id: String,
    val titleRu: String,
    val shortRu: String,
    val maxNativeZoom: Int,
    val avgTileKb: Int,
    val attributionRu: String,
) {
    OSM(
        id = "OSM",
        titleRu = "OSM (OpenStreetMap)",
        shortRu = "OSM",
        maxNativeZoom = 19,
        avgTileKb = 22,
        attributionRu = "© OpenStreetMap",
    ),
    OTM(
        id = "OTM",
        titleRu = "OTM (OpenTopoMap)",
        shortRu = "OTM",
        maxNativeZoom = 17,
        avgTileKb = 26,
        attributionRu = "© OpenTopoMap",
    ),
    ESRI_SATELLITE(
        id = "ESRI",
        titleRu = "Спутник (Esri World Imagery)",
        shortRu = "Спутник",
        maxNativeZoom = 19,
        avgTileKb = 32,
        attributionRu = "© Esri",
    ),
    NONE_GRID(
        id = "NONE",
        titleRu = "Без подложки (сетка координат)",
        shortRu = "Сетка",
        maxNativeZoom = 20,
        avgTileKb = 0,
        attributionRu = "Координатная сетка WGS84",
    );

    fun tileUrl(z: Int, x: Int, y: Int): String? {
        return when (this) {
            OSM -> "https://tile.openstreetmap.org/$z/$x/$y.png"
            OTM -> {
                val mirror = when (((x + y) % 3 + 3) % 3) {
                    0 -> "a"
                    1 -> "b"
                    else -> "c"
                }
                "https://$mirror.tile.opentopomap.org/$z/$x/$y.png"
            }
            ESRI_SATELLITE -> "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/$z/$y/$x"
            NONE_GRID -> null
        }
    }

    companion object {
        fun fromId(id: String?): MapBaseLayer {
            val norm = id?.trim()?.uppercase(Locale.ROOT) ?: return OSM
            return entries.firstOrNull { it.id == norm } ?: OSM
        }
    }
}
