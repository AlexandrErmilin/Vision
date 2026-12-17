package com.vision.field.ui.home

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.Park
import androidx.compose.material.icons.filled.Storage
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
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
import com.vision.field.core.model.FolderListItem
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FolderBrowserScreen(
    state: HomeUiState,
    onSelectRoot: (String) -> Unit,
    onNavigateUp: () -> Unit,
    onOpenSubfolder: (String) -> Unit,
    onConfirmCurrentFolder: (String) -> Unit,
    onCloseBrowser: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    BackHandler(onBack = onCloseBrowser)

    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = {
                    IconButton(onClick = onCloseBrowser) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "Назад",
                        )
                    }
                },
                title = {
                    Text(
                        text = "Выбор папки проекта",
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
            )
        },
        bottomBar = {
            Surface(
                color = MaterialTheme.colorScheme.surface,
                tonalElevation = 3.dp,
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    val current = state.currentFolderSummary
                    if (current != null && current.isVisionProject) {
                        Surface(
                            color = extra.successContainer,
                            shape = RoundedCornerShape(8.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    imageVector = Icons.Filled.Park,
                                    contentDescription = null,
                                    tint = extra.onSuccessContainer,
                                    modifier = Modifier.size(18.dp),
                                )
                                Spacer(Modifier.width(8.dp))
                                Text(
                                    text = "Распознан проект Vision • фото: ${current.photoCount}, облака: ${current.totalCloudCount}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = extra.onSuccessContainer,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                        }
                    }
                    Button(
                        onClick = {
                            if (state.browsingPath.isNotBlank()) {
                                onConfirmCurrentFolder(state.browsingPath)
                            }
                        },
                        enabled = state.browsingPath.isNotBlank() && !state.isBusy,
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = metrics.minButtonHeight),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.CheckCircle,
                            contentDescription = null,
                            modifier = Modifier.size(metrics.iconSize),
                        )
                        Spacer(Modifier.width(8.dp))
                        Text("Открыть эту папку")
                    }
                }
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            if (state.isBusy) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }

            // Переключатель доступных накопителей (Внутренняя память / SD-карта / USB)
            if (state.storageRoots.isNotEmpty()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = metrics.cardPadding, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    state.storageRoots.forEach { root ->
                        val isCurrentRoot = state.browsingPath.startsWith(root.path)
                        FilterChip(
                            selected = isCurrentRoot,
                            onClick = { onSelectRoot(root.path) },
                            leadingIcon = {
                                Icon(
                                    imageVector = Icons.Filled.Storage,
                                    contentDescription = null,
                                    modifier = Modifier.size(18.dp),
                                )
                            },
                            label = { Text(root.label) },
                        )
                    }
                }
            }

            // Текущий путь + кнопка вверх
            Card(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = metrics.cardPadding),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
                border = BorderStroke(metrics.borderWidth, extra.cardBorder),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = state.browsingPath.ifBlank { "—" },
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.weight(1f),
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.width(8.dp))
                    OutlinedButton(
                        onClick = onNavigateUp,
                        enabled = state.canNavigateUp && !state.isBusy,
                        modifier = Modifier.heightIn(min = 42.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.ArrowUpward,
                            contentDescription = "На уровень выше",
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                        Text("Вверх")
                    }
                }
            }

            Spacer(Modifier.size(8.dp))

            // Список подпапок
            if (state.subfolders.isEmpty() && !state.isBusy) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(metrics.cardPadding),
                ) {
                    Text(
                        text = "В этой папке нет вложенных каталогов. Вы можете нажать «Открыть эту папку» внизу экрана.",
                        style = MaterialTheme.typography.bodyLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(
                        start = metrics.cardPadding,
                        end = metrics.cardPadding,
                        bottom = metrics.cardPadding,
                    ),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(state.subfolders, key = { it.path }) { folder ->
                        FolderItemCard(
                            item = folder,
                            onClick = { onOpenSubfolder(folder.path) },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun FolderItemCard(
    item: FolderListItem,
    onClick: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        colors = CardDefaults.cardColors(
            containerColor = if (item.isVisionProject) extra.successContainer
            else MaterialTheme.colorScheme.surface,
        ),
        border = BorderStroke(metrics.borderWidth, extra.cardBorder),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(metrics.cardPadding),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                imageVector = if (item.isVisionProject) Icons.Filled.Park else Icons.Filled.Folder,
                contentDescription = null,
                tint = if (item.isVisionProject) extra.onSuccessContainer else MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(metrics.iconSize),
            )
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = item.name,
                    style = MaterialTheme.typography.titleMedium,
                    color = if (item.isVisionProject) extra.onSuccessContainer
                    else MaterialTheme.colorScheme.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (item.isVisionProject) {
                    val parts = buildList {
                        if (item.hasTables) add("таблицы")
                        if (item.photoCount > 0) add("фото: ${item.photoCount}")
                        if (item.cloudCount > 0) add("облака: ${item.cloudCount}")
                    }
                    Text(
                        text = "Проект Vision" + if (parts.isNotEmpty()) " (${parts.joinToString(", ")})" else "",
                        style = MaterialTheme.typography.bodyMedium,
                        color = extra.onSuccessContainer,
                    )
                }
            }
        }
    }
}
