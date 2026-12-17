package com.vision.field.ui.trash

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.FactCheck
import androidx.compose.material.icons.filled.DeleteSweep
import androidx.compose.material.icons.filled.RestoreFromTrash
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.vision.field.data.project.ProjectTrashManager
import com.vision.field.data.project.TrashEntry
import com.vision.field.ui.home.FormatBadge
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics

/**
 * Панель управления корзиной проекта (.vision_trash) внутри вкладки «Проверка».
 * Позволяет безопасно восстановить удалённые объекты, фотографии и геометрию в 1 касание.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ProjectTrashPanel(
    trashEntries: List<TrashEntry>,
    onRestoreEntry: (entryId: String) -> Unit,
    onEmptyTrash: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current
    var showEmptyConfirm by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(metrics.cardPadding),
        verticalArrangement = Arrangement.spacedBy(metrics.itemSpacing),
    ) {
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
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.FactCheck,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(26.dp),
                        )
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = "Корзина проекта (.vision_trash)",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    Text(
                        text = "Удалённые в поле объекты, облака точек (.las/.laz) и снимки сохраняются здесь вместе со строкой таблицы и координатами до окончательной очистки. Полная проверка целостности проекта и выгрузка отчёта появятся на Этапе 10.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        FormatBadge("В корзине: ${trashEntries.size}")
                        if (trashEntries.isNotEmpty()) {
                            OutlinedButton(
                                onClick = { showEmptyConfirm = true },
                                modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                            ) {
                                Icon(Icons.Filled.DeleteSweep, contentDescription = null)
                                Spacer(Modifier.width(6.dp))
                                Text("Очистить корзину")
                            }
                        }
                    }
                }
            }
        }

        if (trashEntries.isEmpty()) {
            item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.RestoreFromTrash,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(40.dp),
                        )
                        Text(
                            text = "Корзина пуста",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        Text(
                            text = "Если вы удалите ошибочный объект или неудачный снимок, его можно будет сразу вернуть отсюда.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        } else {
            items(trashEntries, key = { it.id }) { entry ->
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
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = if (entry.kind == ProjectTrashManager.KIND_PHOTO) {
                                        "Снимок объекта ${entry.fileName.ifBlank { entry.id }}"
                                    } else {
                                        entry.fileName.ifBlank { entry.id }
                                    },
                                    style = MaterialTheme.typography.titleMedium,
                                    fontWeight = FontWeight.Bold,
                                )
                                Text(
                                    text = "${entry.lifeForm.ifBlank { "Раздел не указан" }} • ${entry.species.ifBlank { "порода не указана" }}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Button(
                                onClick = { onRestoreEntry(entry.id) },
                                modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                            ) {
                                Icon(Icons.Filled.RestoreFromTrash, contentDescription = null)
                                Spacer(Modifier.width(6.dp))
                                Text("Восстановить")
                            }
                        }
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            FormatBadge("Файлов: ${entry.movedFileCount}")
                            if (entry.hasLas) FormatBadge("Облако .las/.laz сохранено")
                            if (entry.photoCount > 0) FormatBadge("Фото: ${entry.photoCount}")
                            if (entry.deletedAtIso.isNotBlank()) FormatBadge("Удалено: ${entry.deletedAtIso}")
                        }
                    }
                }
            }
        }
    }

    if (showEmptyConfirm) {
        AlertDialog(
            onDismissRequest = { showEmptyConfirm = false },
            title = { Text("Очистить корзину проекта?") },
            text = {
                Text("Все файлы внутри «.vision_trash» (${trashEntries.size} зап.) будут удалены с накопителя без возможности восстановления.")
            },
            confirmButton = {
                Button(
                    onClick = {
                        showEmptyConfirm = false
                        onEmptyTrash()
                    },
                ) {
                    Text("Удалить навсегда")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { showEmptyConfirm = false }) {
                    Text("Отмена")
                }
            },
        )
    }
}
