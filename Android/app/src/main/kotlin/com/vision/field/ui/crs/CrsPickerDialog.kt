package com.vision.field.ui.crs

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoFixHigh
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.util.RussianTextUtils
import com.vision.field.data.crs.CrsCatalog
import com.vision.field.data.crs.CrsTransformer
import com.vision.field.ui.home.FormatBadge
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import java.util.Locale

@Composable
fun CrsPickerDialog(
    tableData: ProjectTableData?,
    currentOverrideSpec: String?,
    onApplyOverride: (String?) -> Unit,
    onDismiss: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    var searchQuery by remember { mutableStateOf("") }
    val initialCustomProj4 = remember(currentOverrideSpec) {
        if (currentOverrideSpec?.startsWith(CrsTransformer.OVERRIDE_PREFIX_PROJ4) == true) {
            currentOverrideSpec.removePrefix(CrsTransformer.OVERRIDE_PREFIX_PROJ4)
        } else {
            ""
        }
    }
    var customProj4 by remember { mutableStateOf(initialCustomProj4) }

    val sampleXy = remember(tableData) {
        findSampleXy(tableData)
    }

    val customEval = remember(customProj4, sampleXy) {
        val raw = customProj4.trim()
        if (raw.isEmpty()) {
            null to null
        } else {
            try {
                val tr = CrsTransformer.fromProj4String(raw, "Проверка параметров")
                val pt = sampleXy?.let { (x, y) -> tr.toWgs84(x, y) }
                val preview = if (pt != null) {
                    String.format(Locale("ru", "RU"), "Пробный пересчёт: %.6f°, %.6f°", pt.lat, pt.lon)
                } else {
                    "Параметры корректны"
                }
                preview to null
            } catch (ex: Exception) {
                null to (ex.message ?: "Не удалось распознать строку PROJ.4")
            }
        }
    }

    val filteredPresets = remember(searchQuery) {
        CrsCatalog.search(searchQuery)
    }

    val selectedPresetId = remember(currentOverrideSpec) {
        if (currentOverrideSpec?.startsWith(CrsTransformer.OVERRIDE_PREFIX_PRESET) == true) {
            currentOverrideSpec.removePrefix(CrsTransformer.OVERRIDE_PREFIX_PRESET)
        } else {
            null
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Система координат проекта") },
        text = {
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (sampleXy != null) {
                    Text(
                        text = "Образец координат в проекте: X = ${RussianTextUtils.formatCanonicalDouble(sampleXy.first)}, Y = ${RussianTextUtils.formatCanonicalDouble(sampleXy.second)}",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }

                // Сброс к автоопределению из GeoPackage / Lat-Lon
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { onApplyOverride(null) },
                    colors = CardDefaults.cardColors(
                        containerColor = if (currentOverrideSpec == null) extra.successContainer
                        else MaterialTheme.colorScheme.surfaceVariant,
                    ),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            imageVector = Icons.Filled.AutoFixHigh,
                            contentDescription = null,
                            modifier = Modifier.size(20.dp),
                        )
                        Spacer(Modifier.width(8.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Автоопределение из проекта",
                                style = MaterialTheme.typography.bodyLarge,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Text(
                                text = "Использовать СК из GeoPackage или столбцов Широта / Долгота",
                                style = MaterialTheme.typography.bodyMedium,
                            )
                        }
                        if (currentOverrideSpec == null) {
                            Icon(imageVector = Icons.Filled.Check, contentDescription = "Выбрано")
                        }
                    }
                }

                OutlinedTextField(
                    value = searchQuery,
                    onValueChange = { searchQuery = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    trailingIcon = {
                        if (searchQuery.isNotEmpty()) {
                            IconButton(onClick = { searchQuery = "" }) {
                                Icon(Icons.Filled.Clear, contentDescription = "Очистить")
                            }
                        }
                    },
                    placeholder = { Text("Поиск: UTM 36, МСК-78, Пулково, 28406...") },
                )

                LazyColumn(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(220.dp),
                    contentPadding = PaddingValues(vertical = 2.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    items(filteredPresets, key = { it.id }) { preset ->
                        val isSelected = selectedPresetId == preset.id
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    onApplyOverride(CrsTransformer.OVERRIDE_PREFIX_PRESET + preset.id)
                                },
                            colors = CardDefaults.cardColors(
                                containerColor = if (isSelected) extra.successContainer
                                else MaterialTheme.colorScheme.surface,
                            ),
                            border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 10.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = preset.titleRu,
                                        style = MaterialTheme.typography.bodyLarge,
                                        fontWeight = FontWeight.SemiBold,
                                        maxLines = 2,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        FormatBadge(preset.categoryRu)
                                        FormatBadge(preset.codeLabel)
                                    }
                                }
                                if (isSelected) {
                                    Icon(imageVector = Icons.Filled.Check, contentDescription = "Выбрано")
                                }
                            }
                        }
                    }
                }

                // Ручной ввод строки PROJ.4 для редких местных систем координат
                OutlinedTextField(
                    value = customProj4,
                    onValueChange = { customProj4 = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Своя строка PROJ.4 (необязательно)") },
                    placeholder = { Text("+proj=tmerc +lat_0=0 +lon_0=30 +k=1 ...") },
                    singleLine = true,
                    isError = customEval.second != null,
                )
                customEval.first?.let { okText ->
                    Text(
                        text = okText,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.secondary,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                customEval.second?.let { errText ->
                    Text(
                        text = errText,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
            }
        },
        confirmButton = {
            if (customProj4.trim().isNotEmpty()) {
                Button(
                    onClick = {
                        onApplyOverride(CrsTransformer.OVERRIDE_PREFIX_PROJ4 + customProj4.trim())
                    },
                    enabled = customEval.second == null,
                    modifier = Modifier.heightIn(min = 42.dp),
                ) {
                    Text("Применить PROJ.4")
                }
            } else {
                OutlinedButton(onClick = onDismiss) {
                    Text("Закрыть")
                }
            }
        },
        dismissButton = {
            if (customProj4.trim().isNotEmpty()) {
                OutlinedButton(onClick = onDismiss) {
                    Text("Отмена")
                }
            }
        },
    )
}

private fun findSampleXy(tableData: ProjectTableData?): Pair<Double, Double>? {
    val rows = tableData?.rows ?: return null
    for (row in rows) {
        val g = row.geometry
        if (g != null && !g.isEmpty && g.x != null && g.y != null) {
            return g.x to g.y
        }
        val xv = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("X"))
        val yv = RussianTextUtils.parseFiniteDoubleOrNull(row.getField("Y"))
        if (xv != null && yv != null && (xv != 0.0 || yv != 0.0)) {
            return xv to yv
        }
    }
    return null
}
