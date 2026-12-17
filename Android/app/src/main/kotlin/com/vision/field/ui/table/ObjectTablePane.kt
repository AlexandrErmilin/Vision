package com.vision.field.ui.table

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.DriveFileMove
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.FormatListNumbered
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.core.util.RussianTextUtils
import com.vision.field.data.crs.ProjectCoordinatesResult
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import java.util.Locale

/**
 * Компактная таблица/список объектов проекта:
 * - верхняя панель занимает ровно 46 dp (сворачиваемый фильтр по разделам), оставляя >82% высоты под список;
 * - одно касание только выделяет строку (синхронизируя соседнее окно Фото / Карточка);
 * - кнопка «Править» или двойное касание открывает карточку, долгое касание — меню действий.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ObjectTablePane(
    tableData: ProjectTableData?,
    coordinatesResult: ProjectCoordinatesResult? = null,
    selectedRowId: Long? = null,
    onSelectRow: (Long) -> Unit,
    onOpenCardForRow: (Long) -> Unit,
    onOpenPhotoForRow: (Long) -> Unit,
    onChangeRowClass: (rowId: Long, targetClass: VisionObjectClass) -> Unit,
    onDeleteRowToTrash: (rowId: Long, renumberAfter: Boolean) -> Unit,
    onRenumberProject: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    if (tableData == null) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(metrics.cardPadding),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = "Табличные данные проекта ещё не загружены.",
                style = MaterialTheme.typography.bodyLarge,
            )
        }
        return
    }

    var searchQuery by remember(tableData.projectDir) { mutableStateOf("") }
    var classFilter by remember(tableData.projectDir) { mutableStateOf<VisionObjectClass?>(null) }
    var filtersExpanded by remember { mutableStateOf(false) }
    var overflowMenuOpen by remember { mutableStateOf(false) }
    var showRenumberConfirm by remember { mutableStateOf(false) }

    var contextRow by remember { mutableStateOf<ProjectObjectRow?>(null) }
    var moveClassTarget by remember { mutableStateOf<Pair<ProjectObjectRow, VisionObjectClass>?>(null) }
    var deleteTarget by remember { mutableStateOf<ProjectObjectRow?>(null) }
    var renumberAfterDelete by remember { mutableStateOf(false) }

    val classCounts = remember(tableData.rows) {
        val counts = LinkedHashMap<VisionObjectClass, Int>()
        for (r in tableData.rows) {
            val c = VisionObjectClass.detectFromFileName(r.fileName, default = null)
                ?: VisionObjectClass.detectFromLifeForm(r.lifeForm)
                ?: VisionObjectClass.TREE
            counts[c] = (counts[c] ?: 0) + 1
        }
        counts
    }

    val filteredRows = remember(tableData.rows, searchQuery, classFilter) {
        val q = RussianTextUtils.normalizeYo(searchQuery.trim()).lowercase(Locale.ROOT)
        tableData.rows.filter { r ->
            val cls = VisionObjectClass.detectFromFileName(r.fileName, default = null)
                ?: VisionObjectClass.detectFromLifeForm(r.lifeForm)
                ?: VisionObjectClass.TREE
            if (classFilter != null && cls != classFilter) return@filter false
            if (q.isEmpty()) return@filter true
            val haystack = RussianTextUtils.normalizeYo(
                "${r.fileName} ${r.lifeForm} ${r.species} ${r.status} ${r.comment}"
            ).lowercase(Locale.ROOT)
            q in haystack
        }
    }

    val listState = rememberLazyListState()
    LaunchedEffect(selectedRowId, filteredRows) {
        if (selectedRowId == null) return@LaunchedEffect
        val idx = filteredRows.indexOfFirst { it.rowId == selectedRowId }
        if (idx >= 0) {
            val isVisible = listState.layoutInfo.visibleItemsInfo.any { it.index == idx }
            if (!isVisible) {
                listState.animateScrollToItem(idx)
            }
        }
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val useWideTable = maxWidth >= 700.dp
        val sharedHScroll = rememberScrollState()

        Column(modifier = Modifier.fillMaxSize()) {
            // 1. Одна компактная верхняя строка 46 dp (поиск + фильтр + перенумерация)
            Surface(
                color = MaterialTheme.colorScheme.surface,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(46.dp),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, extra.cardBorder),
                        color = MaterialTheme.colorScheme.background,
                        modifier = Modifier
                            .weight(1f)
                            .height(36.dp),
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxSize()
                                .padding(horizontal = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                imageVector = Icons.Filled.Search,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(Modifier.width(6.dp))
                            Box(
                                modifier = Modifier.weight(1f),
                                contentAlignment = Alignment.CenterStart,
                            ) {
                                if (searchQuery.isEmpty()) {
                                    Text(
                                        text = "Поиск среди ${filteredRows.size} из ${tableData.rows.size}...",
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                BasicTextField(
                                    value = searchQuery,
                                    onValueChange = { searchQuery = it },
                                    singleLine = true,
                                    textStyle = MaterialTheme.typography.bodyMedium.copy(
                                        color = MaterialTheme.colorScheme.onBackground,
                                    ),
                                    cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                                    modifier = Modifier.fillMaxWidth(),
                                )
                            }
                            if (searchQuery.isNotEmpty()) {
                                IconButton(
                                    onClick = { searchQuery = "" },
                                    modifier = Modifier.size(28.dp),
                                ) {
                                    Icon(
                                        imageVector = Icons.Filled.Clear,
                                        contentDescription = "Очистить поиск",
                                        modifier = Modifier.size(16.dp),
                                    )
                                }
                            }
                        }
                    }

                    val activeFilterLabel = classFilter?.let { "${it.code} (${filteredRows.size})" } ?: "Все"
                    FilterChip(
                        selected = filtersExpanded || classFilter != null,
                        onClick = { filtersExpanded = !filtersExpanded },
                        leadingIcon = {
                            Icon(
                                imageVector = Icons.Filled.FilterList,
                                contentDescription = "Фильтр по разделам",
                                modifier = Modifier.size(16.dp),
                            )
                        },
                        label = { Text(activeFilterLabel, maxLines = 1) },
                        modifier = Modifier.height(34.dp),
                    )

                    Box {
                        IconButton(
                            onClick = { overflowMenuOpen = true },
                            modifier = Modifier.size(36.dp),
                        ) {
                            Icon(imageVector = Icons.Filled.MoreVert, contentDescription = "Действия с таблицей")
                        }
                        DropdownMenu(
                            expanded = overflowMenuOpen,
                            onDismissRequest = { overflowMenuOpen = false },
                        ) {
                            DropdownMenuItem(
                                text = { Text("Перенумеровать проект…") },
                                leadingIcon = { Icon(Icons.Filled.FormatListNumbered, contentDescription = null) },
                                enabled = tableData.rows.isNotEmpty(),
                                onClick = {
                                    overflowMenuOpen = false
                                    showRenumberConfirm = true
                                },
                            )
                        }
                    }
                }
            }

            AnimatedVisibility(visible = filtersExpanded) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f))
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = 8.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    FilterChip(
                        selected = classFilter == null,
                        onClick = { classFilter = null },
                        label = { Text("Все (${tableData.rows.size})") },
                        modifier = Modifier.height(32.dp),
                    )
                    VisionObjectClass.entries.forEach { cls ->
                        val cnt = classCounts[cls] ?: 0
                        if (cnt > 0) {
                            FilterChip(
                                selected = classFilter == cls,
                                onClick = { classFilter = if (classFilter == cls) null else cls },
                                label = { Text("${cls.pluralNameRu} ($cnt)") },
                                modifier = Modifier.height(32.dp),
                            )
                        }
                    }
                }
            }
            HorizontalDivider(color = extra.cardBorder.copy(alpha = 0.6f))

            if (useWideTable) {
                WideTableHeader(scrollState = sharedHScroll)
                HorizontalDivider(color = extra.cardBorder)
            }

            LazyColumn(
                state = listState,
                modifier = Modifier.fillMaxSize(),
                contentPadding = if (useWideTable) PaddingValues(bottom = 12.dp) else PaddingValues(6.dp),
                verticalArrangement = if (useWideTable) Arrangement.Top else Arrangement.spacedBy(5.dp),
            ) {
                itemsIndexed(filteredRows, key = { _, row -> row.rowId }) { index, row ->
                    val isSelected = row.rowId == selectedRowId
                    var showMoveSubmenu by remember(row.rowId) { mutableStateOf(false) }

                    Box {
                        if (useWideTable) {
                            WideTableRow(
                                row = row,
                                index = index,
                                isSelected = isSelected,
                                scrollState = sharedHScroll,
                                onSelect = { onSelectRow(row.rowId) },
                                onDoubleTap = {
                                    onSelectRow(row.rowId)
                                    onOpenCardForRow(row.rowId)
                                },
                                onLongPress = {
                                    onSelectRow(row.rowId)
                                    contextRow = row
                                },
                                onOpenPhoto = { onOpenPhotoForRow(row.rowId) },
                                onOpenCard = { onOpenCardForRow(row.rowId) },
                            )
                        } else {
                            CompactObjectRow(
                                row = row,
                                coordinatesResult = coordinatesResult,
                                isSelected = isSelected,
                                onSelect = { onSelectRow(row.rowId) },
                                onDoubleTap = {
                                    onSelectRow(row.rowId)
                                    onOpenCardForRow(row.rowId)
                                },
                                onLongPress = {
                                    onSelectRow(row.rowId)
                                    contextRow = row
                                },
                                onOpenPhoto = { onOpenPhotoForRow(row.rowId) },
                                onOpenCard = { onOpenCardForRow(row.rowId) },
                            )
                        }

                        if (contextRow?.rowId == row.rowId) {
                            DropdownMenu(
                                expanded = true,
                                onDismissRequest = {
                                    contextRow = null
                                    showMoveSubmenu = false
                                },
                            ) {
                                if (!showMoveSubmenu) {
                                    DropdownMenuItem(
                                        text = { Text("Править") },
                                        leadingIcon = { Icon(Icons.Filled.Edit, contentDescription = null) },
                                        onClick = {
                                            contextRow = null
                                            onOpenCardForRow(row.rowId)
                                        },
                                    )
                                    DropdownMenuItem(
                                        text = { Text("Фото") },
                                        leadingIcon = { Icon(Icons.Filled.PhotoLibrary, contentDescription = null) },
                                        onClick = {
                                            contextRow = null
                                            onOpenPhotoForRow(row.rowId)
                                        },
                                    )
                                    DropdownMenuItem(
                                        text = { Text("Перенести в раздел…") },
                                        leadingIcon = { Icon(Icons.AutoMirrored.Filled.DriveFileMove, contentDescription = null) },
                                        onClick = { showMoveSubmenu = true },
                                    )
                                    DropdownMenuItem(
                                        text = { Text("Удалить в корзину…", color = MaterialTheme.colorScheme.error) },
                                        leadingIcon = {
                                            Icon(
                                                Icons.Filled.Delete,
                                                contentDescription = null,
                                                tint = MaterialTheme.colorScheme.error,
                                            )
                                        },
                                        onClick = {
                                            contextRow = null
                                            renumberAfterDelete = false
                                            deleteTarget = row
                                        },
                                    )
                                } else {
                                    val currClass = VisionObjectClass.detectFromFileName(row.fileName, default = null)
                                        ?: VisionObjectClass.detectFromLifeForm(row.lifeForm)
                                        ?: VisionObjectClass.TREE
                                    DropdownMenuItem(
                                        text = { Text("← Назад", fontWeight = FontWeight.SemiBold) },
                                        onClick = { showMoveSubmenu = false },
                                    )
                                    HorizontalDivider()
                                    VisionObjectClass.entries.forEach { cls ->
                                        if (cls != currClass) {
                                            DropdownMenuItem(
                                                text = { Text("${cls.displayNameRu} (${cls.code})") },
                                                onClick = {
                                                    contextRow = null
                                                    showMoveSubmenu = false
                                                    moveClassTarget = row to cls
                                                },
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    moveClassTarget?.let { (row, targetCls) ->
        AlertDialog(
            onDismissRequest = { moveClassTarget = null },
            title = { Text("Перенести в раздел «${targetCls.displayNameRu}»?") },
            text = {
                Text(
                    "Объект «${row.fileName}» (облако точек, фотографии и маски) будет перенесён в папку «${targetCls.folderName}/», а номера всех объектов будут перенумерованы без пропусков."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        moveClassTarget = null
                        onChangeRowClass(row.rowId, targetCls)
                    },
                ) {
                    Text("Перенести")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { moveClassTarget = null }) {
                    Text("Отмена")
                }
            },
        )
    }

    deleteTarget?.let { row ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            title = { Text("Удалить объект в корзину?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        "Объект «${row.fileName}» и его файлы (.las/.laz, фото, маски) будут перенесены в корзину «.vision_trash» с возможностью восстановления."
                    )
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { renumberAfterDelete = !renumberAfterDelete },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(
                            checked = renumberAfterDelete,
                            onCheckedChange = { renumberAfterDelete = it },
                        )
                        Spacer(Modifier.width(6.dp))
                        Text("Перенумеровать оставшиеся объекты без пропусков")
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val renumber = renumberAfterDelete
                        deleteTarget = null
                        onDeleteRowToTrash(row.rowId, renumber)
                    },
                ) {
                    Text("В корзину")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { deleteTarget = null }) {
                    Text("Отмена")
                }
            },
        )
    }

    if (showRenumberConfirm) {
        AlertDialog(
            onDismissRequest = { showRenumberConfirm = false },
            title = { Text("Перенумеровать все объекты?") },
            text = {
                Text(
                    "Объекты будут упорядочены по разделам без пропусков (t_0001.., b_0001..). Файлы .las/.laz, фотографии, готовые маски, camera_meta.json и таблицы будут обновлены автоматически."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showRenumberConfirm = false
                        onRenumberProject()
                    },
                ) {
                    Text("Перенумеровать")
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

@Composable
private fun WideTableHeader(scrollState: ScrollState) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        modifier = Modifier
            .fillMaxWidth()
            .height(38.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxSize()
                .horizontalScroll(scrollState)
                .padding(horizontal = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TableHeaderCell("Файл", 110.dp)
            TableHeaderCell("Раздел", 110.dp)
            TableHeaderCell("Порода", 200.dp)
            TableHeaderCell("D (см)", 64.dp)
            TableHeaderCell("H (м)", 64.dp)
            TableHeaderCell("Крона", 72.dp)
            TableHeaderCell("Состояние", 150.dp)
            TableHeaderCell("Фото", 56.dp)
            TableHeaderCell("Примечание", 220.dp)
            TableHeaderCell("Действия", 90.dp)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun WideTableRow(
    row: ProjectObjectRow,
    index: Int,
    isSelected: Boolean,
    scrollState: ScrollState,
    onSelect: () -> Unit,
    onDoubleTap: () -> Unit,
    onLongPress: () -> Unit,
    onOpenPhoto: () -> Unit,
    onOpenCard: () -> Unit,
) {
    val bgColor = when {
        isSelected -> MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.65f)
        index % 2 == 1 -> MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.35f)
        else -> MaterialTheme.colorScheme.surface
    }
    val photoCount = countPhotos(row)

    Column {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(46.dp)
                .background(bgColor)
                .combinedClickable(
                    onClick = onSelect,
                    onDoubleClick = onDoubleTap,
                    onLongClick = onLongPress,
                )
                .horizontalScroll(scrollState)
                .padding(horizontal = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                modifier = Modifier.width(110.dp).padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(statusDotColor(row.status)),
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    text = row.fileName.ifBlank { "#${row.rowId}" },
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            TableTextCell(row.lifeForm.ifBlank { row.objectClass.displayNameRu }, 110.dp)
            TableTextCell(row.species.ifBlank { "—" }, 200.dp)
            TableTextCell(RussianTextUtils.formatCanonicalDouble(row.diamCm), 64.dp)
            TableTextCell(RussianTextUtils.formatCanonicalDouble(row.heightM), 64.dp)
            TableTextCell(RussianTextUtils.formatCanonicalDouble(row.crownAreaM2), 72.dp)
            TableTextCell(row.status, 150.dp)
            TableTextCell(if (photoCount > 0) "$photoCount" else "—", 56.dp)
            TableTextCell(row.comment.ifBlank { "—" }, 220.dp)
            Row(
                modifier = Modifier.width(90.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Start,
            ) {
                IconButton(onClick = onOpenPhoto, modifier = Modifier.size(38.dp)) {
                    Icon(
                        imageVector = Icons.Filled.PhotoLibrary,
                        contentDescription = "Открыть фото",
                        modifier = Modifier.size(18.dp),
                    )
                }
                IconButton(onClick = onOpenCard, modifier = Modifier.size(38.dp)) {
                    Icon(
                        imageVector = Icons.Filled.Edit,
                        contentDescription = "Править объект",
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
        HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.25f))
    }
}

@Composable
private fun TableHeaderCell(title: String, width: Dp) {
    Text(
        text = title,
        style = MaterialTheme.typography.bodyMedium,
        fontWeight = FontWeight.Bold,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
        modifier = Modifier
            .width(width)
            .padding(horizontal = 4.dp),
    )
}

@Composable
private fun TableTextCell(text: String, width: Dp) {
    Text(
        text = text,
        style = MaterialTheme.typography.bodyMedium,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
        modifier = Modifier
            .width(width)
            .padding(horizontal = 4.dp),
    )
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun CompactObjectRow(
    row: ProjectObjectRow,
    coordinatesResult: ProjectCoordinatesResult?,
    isSelected: Boolean,
    onSelect: () -> Unit,
    onDoubleTap: () -> Unit,
    onLongPress: () -> Unit,
    onOpenPhoto: () -> Unit,
    onOpenCard: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current
    val photoCount = countPhotos(row)
    val actionSize = if (metrics.gloveMode) 48.dp else 38.dp

    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 58.dp)
            .combinedClickable(
                onClick = onSelect,
                onDoubleClick = onDoubleTap,
                onLongClick = onLongPress,
            ),
        shape = MaterialTheme.shapes.small,
        color = if (isSelected) MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f)
        else MaterialTheme.colorScheme.surface,
        border = BorderStroke(
            width = if (isSelected) 2.dp else metrics.borderWidth,
            color = if (isSelected) MaterialTheme.colorScheme.primary else extra.cardBorder,
        ),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(statusDotColor(row.status)),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = row.fileName.ifBlank { "#${row.rowId}" },
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = row.species.ifBlank { row.lifeForm.ifBlank { "порода не указана" } },
                        style = MaterialTheme.typography.bodyLarge,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                }
                val wgsReady = coordinatesResult?.pointsByRowId?.containsKey(row.rowId) == true
                val coordHint = if (wgsReady) "" else " • нет WGS84"
                Text(
                    text = "D=${RussianTextUtils.formatCanonicalDouble(row.diamCm)} • H=${
                        RussianTextUtils.formatCanonicalDouble(row.heightM)
                    } • ${row.status}$coordHint",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            IconButton(
                onClick = onOpenPhoto,
                modifier = Modifier.size(actionSize),
            ) {
                Icon(
                    imageVector = Icons.Filled.PhotoLibrary,
                    contentDescription = if (photoCount > 0) "Открыть фото ($photoCount)" else "Фото объекта",
                    tint = if (photoCount > 0) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                    modifier = Modifier.size(metrics.iconSize),
                )
            }
            IconButton(
                onClick = onOpenCard,
                modifier = Modifier.size(actionSize),
            ) {
                Icon(
                    imageVector = Icons.Filled.Edit,
                    contentDescription = "Править объект",
                    modifier = Modifier.size(metrics.iconSize),
                )
            }
        }
    }
}

private fun countPhotos(row: ProjectObjectRow): Int {
    val raw = row.photos.trim()
    if (raw.isEmpty() || raw.equals("nan", ignoreCase = true)) return 0
    return raw.split(';').count { it.trim().isNotEmpty() }
}

private fun statusDotColor(status: String): Color {
    val low = status.lowercase(Locale.ROOT)
    return when {
        "авар" in low || "сухост" in low -> Color(0xFFE63946)
        "неудовл" in low -> Color(0xFFF4A261)
        "удовл" in low -> Color(0xFFE9C46A)
        else -> Color(0xFF40916C)
    }
}
