package com.vision.field.ui.workspace

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.FormatListNumbered
import androidx.compose.material.icons.filled.LockOpen
import androidx.compose.material.icons.filled.SdCard
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.data.crs.ProjectCoordinatesResult
import com.vision.field.ui.home.FormatBadge
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import java.util.Locale

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun OverviewPane(
    project: ProjectFolderSummary,
    tableData: ProjectTableData?,
    coordinatesResult: ProjectCoordinatesResult?,
    trashCount: Int,
    writeAccessLabel: String,
    needsSdCardGrant: Boolean,
    isTabletLayout: Boolean,
    onRequestSdGrant: () -> Unit,
    onOpenCrsPicker: () -> Unit,
    onOpenTrashChecks: () -> Unit,
    onRenumberProject: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current
    var showRenumberConfirm by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(metrics.cardPadding),
        verticalArrangement = Arrangement.spacedBy(metrics.itemSpacing),
    ) {
        item {
            Card(
                colors = CardDefaults.cardColors(
                    containerColor = if (project.isVisionProject) extra.successContainer
                    else extra.warningContainer,
                ),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = if (project.isVisionProject) {
                            "Проект загружен (${if (isTabletLayout) "планшетная компоновка" else "телефонная компоновка"})"
                        } else {
                            "В этой папке пока не найдены таблицы, фото или папки разделов Vision"
                        },
                        style = MaterialTheme.typography.titleMedium,
                        color = if (project.isVisionProject) extra.onSuccessContainer else extra.onWarningContainer,
                    )
                    Text(
                        text = project.folderPath,
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (project.isVisionProject) extra.onSuccessContainer else extra.onWarningContainer,
                    )
                }
            }
        }

        // Карточка режима записи на накопитель / SD-карту
        item {
            Card(
                colors = CardDefaults.cardColors(
                    containerColor = if (needsSdCardGrant) extra.warningContainer
                    else MaterialTheme.colorScheme.surface,
                ),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.Filled.SdCard,
                            contentDescription = null,
                            tint = if (needsSdCardGrant) extra.onWarningContainer else MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(22.dp),
                        )
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = "Режим записи: ${writeAccessLabel.ifBlank { "Проверка..." }}",
                            style = MaterialTheme.typography.titleMedium,
                            color = if (needsSdCardGrant) extra.onWarningContainer else MaterialTheme.colorScheme.onSurface,
                        )
                    }
                    if (needsSdCardGrant) {
                        Text(
                            text = "Папка проекта открыта со съёмной SD-карты. Чтобы сохранять таблицы, фотографии, перенумерацию и корзину на Android 7–10, предоставьте разрешение на карту памяти.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = extra.onWarningContainer,
                        )
                        Button(
                            onClick = onRequestSdGrant,
                            modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                        ) {
                            Icon(Icons.Filled.LockOpen, contentDescription = null)
                            Spacer(Modifier.width(8.dp))
                            Text("Разрешить запись на карту памяти")
                        }
                    }
                }
            }
        }

        if (coordinatesResult != null) {
            item {
                CrsStatusCard(
                    coordinatesResult = coordinatesResult,
                    onOpenCrsPicker = onOpenCrsPicker,
                )
            }
        }

        if (tableData != null) {
            item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(metrics.cardPadding),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text("Загруженная таблица", style = MaterialTheme.typography.titleMedium)
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            FormatBadge("Строк: ${tableData.rows.size}")
                            FormatBadge("Столбцов: ${tableData.columns.size}")
                            if (tableData.extraColumns.isNotEmpty()) {
                                FormatBadge("Доп. столбцов: ${tableData.extraColumns.size}")
                            }
                            tableData.crsInfo?.let { crs ->
                                FormatBadge("СК: ${crs.organization}:${crs.orgCoordsysId} (${crs.srsName})")
                            }
                        }
                        if (tableData.extraColumns.isNotEmpty()) {
                            Text(
                                text = "Сохраняемые доп. столбцы: ${tableData.extraColumns.joinToString(", ")}",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        OutlinedButton(
                            onClick = onOpenTrashChecks,
                            modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                            border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                        ) {
                            Icon(Icons.Filled.DeleteOutline, contentDescription = null)
                            Spacer(Modifier.width(8.dp))
                            Text("Корзина: $trashCount")
                        }
                    }
                }
            }
        }

        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("Файлы проекта на диске", style = MaterialTheme.typography.titleMedium)
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        FormatBadge(if (project.hasCsv) "CSV: ${project.csvFileNames.joinToString()}" else "CSV: нет")
                        FormatBadge(if (project.hasXlsx) "XLSX: ${project.xlsxFileNames.joinToString()}" else "XLSX: нет")
                        FormatBadge(if (project.hasGpkg) "GPKG: ${project.gpkgFileNames.joinToString()}" else "GPKG: нет")
                    }
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        FormatBadge("Фотографии: ${project.photoCount}")
                        FormatBadge("Готовые маски: ${project.maskCount}")
                        FormatBadge(if (project.hasCameraMeta) "camera_meta.json: есть" else "camera_meta.json: нет")
                        FormatBadge(if (project.hasDropdownChoices) "Справочник проекта: есть" else "Справочник: встроенный (198 пород)")
                        if (project.hasBasemapsDir) FormatBadge("Папка basemaps/: есть")
                    }
                }
            }
        }

        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = "Папки разделов (.las / .laz не отрисовываются)",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        text = "Файлы облаков точек остаются нетронутыми на накопителе и участвуют только в подсчёте, переносе разделов и перенумерации. Всего файлов облаков: ${project.totalCloudCount}.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    VisionObjectClass.entries.forEach { cls ->
                        val cnt = project.cloudCountsByClass[cls] ?: 0
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(12.dp)
                                    .clip(CircleShape)
                                    .background(Color(cls.colorArgb)),
                            )
                            Spacer(Modifier.width(10.dp))
                            Text(
                                text = "${cls.displayNameRu} (${cls.folderName}/)",
                                style = MaterialTheme.typography.bodyLarge,
                                modifier = Modifier.weight(1f),
                            )
                            Text(
                                text = "$cnt шт.",
                                style = MaterialTheme.typography.bodyLarge,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                    OutlinedButton(
                        onClick = { showRenumberConfirm = true },
                        enabled = tableData != null && tableData.rows.isNotEmpty(),
                        modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                    ) {
                        Icon(Icons.Filled.FormatListNumbered, contentDescription = null)
                        Spacer(Modifier.width(8.dp))
                        Text("Перенумеровать проект без пропусков")
                    }
                }
            }
        }
    }

    if (showRenumberConfirm) {
        AlertDialog(
            onDismissRequest = { showRenumberConfirm = false },
            title = { Text("Перенумеровать проект?") },
            text = {
                Text(
                    "Все объекты, их .las/.laz файлы (без изменения содержимого), фотографии, готовые маски и camera_meta.json будут упорядочены по порядку t_0001.., b_0001.. с сохранением CSV, Excel и GeoPackage."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showRenumberConfirm = false
                        onRenumberProject()
                    },
                ) {
                    Text("Выполнить")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { showRenumberConfirm = false }) {
                    Text("Отмена")
                }
            },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CrsStatusCard(
    coordinatesResult: ProjectCoordinatesResult,
    onOpenCrsPicker: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    Card(
        colors = CardDefaults.cardColors(
            containerColor = if (coordinatesResult.needsManualCrsSelection) extra.warningContainer
            else MaterialTheme.colorScheme.surface,
        ),
        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(metrics.cardPadding),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                text = "Геопривязка и система координат",
                style = MaterialTheme.typography.titleMedium,
                color = if (coordinatesResult.needsManualCrsSelection) extra.onWarningContainer
                else MaterialTheme.colorScheme.onSurface,
            )
            Text(
                text = coordinatesResult.effectiveCrsLabel,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.SemiBold,
                color = if (coordinatesResult.needsManualCrsSelection) extra.onWarningContainer
                else MaterialTheme.colorScheme.onSurface,
            )
            if (coordinatesResult.needsManualCrsSelection) {
                Text(
                    text = "В таблице заполнены метрические координаты X, Y, но широта и долгота WGS84 не заданы. Выберите зону UTM, Пулково-42, МСК или укажите параметры PROJ.4.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = extra.onWarningContainer,
                )
            }
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                FormatBadge("Точек WGS84: ${coordinatesResult.resolvedCount}")
                if (coordinatesResult.missingCount > 0) {
                    FormatBadge("Без координат: ${coordinatesResult.missingCount}")
                }
                if (coordinatesResult.isManualOverride) {
                    FormatBadge("Выбрана вручную")
                }
                coordinatesResult.bounds?.let { b ->
                    FormatBadge(
                        String.format(
                            Locale("ru", "RU"),
                            "Центр: %.5f°, %.5f°",
                            b.centerLat,
                            b.centerLon,
                        )
                    )
                }
            }
            OutlinedButton(
                onClick = onOpenCrsPicker,
                modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Text(
                    if (coordinatesResult.needsManualCrsSelection) "Выбрать систему координат"
                    else "Изменить систему координат"
                )
            }
        }
    }
}
