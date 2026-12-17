package com.vision.field.sensors

import android.content.Context
import android.hardware.GeomagneticField
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.view.Surface
import android.view.WindowManager
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

/**
 * Чистая математика компаса: компенсация поворота экрана планшета,
 * круговое сглаживание углов без скачка через 0°/360° и поправка на магнитное склонение.
 */
object CompassMath {

    fun remapAxesForDisplayRotation(displayRotation: Int): Pair<Int, Int> {
        return when (displayRotation) {
            Surface.ROTATION_90 -> SensorManager.AXIS_Y to SensorManager.AXIS_MINUS_X
            Surface.ROTATION_180 -> SensorManager.AXIS_MINUS_X to SensorManager.AXIS_MINUS_Y
            Surface.ROTATION_270 -> SensorManager.AXIS_MINUS_Y to SensorManager.AXIS_X
            else -> SensorManager.AXIS_X to SensorManager.AXIS_Y
        }
    }

    fun normalizeAzimuthDeg(deg: Float): Float {
        if (!deg.isFinite()) return 0f
        return ((deg % 360f) + 360f) % 360f
    }

    fun applyDeclination(magneticAzimuthDeg: Float, declinationDeg: Float): Float =
        normalizeAzimuthDeg(magneticAzimuthDeg + declinationDeg)

    /**
     * Круговое экспоненциальное сглаживание азимута [0..360) через sin/cos.
     */
    fun smoothAzimuthDegrees(prevDeg: Float?, newDeg: Float, alpha: Float = 0.2f): Float {
        val normNew = normalizeAzimuthDeg(newDeg)
        if (prevDeg == null || !prevDeg.isFinite()) return normNew
        val normPrev = normalizeAzimuthDeg(prevDeg)
        val a = alpha.coerceIn(0.05f, 1.0f)

        val radPrev = Math.toRadians(normPrev.toDouble())
        val radNew = Math.toRadians(normNew.toDouble())
        val x = (1.0 - a) * cos(radPrev) + a * cos(radNew)
        val y = (1.0 - a) * sin(radPrev) + a * sin(radNew)
        val blended = Math.toDegrees(atan2(y, x)).toFloat()
        return normalizeAzimuthDeg(blended)
    }
}

/**
 * Трекер азимута направления взгляда для луча компаса на карте.
 * Использует TYPE_ROTATION_VECTOR (датчик слияния), с резервным откатом на акселерометр + магнитометр
 * для бюджетных планшетов без аппаратного гироскопа. Автоматически учитывает поворот экрана и магнитное склонение.
 */
class CompassTracker(
    private val context: Context,
) : SensorEventListener {

    private val sensorManager: SensorManager? =
        context.getSystemService(Context.SENSOR_SERVICE) as? SensorManager

    private val rotationSensor: Sensor? =
        sensorManager?.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
    private val accelerometer: Sensor? =
        sensorManager?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
    private val magnetometer: Sensor? =
        sensorManager?.getDefaultSensor(Sensor.TYPE_MAGNETIC_FIELD)

    val isAvailable: Boolean =
        rotationSensor != null || (accelerometer != null && magnetometer != null)

    private val _azimuthDegrees = MutableStateFlow<Float?>(null)
    val azimuthDegrees: StateFlow<Float?> = _azimuthDegrees.asStateFlow()

    private var isStarted = false
    private var declinationDeg: Float = 0f

    private val rotMatrix = FloatArray(9)
    private val remappedRotMatrix = FloatArray(9)
    private val orientationAngles = FloatArray(3)
    private val accelValues = FloatArray(3)
    private val magValues = FloatArray(3)
    private var hasAccel = false
    private var hasMag = false

    fun updateReferenceLocation(location: FieldLocation?) {
        if (location == null) return
        runCatching {
            val field = GeomagneticField(
                location.lat.toFloat(),
                location.lon.toFloat(),
                location.altitudeMeters.toFloat(),
                System.currentTimeMillis(),
            )
            declinationDeg = field.declination
        }
    }

    fun start() {
        val sm = sensorManager ?: return
        if (!isAvailable || isStarted) return
        if (rotationSensor != null) {
            sm.registerListener(this, rotationSensor, SensorManager.SENSOR_DELAY_UI)
        } else if (accelerometer != null && magnetometer != null) {
            sm.registerListener(this, accelerometer, SensorManager.SENSOR_DELAY_UI)
            sm.registerListener(this, magnetometer, SensorManager.SENSOR_DELAY_UI)
        }
        isStarted = true
    }

    fun stop() {
        if (isStarted) {
            sensorManager?.unregisterListener(this)
            isStarted = false
        }
    }

    override fun onSensorChanged(event: SensorEvent) {
        when (event.sensor.type) {
            Sensor.TYPE_ROTATION_VECTOR -> {
                SensorManager.getRotationMatrixFromVector(rotMatrix, event.values)
                updateHeadingFromRotationMatrix()
            }
            Sensor.TYPE_ACCELEROMETER -> {
                lowPassFilter(event.values, accelValues, hasAccel)
                hasAccel = true
                if (hasMag && SensorManager.getRotationMatrix(rotMatrix, null, accelValues, magValues)) {
                    updateHeadingFromRotationMatrix()
                }
            }
            Sensor.TYPE_MAGNETIC_FIELD -> {
                lowPassFilter(event.values, magValues, hasMag)
                hasMag = true
                if (hasAccel && SensorManager.getRotationMatrix(rotMatrix, null, accelValues, magValues)) {
                    updateHeadingFromRotationMatrix()
                }
            }
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit

    private fun updateHeadingFromRotationMatrix() {
        val displayRot = currentDisplayRotation()
        val (axisX, axisY) = CompassMath.remapAxesForDisplayRotation(displayRot)
        SensorManager.remapCoordinateSystem(rotMatrix, axisX, axisY, remappedRotMatrix)
        SensorManager.getOrientation(remappedRotMatrix, orientationAngles)
        val magneticDeg = Math.toDegrees(orientationAngles[0].toDouble()).toFloat()
        val trueDeg = CompassMath.applyDeclination(magneticDeg, declinationDeg)
        _azimuthDegrees.value = CompassMath.smoothAzimuthDegrees(_azimuthDegrees.value, trueDeg)
    }

    private fun lowPassFilter(input: FloatArray, output: FloatArray, initialized: Boolean) {
        if (!initialized) {
            for (i in 0 until 3) output[i] = input[i]
            return
        }
        val alpha = 0.25f
        for (i in 0 until 3) {
            output[i] = output[i] + alpha * (input[i] - output[i])
        }
    }

    @Suppress("DEPRECATION")
    private fun currentDisplayRotation(): Int {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            runCatching { context.display?.rotation }
                .getOrNull()
                ?.let { return it }
        }
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as? WindowManager
        return runCatching { wm?.defaultDisplay?.rotation ?: Surface.ROTATION_0 }.getOrDefault(Surface.ROTATION_0)
    }
}
