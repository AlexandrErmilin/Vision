package com.vision.field.ui.workspace

import android.graphics.Rect
import android.view.ViewTreeObserver
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.ime
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView

/**
 * Надёжно определяет видимость экранной клавиатуры на Android 7.0+ (API 24–35),
 * включая устройства в режиме `adjustResize`, где `WindowInsets.ime` на API < 30 возвращает 0.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun rememberKeyboardVisible(): Boolean {
    val density = LocalDensity.current
    val insetsImeOpen = WindowInsets.ime.getBottom(density) > 0

    val view = LocalView.current
    val layoutImeOpen = remember(view) { mutableStateOf(false) }

    DisposableEffect(view) {
        val listener = ViewTreeObserver.OnGlobalLayoutListener {
            val rect = Rect()
            view.getWindowVisibleDisplayFrame(rect)
            val rootHeight = view.rootView.height
            if (rootHeight > 0) {
                val obscuredHeight = rootHeight - rect.bottom
                layoutImeOpen.value = obscuredHeight > rootHeight * 0.15f
            }
        }
        view.viewTreeObserver.addOnGlobalLayoutListener(listener)
        onDispose {
            view.viewTreeObserver.removeOnGlobalLayoutListener(listener)
        }
    }

    return insetsImeOpen || layoutImeOpen.value
}
