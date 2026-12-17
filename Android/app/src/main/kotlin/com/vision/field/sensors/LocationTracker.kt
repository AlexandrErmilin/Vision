package com.vision.field.sensors

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import androidx.core.content.ContextCompat
import androidx.core.location.LocationListenerCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Офлайн-трекер местоположения на базе системного LocationManager (GPS + ГЛОНАСС + сеть).
 * Не требует сервисов Google Play и стабильно работает на планшетах от Android 7.0 (API 24).
 */
class LocationTracker(
    private val context: Context,
) {
    private val locationManager: LocationManager? =
        context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager

    private val _location = MutableStateFlow<FieldLocation?>(null)
    val location: StateFlow<FieldLocation?> = _location.asStateFlow()

    private val _isTracking = MutableStateFlow(false)
    val isTracking: StateFlow<Boolean> = _isTracking.asStateFlow()

    private val _providerStatusRu = MutableStateFlow("Геопозиция отключена")
    val providerStatusRu: StateFlow<String> = _providerStatusRu.asStateFlow()

    private var lastGpsFixMs: Long = 0L

    private val gpsListener = object : LocationListenerCompat {
        override fun onLocationChanged(loc: Location) {
            lastGpsFixMs = System.currentTimeMillis()
            publishLocation(loc, "GPS ±${loc.accuracy.toInt()} м")
        }

        override fun onStatusChanged(provider: String, status: Int, extras: Bundle?) = Unit

        override fun onProviderEnabled(provider: String) {
            _providerStatusRu.value = "Поиск спутников GPS/ГЛОНАСС…"
        }

        override fun onProviderDisabled(provider: String) {
            _providerStatusRu.value = "Спутниковый приёмник отключён в настройках"
        }
    }

    private val networkListener = object : LocationListenerCompat {
        override fun onLocationChanged(loc: Location) {
            val current = _location.value
            val now = System.currentTimeMillis()
            val hasFreshBetterGps = current != null &&
                current.provider == LocationManager.GPS_PROVIDER &&
                (now - lastGpsFixMs) < 12_000L &&
                current.accuracyMeters <= loc.accuracy
            if (!hasFreshBetterGps) {
                publishLocation(loc, "Сеть ±${loc.accuracy.toInt()} м")
            }
        }

        override fun onStatusChanged(provider: String, status: Int, extras: Bundle?) = Unit

        override fun onProviderEnabled(provider: String) = Unit

        override fun onProviderDisabled(provider: String) = Unit
    }

    fun hasLocationPermission(): Boolean {
        val fine = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED
        val coarse = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED
        return fine || coarse
    }

    @SuppressLint("MissingPermission")
    fun start() {
        val lm = locationManager
        if (lm == null) {
            _providerStatusRu.value = "Модуль геопозиции недоступен"
            return
        }
        if (!hasLocationPermission()) {
            _providerStatusRu.value = "Нет разрешения на геопозицию"
            _isTracking.value = false
            return
        }
        if (_isTracking.value) return

        // Начальная фиксация по последним известным координатам
        val lastGps = runCatching { lm.getLastKnownLocation(LocationManager.GPS_PROVIDER) }.getOrNull()
        val lastNet = runCatching { lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER) }.getOrNull()
        val seed = selectBetterSeed(lastGps, lastNet)
        if (seed != null) {
            publishLocation(seed, "Посл. точка ±${seed.accuracy.toInt()} м")
        }

        var anyRequested = false
        if (runCatching { lm.isProviderEnabled(LocationManager.GPS_PROVIDER) }.getOrDefault(false) ||
            lm.allProviders.contains(LocationManager.GPS_PROVIDER)
        ) {
            runCatching {
                lm.requestLocationUpdates(
                    LocationManager.GPS_PROVIDER,
                    1_000L,
                    0.5f,
                    gpsListener,
                    Looper.getMainLooper(),
                )
                anyRequested = true
            }
        }
        if (lm.allProviders.contains(LocationManager.NETWORK_PROVIDER)) {
            runCatching {
                lm.requestLocationUpdates(
                    LocationManager.NETWORK_PROVIDER,
                    3_000L,
                    2.0f,
                    networkListener,
                    Looper.getMainLooper(),
                )
                anyRequested = true
            }
        }

        _isTracking.value = anyRequested
        if (_location.value == null) {
            _providerStatusRu.value = if (anyRequested) {
                "Поиск спутников…"
            } else {
                "Приёмник геопозиции недоступен"
            }
        }
    }

    fun stop() {
        val lm = locationManager
        if (lm != null && _isTracking.value) {
            runCatching { lm.removeUpdates(gpsListener) }
            runCatching { lm.removeUpdates(networkListener) }
        }
        _isTracking.value = false
    }

    private fun selectBetterSeed(gps: Location?, net: Location?): Location? {
        if (gps == null) return net
        if (net == null) return gps
        val ageDiff = gps.time - net.time
        return if (ageDiff >= -120_000L || gps.accuracy <= net.accuracy) gps else net
    }

    private fun publishLocation(loc: Location, statusLabel: String) {
        if (!loc.latitude.isFinite() || !loc.longitude.isFinite()) return
        if (loc.latitude == 0.0 && loc.longitude == 0.0) return
        _location.value = FieldLocation(
            lat = loc.latitude,
            lon = loc.longitude,
            accuracyMeters = if (loc.hasAccuracy()) loc.accuracy else 25f,
            altitudeMeters = if (loc.hasAltitude()) loc.altitude else 0.0,
            bearingDegrees = if (loc.hasBearing()) loc.bearing else null,
            speedMps = if (loc.hasSpeed()) loc.speed else null,
            provider = loc.provider ?: "gps",
            timestampMs = System.currentTimeMillis(),
        )
        _providerStatusRu.value = statusLabel
    }
}
