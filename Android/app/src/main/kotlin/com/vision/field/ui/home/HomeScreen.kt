package com.vision.field.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BrightnessHigh
import androidx.compose.material.icons.filled.DarkMode
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.FolderOpen
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material.icons.filled.Security
import androidx.compose.material.icons.filled.Storage
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.BuildConfig
import com.vision.field.core.model.RecentProjectEntry
import com.vision.field.core.storage.StorageAccessMode
import com.vision.field.ui.theme.AppThemeMode
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun HomeScreen(
    state: HomeUiState,
    onRequestStoragePermission: () -> Unit,
    onOpenFolderBrowser: () -> Unit,
    onOpenRecent: (RecentProjectEntry) -> Unit,
    onRemoveRecent: (String) -> Unit,
    onCycleTheme: () -> Unit,
    onToggleGloveMode: () -> Unit,
    onDismissError: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(
                            text = "Vision Полевой",
                            style = MaterialTheme.typography.titleLarge,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = "Версия ${BuildConfig.VERSION_NAME}",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
                actions = {
                    OutlinedButton(
                        onClick = onCycleTheme,
                        modifier = Modifier.heightIn(min = 42.dp).padding(end = 6.dp),
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                    ) {
                        Icon(
                            imageVector = when (state.themeMode) {
                                AppThemeMode.SUNLIGHT -> Icons.Filled.BrightnessHigh
                                AppThemeMode.LIGHT -> Icons.Filled.LightMode
                                AppThemeMode.DARK -> Icons.Filled.DarkMode
                            },
                            contentDescription = "Сменить тему",
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(Modifier.width(6.dp))
                        Text(
                            text = when (state.themeMode) {
                                AppThemeMode.SUNLIGHT -> "Солнце"
                                AppThemeMode.LIGHT -> "Светлая"
                                AppThemeMode.DARK -> "Тёмная"
                            },
                            maxLines = 1,
                        )
                    }
                },
            )
        },
    ) { innerPadding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
            contentPadding = PaddingValues(metrics.cardPadding),
            verticalArrangement = Arrangement.spacedBy(metrics.itemSpacing),
        ) {
            if (state.errorMessage != null) {
                item {
                    Card(
                        colors = CardDefaults.cardColors(
                            containerColor = MaterialTheme.colorScheme.errorContainer,
                            contentColor = MaterialTheme.colorScheme.onErrorContainer,
                        ),
                        border = BorderStroke(metrics.borderWidth, MaterialTheme.colorScheme.error),
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(metrics.cardPadding),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = state.errorMessage,
                                style = MaterialTheme.typography.bodyLarge,
                                modifier = Modifier.weight(1f),
                            )
                            OutlinedButton(onClick = onDismissError) {
                                Text("Понятно")
                            }
                        }
                    }
                }
            }

            // Панель быстрых полевых настроек отображения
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
                            text = "Оформление для работы в поле",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        Text(
                            text = "${state.themeMode.titleRu}: ${state.themeMode.descriptionRu}",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            FilterChip(
                                selected = state.gloveMode,
                                onClick = onToggleGloveMode,
                                leadingIcon = {
                                    Icon(
                                        imageVector = Icons.Filled.PanTool,
                                        contentDescription = null,
                                        modifier = Modifier.size(18.dp),
                                    )
                                },
                                label = {
                                    Text(
                                        if (state.gloveMode) "Крупные кнопки (перчатки): ВКЛ"
                                        else "Крупные кнопки (перчатки): ВЫКЛ"
                                    )
                                },
                            )
                        }
                    }
                }
            }

            // Блок разрешения на доступ к файлам проекта
            if (!state.hasStoragePermission) {
                item {
                    Card(
                        colors = CardDefaults.cardColors(
                            containerColor = extra.warningContainer,
                            contentColor = extra.onWarningContainer,
                        ),
                        border = BorderStroke(2.dp, extra.onWarningContainer),
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(metrics.cardPadding),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Icon(
                                    imageVector = Icons.Filled.Security,
                                    contentDescription = null,
                                    modifier = Modifier.size(metrics.iconSize),
                                )
                                Spacer(Modifier.width(8.dp))
                                Text(
                                    text = "Требуется доступ к памяти устройства",
                                    style = MaterialTheme.typography.titleMedium,
                                )
                            }
                            Text(
                                text = if (state.storageAccessMode == StorageAccessMode.MANAGE_ALL_FILES) {
                                    "Для прямой работы с таблицами, фотографиями, картами и папками разделов без лишнего копирования разрешите приложению доступ ко всем файлам."
                                } else {
                                    "Для чтения и сохранения проектов Vision на внутреннем накопителе и SD-карте разрешите доступ к хранилищу устройства."
                                },
                                style = MaterialTheme.typography.bodyLarge,
                            )
                            Button(
                                onClick = onRequestStoragePermission,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .heightIn(min = metrics.minButtonHeight),
                            ) {
                                Text("Предоставить доступ к файлам")
                            }
                        }
                    }
                }
            }

            // Главная кнопка выбора папки проекта + список доступных накопителей
            item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(metrics.cardPadding),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Text(
                            text = "Открытие проекта Vision",
                            style = MaterialTheme.typography.titleMedium,
                        )
                        Text(
                            text = "Выберите папку проекта, скопированную с компьютера. Файлы облаков точек (.las / .laz) сохраняются в своих папках и не отрисовываются на экране.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (state.storageRoots.isNotEmpty()) {
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                state.storageRoots.forEach { root ->
                                    Surface(
                                        color = extra.badgeBg,
                                        shape = RoundedCornerShape(8.dp),
                                    ) {
                                        Row(
                                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Icon(
                                                imageVector = Icons.Filled.Storage,
                                                contentDescription = null,
                                                modifier = Modifier.size(16.dp),
                                                tint = extra.badgeText,
                                            )
                                            Spacer(Modifier.width(6.dp))
                                            Text(
                                                text = "${root.label} (${formatGigabytesRu(root.freeBytes)} свободно)",
                                                style = MaterialTheme.typography.bodyMedium,
                                                color = extra.badgeText,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                        Button(
                            onClick = onOpenFolderBrowser,
                            enabled = state.hasStoragePermission,
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = metrics.minButtonHeight),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = MaterialTheme.colorScheme.primary,
                                contentColor = MaterialTheme.colorScheme.onPrimary,
                            ),
                        ) {
                            Icon(
                                imageVector = Icons.Filled.FolderOpen,
                                contentDescription = null,
                                modifier = Modifier.size(metrics.iconSize),
                            )
                            Spacer(Modifier.width(8.dp))
                            Text("Выбрать папку проекта")
                        }
                    }
                }
            }

            // Недавние проекты
            item {
                Text(
                    text = "Недавние проекты",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }

            if (state.recentProjects.isEmpty()) {
                item {
                    Card(
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                    ) {
                        Text(
                            text = "Пока нет открытых проектов. Нажмите «Выбрать папку проекта» и укажите каталог участка.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(metrics.cardPadding),
                        )
                    }
                }
            } else {
                items(state.recentProjects, key = { it.folderPath }) { recent ->
                    RecentProjectCard(
                        entry = recent,
                        onClick = { onOpenRecent(recent) },
                        onRemove = { onRemoveRecent(recent.folderPath) },
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RecentProjectCard(
    entry: RecentProjectEntry,
    onClick: () -> Unit,
    onRemove: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(metrics.cardPadding),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text(
                    text = entry.folderName,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = entry.folderPath,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    if (entry.hasCsv) FormatBadge("CSV")
                    if (entry.hasXlsx) FormatBadge("XLSX")
                    if (entry.hasGpkg) FormatBadge("GPKG")
                    FormatBadge("Фото: ${entry.photoCount}")
                    if (entry.cloudCount > 0) FormatBadge("Облака: ${entry.cloudCount}")
                }
                if (entry.lastOpenedEpochMs > 0L) {
                    Text(
                        text = "Открыт: ${formatDateTimeRu(entry.lastOpenedEpochMs)}",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            IconButton(
                onClick = onRemove,
                modifier = Modifier.size(metrics.minButtonHeight),
            ) {
                Icon(
                    imageVector = Icons.Filled.DeleteOutline,
                    contentDescription = "Убрать из недавних",
                )
            }
        }
    }
}

@Composable
internal fun FormatBadge(text: String) {
    val extra = LocalVisionExtraColors.current
    Surface(
        color = extra.badgeBg,
        shape = RoundedCornerShape(6.dp),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = extra.badgeText,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
        )
    }
}

internal fun formatGigabytesRu(bytes: Long): String {
    if (bytes <= 0L) return "0 ГБ"
    val gb = bytes.toDouble() / (1024.0 * 1024.0 * 1024.0)
    return if (gb >= 1.0) {
        String.format(Locale("ru", "RU"), "%.1f ГБ", gb)
    } else {
        val mb = bytes.toDouble() / (1024.0 * 1024.0)
        String.format(Locale("ru", "RU"), "%.0f МБ", mb)
    }
}

private fun formatDateTimeRu(epochMs: Long): String {
    return runCatching {
        val sdf = SimpleDateFormat("dd.MM.yyyy HH:mm", Locale("ru", "RU"))
        sdf.format(Date(epochMs))
    }.getOrDefault("")
}
