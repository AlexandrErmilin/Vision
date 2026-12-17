package com.vision.field.sensors

import com.vision.field.data.crs.Wgs84Point

/**
 * Зафиксированное местоположение специалиста в поле (GPS/ГЛОНАСС/сеть).
 */
data class FieldLocation(
    val lat: Double,
    val lon: Double,
    val accuracyMeters: Float,
    val altitudeMeters: Double,
    val bearingDegrees: Float?,
    val speedMps: Float?,
    val provider: String,
    val timestampMs: Long,
) {
    fun toWgs84(): Wgs84Point = Wgs84Point(lat = lat, lon = lon)

    fun providerLabelRu(): String = when (provider) {
        "gps" -> "GPS/ГЛОНАСС"
        "network" -> "Сеть"
        "fused" -> "Датчики"
        else -> provider
    }
}
