package com.vision.field.ui.map

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CenterFocusStrong
import androidx.compose.material.icons.filled.CloudDownload
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.Layers
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.map.LocalMapOverlay
import com.vision.field.data.map.MapBaseLayer
import com.vision.field.data.map.MarkerColorMode
import com.vision.field.ui.theme.LocalVisionExtraColors
import java.util.Locale
import kotlin.math.roundToInt

/**
 * Диалог настройки подложек, раскраски точек и локальных слоёв (.mbtiles, GeoTIFF).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MapLayersDialog(
    selectedBaseLayer: MapBaseLayer,
    markerColorMode: MarkerColorMode,
    clusteringEnabled: Boolean,
    labelsEnabled: Boolean,
    localOverlays: List<LocalMapOverlay>,
    cacheSizeBytes: Long,
    onSelectBaseLayer: (MapBaseLayer) -> Unit,
    onSelectColorMode: (MarkerColorMode) -> Unit,
    onToggleClustering: (Boolean) -> Unit,
    onToggleLabels: (Boolean) -> Unit,
    onToggleOverlay: (id: String, enabled: Boolean) -> Unit,
    onChangeOverlayOpacity: (id: String, opacity: Float) -> Unit,
    onCenterOnOverlay: (GeoBounds) -> Unit,
    onPickOverlayFile: () -> Unit,
    onOpenOfflineDownload: () -> Unit,
    onClearTileStorage: () -> Unit,
    onDismiss: () -> Unit,
) {
    val extra = LocalVisionExtraColors.current

    AlertDialog(
        onDismissRequest = onDismiss,
        icon = {
            Icon(
                imageVector = Icons.Filled.Layers,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
            )
        },
        title = { Text("Слои и оформление карты") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 420.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    text = "Базовая подложка",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    MapBaseLayer.entries.forEach { layer ->
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onSelectBaseLayer(layer) }
                                .padding(vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(
                                selected = selectedBaseLayer == layer,
                                onClick = { onSelectBaseLayer(layer) },
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(
                                text = layer.titleRu,
                                style = MaterialTheme.typography.bodyLarge,
                            )
                        }
                    }
                }

                HorizontalDivider()
                Text(
                    text = "Раскраска точек участка",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    MarkerColorMode.entries.forEach { mode ->
                        FilterChip(
                            selected = markerColorMode == mode,
                            onClick = { onSelectColorMode(mode) },
                            label = { Text(mode.titleRu) },
                        )
                    }
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = "Группировка на мелком масштабе",
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.weight(1f),
                    )
                    Switch(
                        checked = clusteringEnabled,
                        onCheckedChange = onToggleClustering,
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = "Подписи объектов при приближении",
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.weight(1f),
                    )
                    Switch(
                        checked = labelsEnabled,
                        onCheckedChange = onToggleLabels,
                    )
                }

                HorizontalDivider()
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = "Локальные карты (.mbtiles, GeoTIFF)",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedButton(onClick = onPickOverlayFile) {
                        Icon(
                            imageVector = Icons.Filled.Add,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                        Text("Файл")
                    }
                }

                if (localOverlays.isEmpty()) {
                    Text(
                        text = "В папке проекта (basemaps/, ortho/) подложки не найдены. Нажмите «Файл», чтобы подключить .mbtiles или .tif с устройства.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    localOverlays.forEach { overlay ->
                        Surface(
                            shape = MaterialTheme.shapes.small,
                            border = BorderStroke(1.dp, extra.cardBorder),
                            color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.4f),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(
                                modifier = Modifier.padding(8.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            text = overlay.displayName,
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = FontWeight.SemiBold,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                        Text(
                                            text = "${overlay.kind.titleRu} • ${overlay.detailsRu}",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                    if (overlay.bounds != null) {
                                        IconButton(
                                            onClick = {
                                                onCenterOnOverlay(overlay.bounds)
                                                onDismiss()
                                            },
                                            modifier = Modifier.size(34.dp),
                                        ) {
                                            Icon(
                                                imageVector = Icons.Filled.CenterFocusStrong,
                                                contentDescription = "Показать границы слоя",
                                                modifier = Modifier.size(18.dp),
                                            )
                                        }
                                    }
                                    Switch(
                                        checked = overlay.enabled,
                                        onCheckedChange = { checked -> onToggleOverlay(overlay.id, checked) },
                                    )
                                }
                                if (overlay.enabled) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = "Непрозрачность: ${(overlay.opacity * 100f).roundToInt()}%",
                                            style = MaterialTheme.typography.bodySmall,
                                            modifier = Modifier.width(126.dp),
                                        )
                                        Slider(
                                            value = overlay.opacity,
                                            onValueChange = { onChangeOverlayOpacity(overlay.id, it) },
                                            valueRange = 0.15f..1.0f,
                                            modifier = Modifier.weight(1f),
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                HorizontalDivider()
                Text(
                    text = "Автономная работа без сети",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "Сохранено на устройстве: ${formatMegabytesRu(cacheSizeBytes)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Button(
                        onClick = {
                            onDismiss()
                            onOpenOfflineDownload()
                        },
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.CloudDownload,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(Modifier.width(6.dp))
                        Text("Скачать участок", maxLines = 1)
                    }
                    if (cacheSizeBytes > 0L) {
                        OutlinedButton(onClick = onClearTileStorage) {
                            Icon(
                                imageVector = Icons.Filled.DeleteOutline,
                                contentDescription = "Очистить сохранённую карту",
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
            }
        },
        confirmButton = {
            Button(onClick = onDismiss) {
                Text("Готово")
            }
        },
    )
}

private fun formatMegabytesRu(bytes: Long): String {
    if (bytes <= 0L) return "0 МБ"
    val mb = bytes.toDouble() / (1024.0 * 1024.0)
    return if (mb < 0.1) {
        val kb = (bytes.toDouble() / 1024.0).roundToInt().coerceAtLeast(1)
        "$kb КБ"
    } else {
        String.format(Locale.forLanguageTag("ru-RU"), "%.1f МБ", mb)
    }
}
