package com.vision.field.ui.map

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CloudDownload
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.map.MapBaseLayer
import com.vision.field.data.map.OfflineAreaMode
import com.vision.field.data.map.OfflineDownloadProgress
import com.vision.field.data.map.OfflineTileDownloader
import com.vision.field.data.map.WebMercator
import java.util.Locale

/**
 * Мастер предзагрузки карты выбранного участка для полностью автономной работы в поле без связи.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun OfflineDownloadDialog(
    projectBounds: GeoBounds?,
    viewportBounds: GeoBounds,
    initialLayer: MapBaseLayer,
    progress: OfflineDownloadProgress,
    onStartDownload: (bounds: GeoBounds, layer: MapBaseLayer, minZoom: Int, maxZoom: Int) -> Unit,
    onTogglePause: () -> Unit,
    onCancelDownload: () -> Unit,
    onDismiss: () -> Unit,
) {
    val downloadableLayers = remember {
        listOf(MapBaseLayer.OSM, MapBaseLayer.OTM, MapBaseLayer.ESRI_SATELLITE)
    }
    var chosenLayer by remember {
        mutableStateOf(
            if (initialLayer == MapBaseLayer.NONE_GRID) MapBaseLayer.OSM else initialLayer
        )
    }
    var areaMode by remember {
        mutableStateOf(
            if (projectBounds != null) OfflineAreaMode.PROJECT_BOUNDS else OfflineAreaMode.CURRENT_VIEWPORT
        )
    }
    var marginMeters by remember { mutableIntStateOf(250) }
    var minZoom by remember { mutableIntStateOf(14) }
    var maxZoom by remember { mutableIntStateOf(18.coerceAtMost(chosenLayer.maxNativeZoom)) }

    val clampedMaxZoom = maxZoom.coerceIn(minZoom, chosenLayer.maxNativeZoom)
    val baseBounds = if (areaMode == OfflineAreaMode.PROJECT_BOUNDS && projectBounds != null) {
        WebMercator.expandBoundsMeters(projectBounds, marginMeters.toDouble())
    } else {
        viewportBounds
    }
    val estimate = remember(baseBounds, chosenLayer, minZoom, clampedMaxZoom) {
        OfflineTileDownloader.estimateTiles(baseBounds, chosenLayer, minZoom, clampedMaxZoom)
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        icon = {
            Icon(
                imageVector = Icons.Filled.CloudDownload,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
            )
        },
        title = { Text("Скачать карту без сети") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 420.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (progress.isRunning || progress.isFinished) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            text = progress.statusTextRu,
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        LinearProgressIndicator(
                            progress = { progress.fraction },
                            modifier = Modifier.fillMaxWidth(),
                        )
                        if (progress.isRunning) {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(onClick = onTogglePause) {
                                    Icon(
                                        imageVector = if (progress.isPaused) Icons.Filled.PlayArrow else Icons.Filled.Pause,
                                        contentDescription = null,
                                    )
                                    Spacer(Modifier.width(4.dp))
                                    Text(if (progress.isPaused) "Продолжить" else "Пауза")
                                }
                                OutlinedButton(onClick = onCancelDownload) {
                                    Text("Остановить")
                                }
                            }
                        }
                    }
                    HorizontalDivider()
                }

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f, fill = false)
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {

                Text(
                    text = "Область сохранения",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (projectBounds != null) {
                        FilterChip(
                            selected = areaMode == OfflineAreaMode.PROJECT_BOUNDS,
                            onClick = { areaMode = OfflineAreaMode.PROJECT_BOUNDS },
                            label = { Text("Границы участка") },
                        )
                    }
                    FilterChip(
                        selected = areaMode == OfflineAreaMode.CURRENT_VIEWPORT,
                        onClick = { areaMode = OfflineAreaMode.CURRENT_VIEWPORT },
                        label = { Text("Текущий экран") },
                    )
                }

                if (areaMode == OfflineAreaMode.PROJECT_BOUNDS && projectBounds != null) {
                    Text(
                        text = "Отступ вокруг участка",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(100, 250, 500, 1000).forEach { m ->
                            FilterChip(
                                selected = marginMeters == m,
                                onClick = { marginMeters = m },
                                label = { Text(if (m >= 1000) "${m / 1000} км" else "$m м") },
                            )
                        }
                    }
                }

                Text(
                    text = "Источник карты",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    downloadableLayers.forEach { layer ->
                        FilterChip(
                            selected = chosenLayer == layer,
                            onClick = {
                                chosenLayer = layer
                                if (maxZoom > layer.maxNativeZoom) {
                                    maxZoom = layer.maxNativeZoom
                                }
                            },
                            label = { Text(layer.shortRu) },
                        )
                    }
                }

                Text(
                    text = "Уровни детализации: от $minZoom до $clampedMaxZoom",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Text("Минимальный масштаб (общий план):", style = MaterialTheme.typography.bodySmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(12, 13, 14, 15, 16).forEach { z ->
                        FilterChip(
                            selected = minZoom == z,
                            onClick = {
                                minZoom = z
                                if (maxZoom < z) maxZoom = z
                            },
                            label = { Text("$z") },
                        )
                    }
                }
                Text("Максимальный масштаб (подробно):", style = MaterialTheme.typography.bodySmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    (16..chosenLayer.maxNativeZoom).forEach { z ->
                        FilterChip(
                            selected = clampedMaxZoom == z,
                            onClick = {
                                maxZoom = z
                                if (minZoom > z) minZoom = z
                            },
                            label = { Text("$z") },
                        )
                    }
                }

                HorizontalDivider()
                val estText = String.format(Locale.forLanguageTag("ru-RU"), "%.1f МБ", estimate.estimatedMb)
                Text(
                    text = "Фрагментов: ${estimate.tileCount} • Примерный объём: ~$estText",
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                if (estimate.exceedsCap) {
                    Text(
                        text = "Ограничение за один запуск: до ${OfflineTileDownloader.MAX_DOWNLOAD_TILES} фрагментов. Уменьшите отступ или максимальный уровень.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                }
            }
        },
        confirmButton = {
            Button(
                enabled = !progress.isRunning && !estimate.exceedsCap && estimate.tileCount > 0L,
                onClick = {
                    onStartDownload(baseBounds, chosenLayer, minZoom, clampedMaxZoom)
                },
            ) {
                Text("Начать загрузку")
            }
        },
        dismissButton = {
            OutlinedButton(onClick = onDismiss) {
                Text("Закрыть")
            }
        },
    )
}
