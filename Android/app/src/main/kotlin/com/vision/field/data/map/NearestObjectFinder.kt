package com.vision.field.data.map

import com.vision.field.data.crs.Wgs84Point

data class NearestObjectMatch(
    val marker: IndexedMarker,
    val distanceMeters: Double,
    val bearingDegrees: Double,
    val cardinalRu: String,
)

/**
 * Поиск ближайшего к специалисту объекта участка (среди всех или среди незаполненных).
 */
object NearestObjectFinder {

    fun findNearest(
        origin: Wgs84Point,
        markers: List<IndexedMarker>,
        onlyUnfilled: Boolean = false,
    ): NearestObjectMatch? {
        if (!origin.isValid() || markers.isEmpty()) return null

        var bestMarker: IndexedMarker? = null
        var bestDist = Double.POSITIVE_INFINITY

        for (i in markers.indices) {
            val m = markers[i]
            if (onlyUnfilled && !m.isUnfilled) continue
            val pt = Wgs84Point(m.lat, m.lon)
            if (!pt.isValid()) continue
            val dist = WebMercator.distanceMeters(origin, pt)
            if (dist < bestDist) {
                bestDist = dist
                bestMarker = m
            }
        }

        val winner = bestMarker ?: return null
        val targetPt = Wgs84Point(winner.lat, winner.lon)
        val bearing = WebMercator.bearingDegrees(origin, targetPt)
        val cardinal = WebMercator.azimuthToCardinalRu(bearing)
        return NearestObjectMatch(
            marker = winner,
            distanceMeters = bestDist,
            bearingDegrees = bearing,
            cardinalRu = cardinal,
        )
    }
}
