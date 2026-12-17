package com.vision.field.sensors

import android.hardware.SensorManager
import android.view.Surface
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CompassMathTest {

    @Test
    fun displayRotationRemappingMatchesScreenOrientations() {
        assertEquals(
            SensorManager.AXIS_X to SensorManager.AXIS_Y,
            CompassMath.remapAxesForDisplayRotation(Surface.ROTATION_0),
        )
        assertEquals(
            SensorManager.AXIS_Y to SensorManager.AXIS_MINUS_X,
            CompassMath.remapAxesForDisplayRotation(Surface.ROTATION_90),
        )
        assertEquals(
            SensorManager.AXIS_MINUS_X to SensorManager.AXIS_MINUS_Y,
            CompassMath.remapAxesForDisplayRotation(Surface.ROTATION_180),
        )
        assertEquals(
            SensorManager.AXIS_MINUS_Y to SensorManager.AXIS_X,
            CompassMath.remapAxesForDisplayRotation(Surface.ROTATION_270),
        )
    }

    @Test
    fun circularSmoothingDoesNotJumpAcrossNorthWrap() {
        val smoothed = CompassMath.smoothAzimuthDegrees(prevDeg = 358f, newDeg = 2f, alpha = 0.5f)
        // Среднее между 358° и 2° равно 0° (а не 180°)
        assertTrue("Ожидался угол около 0°/360°, получено $smoothed", smoothed <= 1f || smoothed >= 359f)

        val trueAz = CompassMath.applyDeclination(magneticAzimuthDeg = 355f, declinationDeg = 10f)
        assertEquals(5f, trueAz, 0.01f)
    }
}
