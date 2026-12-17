package com.vision.field.data.crs

import com.vision.field.core.util.RussianTextUtils
import java.util.Locale

/**
 * Готовый шаблон системы координат (международные, UTM, Пулково-42, ГСК-2011 и местные МСК).
 */
data class CrsPreset(
    val id: String,
    val titleRu: String,
    val categoryRu: String,
    val codeLabel: String,
    val proj4String: String,
    val epsgCode: Int? = null,
)

/**
 * Встроенный справочник популярных систем координат для лесных и городских обследований.
 */
object CrsCatalog {

    const val PULKOVO_42_GOST_TOWGS84 = "23.57,-140.95,-79.8,0,0.35,0.79,-0.22"

    val presets: List<CrsPreset> by lazy { buildPresets() }

    fun findById(id: String?): CrsPreset? {
        if (id.isNullOrBlank()) return null
        return presets.firstOrNull { it.id == id }
    }

    fun findByEpsg(epsgCode: Int): CrsPreset? {
        return presets.firstOrNull { it.epsgCode == epsgCode }
    }

    fun search(query: String): List<CrsPreset> {
        val q = RussianTextUtils.normalizeYo(query.trim()).lowercase(Locale.ROOT)
        if (q.isEmpty()) return presets
        return presets.filter { preset ->
            val hay = RussianTextUtils.normalizeYo(
                "${preset.titleRu} ${preset.categoryRu} ${preset.codeLabel}"
            ).lowercase(Locale.ROOT)
            q in hay
        }
    }

    fun utmNorthProj4(zone: Int): String {
        val lon0 = zone * 6 - 183
        return "+proj=tmerc +lat_0=0 +lon_0=$lon0 +k=0.9996 +x_0=500000 +y_0=0 +datum=WGS84 +units=m +no_defs"
    }

    fun pulkovo42ZoneProj4(zone: Int): String {
        val lon0 = zone * 6 - 3
        val x0 = zone * 1_000_000L + 500_000L
        return "+proj=tmerc +lat_0=0 +lon_0=$lon0 +k=1 +x_0=$x0 +y_0=0 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs"
    }

    fun gsk2011ZoneProj4(zone: Int): String {
        val lon0 = zone * 6 - 3
        val x0 = zone * 1_000_000L + 500_000L
        return "+proj=tmerc +lat_0=0 +lon_0=$lon0 +k=1 +x_0=$x0 +y_0=0 +a=6378136.5 +b=6356751.757955603 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs"
    }

    private fun buildPresets(): List<CrsPreset> = buildList {
        add(
            CrsPreset(
                id = "wgs84",
                titleRu = "WGS 84 (Географическая: широта / долгота)",
                categoryRu = "Основные",
                codeLabel = "EPSG:4326",
                proj4String = "+proj=longlat +datum=WGS84 +no_defs",
                epsgCode = 4326,
            )
        )
        add(
            CrsPreset(
                id = "web_mercator",
                titleRu = "Веб-Меркатор (OSM / спутниковые тайлы)",
                categoryRu = "Основные",
                codeLabel = "EPSG:3857",
                proj4String = "+proj=merc +a=6378137 +b=6378137 +lat_ts=0 +lon_0=0 +x_0=0 +y_0=0 +k=1 +units=m +nadgrids=@null +no_defs",
                epsgCode = 3857,
            )
        )

        // Популярные МСК (местные системы координат на основе СК-63 / СК-42 и СК-64)
        add(
            CrsPreset(
                id = "msk_78",
                titleRu = "МСК-78 (Санкт-Петербург, СК-64)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-78",
                proj4String = "+proj=tmerc +lat_0=0 +lon_0=30 +k=1 +x_0=95942.17 +y_0=-6552810.0 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs",
            )
        )
        add(
            CrsPreset(
                id = "msk_47_z1",
                titleRu = "МСК-47 Зона 1 (Ленинградская область)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-47-1",
                proj4String = "+proj=tmerc +lat_0=0 +lon_0=29.5 +k=1 +x_0=1250000 +y_0=-5714743.504 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs",
            )
        )
        add(
            CrsPreset(
                id = "msk_47_z2",
                titleRu = "МСК-47 Зона 2 (Ленинградская область)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-47-2",
                proj4String = "+proj=tmerc +lat_0=0 +lon_0=32.5 +k=1 +x_0=2250000 +y_0=-5714743.504 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs",
            )
        )
        add(
            CrsPreset(
                id = "msk_77",
                titleRu = "МСК-77 (Москва, городская СК)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-77",
                proj4String = "+proj=tmerc +lat_0=55.66666666667 +lon_0=37.5 +k=1 +x_0=0 +y_0=0 +ellps=bessel +towgs84=316.151,78.924,589.650,-1.57273,2.69209,2.34693,8.4507 +units=m +no_defs",
            )
        )
        add(
            CrsPreset(
                id = "msk_50_z1",
                titleRu = "МСК-50 Зона 1 (Московская область)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-50-1",
                proj4String = "+proj=tmerc +lat_0=0 +lon_0=35.48333333333 +k=1 +x_0=1250000 +y_0=-5714743.504 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs",
            )
        )
        add(
            CrsPreset(
                id = "msk_50_z2",
                titleRu = "МСК-50 Зона 2 (Московская область)",
                categoryRu = "Местные СК (МСК)",
                codeLabel = "МСК-50-2",
                proj4String = "+proj=tmerc +lat_0=0 +lon_0=38.48333333333 +k=1 +x_0=2250000 +y_0=-5714743.504 +ellps=krass +towgs84=$PULKOVO_42_GOST_TOWGS84 +units=m +no_defs",
            )
        )

        // UTM (WGS 84) зоны 34N..46N (покрытие европейской части РФ, Урала и Сибири)
        for (zone in 34..46) {
            val epsg = 32600 + zone
            add(
                CrsPreset(
                    id = "utm_${zone}n",
                    titleRu = "WGS 84 / UTM зона ${zone}N (северное полушарие)",
                    categoryRu = "UTM (WGS 84)",
                    codeLabel = "EPSG:$epsg",
                    proj4String = utmNorthProj4(zone),
                    epsgCode = epsg,
                )
            )
        }

        // Пулково 1942 / Гаусс-Крюгер зоны 4..16 (EPSG:28404..28416, ГОСТ 32453-2017)
        for (zone in 4..16) {
            val epsg = 28400 + zone
            add(
                CrsPreset(
                    id = "pulkovo42_z$zone",
                    titleRu = "Пулково 1942 / Гаусс–Крюгер, зона $zone",
                    categoryRu = "Пулково 1942 / Гаусс–Крюгер",
                    codeLabel = "EPSG:$epsg",
                    proj4String = pulkovo42ZoneProj4(zone),
                    epsgCode = epsg,
                )
            )
        }

        // ГСК-2011 географическая и зоны Гаусса–Крюгера 5..12
        add(
            CrsPreset(
                id = "gsk2011_geo",
                titleRu = "ГСК-2011 (Географическая)",
                categoryRu = "ГСК-2011",
                codeLabel = "EPSG:7683",
                proj4String = "+proj=longlat +a=6378136.5 +b=6356751.757955603 +towgs84=0,0,0,0,0,0,0 +no_defs",
                epsgCode = 7683,
            )
        )
        for (zone in 5..12) {
            add(
                CrsPreset(
                    id = "gsk2011_z$zone",
                    titleRu = "ГСК-2011 / Гаусс–Крюгер, зона $zone",
                    categoryRu = "ГСК-2011",
                    codeLabel = "ГСК-2011-$zone",
                    proj4String = gsk2011ZoneProj4(zone),
                )
            )
        }
    }
}
