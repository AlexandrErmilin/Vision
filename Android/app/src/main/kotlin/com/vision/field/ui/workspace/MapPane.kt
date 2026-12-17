package com.vision.field.ui.workspace

import androidx.compose.runtime.Composable
import com.vision.field.ui.home.HomeUiState
import com.vision.field.ui.home.HomeViewModel
import com.vision.field.ui.map.FieldMapPane

/**
 * Вкладка карты рабочего пространства (Этапы 6–8: подложки, отметки точек, GPS, компас, MBTiles и GeoTIFF).
 */
@Composable
fun MapPane(
    state: HomeUiState,
    viewModel: HomeViewModel,
    isImeVisible: Boolean,
    onRequestLocationPermission: () -> Unit,
    onPickOverlayFile: () -> Unit,
) {
    FieldMapPane(
        state = state,
        viewModel = viewModel,
        isImeVisible = isImeVisible,
        onRequestLocationPermission = onRequestLocationPermission,
        onPickOverlayFile = onPickOverlayFile,
    )
}
