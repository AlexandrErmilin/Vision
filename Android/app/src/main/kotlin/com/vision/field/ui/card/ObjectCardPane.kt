package com.vision.field.ui.card

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material.icons.filled.Badge
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.core.model.WorkspaceSection
import com.vision.field.core.util.RussianTextUtils
import com.vision.field.data.crs.ProjectCoordinatesResult
import com.vision.field.data.project.DropdownChoices
import com.vision.field.ui.home.FormatBadge
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import java.util.Locale

/**
 * Компактная полевая карточка редактирования свойств выбранного объекта:
 * - единая шапка 42 dp (высота не меняется при вводе текста, клавиатура и курсор не сбрасываются);
 * - поиск породы по справочнику (е = ё);
 * - чипы состояния, габитуса, дефектов, доп. столбцы и сворачиваемые секции раздела/координат.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ObjectCardPane(
    tableData: ProjectTableData?,
    dropdownChoices: DropdownChoices,
    coordinatesResult: ProjectCoordinatesResult?,
    selectedRowId: Long?,
    returnSection: WorkspaceSection?,
    onSelectRow: (Long) -> Unit,
    onOpenPhotoForRow: (Long) -> Unit,
    onUpdateRow: (rowId: Long, updates: Map<String, String>) -> Unit,
    onChangeRowClass: (rowId: Long, targetClass: VisionObjectClass) -> Unit,
    onDeleteRowToTrash: (rowId: Long, renumberAfter: Boolean) -> Unit,
    onReturnBack: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current

    if (tableData == null || tableData.rows.isEmpty() || selectedRowId == null) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Icon(
                imageVector = Icons.Filled.Badge,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(44.dp),
            )
            Spacer(Modifier.size(10.dp))
            Text(
                text = "Выберите объект в таблице",
                style = MaterialTheme.typography.titleMedium,
            )
        }
        return
    }

    val rows = tableData.rows
    val currentIndex = rows.indexOfFirst { it.rowId == selectedRowId }
    if (currentIndex < 0) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Выберите объект в таблице", style = MaterialTheme.typography.titleMedium)
        }
        return
    }

    val row: ProjectObjectRow = rows[currentIndex]

    var speciesDraft by remember(row.rowId) { mutableStateOf(row.species) }
    var diamDraft by remember(row.rowId) { mutableStateOf(RussianTextUtils.formatCanonicalDouble(row.diamCm)) }
    var heightDraft by remember(row.rowId) { mutableStateOf(RussianTextUtils.formatCanonicalDouble(row.heightM)) }
    var crownDraft by remember(row.rowId) { mutableStateOf(RussianTextUtils.formatCanonicalDouble(row.crownAreaM2)) }
    var habitusDraft by remember(row.rowId) { mutableStateOf(row.habitus) }
    var crownDefectsDraft by remember(row.rowId) { mutableStateOf(row.crownDefects) }
    var stemDefectsDraft by remember(row.rowId) { mutableStateOf(row.stemDefects) }
    var commentDraft by remember(row.rowId) { mutableStateOf(row.comment) }
    val extraDrafts = remember(row.rowId) {
        mutableStateMapOf<String, String>().apply {
            for (col in tableData.extraColumns) {
                put(col, row.getField(col))
            }
        }
    }

    var menuOpen by remember { mutableStateOf(false) }
    var sectionExpanded by remember { mutableStateOf(false) }
    var coordsExpanded by remember { mutableStateOf(false) }
    var pendingClassTarget by remember { mutableStateOf<VisionObjectClass?>(null) }
    var showDeleteConfirm by remember { mutableStateOf(false) }
    var renumberAfterDelete by remember { mutableStateOf(false) }

    val buildUpdatesFromDraft: () -> Map<String, String> = {
        val dVal = RussianTextUtils.parseSafeDouble(diamDraft, row.diamCm)
        val hVal = RussianTextUtils.parseSafeDouble(heightDraft, row.heightM)
        val cVal = RussianTextUtils.parseSafeDouble(crownDraft, row.crownAreaM2)
        val map = LinkedHashMap<String, String>()
        if (speciesDraft.trim() != row.species) map["Species"] = speciesDraft.trim()
        val dStr = RussianTextUtils.formatCanonicalDouble(dVal)
        val hStr = RussianTextUtils.formatCanonicalDouble(hVal)
        val cStr = RussianTextUtils.formatCanonicalDouble(cVal)
        if (dStr != RussianTextUtils.formatCanonicalDouble(row.diamCm)) map["Diam_cm"] = dStr
        if (hStr != RussianTextUtils.formatCanonicalDouble(row.heightM)) map["Height_m"] = hStr
        if (cStr != RussianTextUtils.formatCanonicalDouble(row.crownAreaM2)) map["Crown_Area_m2"] = cStr
        if (habitusDraft.trim() != row.habitus.trim()) map["Habitus"] = habitusDraft.trim()
        if (crownDefectsDraft.trim() != row.crownDefects.trim()) map["Crown_Defects"] = crownDefectsDraft.trim()
        if (stemDefectsDraft.trim() != row.stemDefects.trim()) map["Stem_Defects"] = stemDefectsDraft.trim()
        if (commentDraft.trim() != row.comment.trim()) map["Comment"] = commentDraft.trim()
        for (col in tableData.extraColumns) {
            val v = extraDrafts[col].orEmpty().trim()
            if (v != row.getField(col).trim()) {
                map[col] = v
            }
        }
        map
    }

    val isDraftDirty = buildUpdatesFromDraft().isNotEmpty()

    val commitDraft: () -> Unit = {
        val updates = buildUpdatesFromDraft()
        if (updates.isNotEmpty()) {
            onUpdateRow(row.rowId, updates)
        }
    }

    val resetDraft: () -> Unit = {
        speciesDraft = row.species
        diamDraft = RussianTextUtils.formatCanonicalDouble(row.diamCm)
        heightDraft = RussianTextUtils.formatCanonicalDouble(row.heightM)
        crownDraft = RussianTextUtils.formatCanonicalDouble(row.crownAreaM2)
        habitusDraft = row.habitus
        crownDefectsDraft = row.crownDefects
        stemDefectsDraft = row.stemDefects
        commentDraft = row.comment
        for (col in tableData.extraColumns) {
            extraDrafts[col] = row.getField(col)
        }
    }

    val latestCommit by rememberUpdatedState(commitDraft)
    DisposableEffect(row.rowId) {
        onDispose {
            latestCommit()
        }
    }

    val currentClass = VisionObjectClass.detectFromFileName(row.fileName, default = null)
        ?: VisionObjectClass.detectFromLifeForm(row.lifeForm)
        ?: VisionObjectClass.TREE

    val speciesSuggestions = remember(speciesDraft, dropdownChoices.species) {
        findSpeciesSuggestions(speciesDraft, dropdownChoices.species, limit = 6)
    }
    val statusChoices = dropdownChoices.status.ifEmpty { ProjectTableSchema.STATUS_VALUES_RU }
    val formScrollState = rememberScrollState()

    Column(modifier = Modifier.fillMaxSize()) {
        // 1. Ультра-компактная единая шапка 42 dp (высота не меняется при вводе)
        Surface(
            color = MaterialTheme.colorScheme.surface,
            modifier = Modifier
                .fillMaxWidth()
                .height(42.dp),
        ) {
            Row(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(
                    onClick = {
                        if (currentIndex > 0) {
                            commitDraft()
                            onSelectRow(rows[currentIndex - 1].rowId)
                        }
                    },
                    enabled = currentIndex > 0,
                    modifier = Modifier.size(38.dp),
                ) {
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, contentDescription = "Предыдущий")
                }

                Box(
                    modifier = Modifier
                        .size(10.dp)
                        .clip(CircleShape)
                        .background(Color(currentClass.colorArgb)),
                )
                Spacer(Modifier.width(6.dp))

                Text(
                    text = "${row.fileName.ifBlank { "#${row.rowId}" }} (${currentIndex + 1}/${rows.size})",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )

                IconButton(
                    onClick = {
                        if (currentIndex < rows.lastIndex) {
                            commitDraft()
                            onSelectRow(rows[currentIndex + 1].rowId)
                        }
                    },
                    enabled = currentIndex < rows.lastIndex,
                    modifier = Modifier.size(38.dp),
                ) {
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = "Следующий")
                }

                IconButton(
                    onClick = { commitDraft() },
                    enabled = isDraftDirty,
                    modifier = Modifier.size(38.dp),
                ) {
                    Icon(
                        imageVector = Icons.Filled.Check,
                        contentDescription = "Применить изменения",
                        tint = if (isDraftDirty) MaterialTheme.colorScheme.primary
                        else MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.35f),
                    )
                }

                Box {
                    IconButton(
                        onClick = { menuOpen = true },
                        modifier = Modifier.size(38.dp),
                    ) {
                        Icon(Icons.Filled.MoreVert, contentDescription = "Действия с объектом")
                    }
                    DropdownMenu(
                        expanded = menuOpen,
                        onDismissRequest = { menuOpen = false },
                    ) {
                        if (isDraftDirty) {
                            DropdownMenuItem(
                                text = { Text("Отменить правки") },
                                leadingIcon = { Icon(Icons.AutoMirrored.Filled.Undo, contentDescription = null) },
                                onClick = {
                                    menuOpen = false
                                    resetDraft()
                                },
                            )
                        }
                        DropdownMenuItem(
                            text = { Text("Открыть фото") },
                            leadingIcon = { Icon(Icons.Filled.PhotoLibrary, contentDescription = null) },
                            onClick = {
                                menuOpen = false
                                commitDraft()
                                onOpenPhotoForRow(row.rowId)
                            },
                        )
                        if (returnSection != null) {
                            DropdownMenuItem(
                                text = { Text(if (returnSection == WorkspaceSection.TABLE) "К таблице" else "Назад") },
                                leadingIcon = { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = null) },
                                onClick = {
                                    menuOpen = false
                                    commitDraft()
                                    onReturnBack()
                                },
                            )
                        }
                        HorizontalDivider()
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
                                menuOpen = false
                                renumberAfterDelete = false
                                showDeleteConfirm = true
                            },
                        )
                    }
                }
            }
        }
        HorizontalDivider()

        // 2. Прокручиваемая форма (imePadding держит активное поле над клавиатурой без прыжков)
        BoxWithConstraints(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            val useSingleRowMetrics = maxWidth >= 320.dp
            val useTwoColumns = maxWidth >= 560.dp

            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(formScrollState)
                    .imePadding()
                    .padding(horizontal = metrics.cardPadding, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                // Порода + подсказки (до 6 вариантов с учётом е = ё)
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    OutlinedTextField(
                        value = speciesDraft,
                        onValueChange = { speciesDraft = it },
                        label = { Text("Порода (вид)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        trailingIcon = {
                            if (speciesDraft.isNotEmpty()) {
                                IconButton(onClick = { speciesDraft = "" }) {
                                    Icon(Icons.Filled.Clear, contentDescription = "Очистить породу")
                                }
                            }
                        },
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { commitDraft() }),
                    )
                    if (speciesSuggestions.isNotEmpty()) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            speciesSuggestions.forEach { sp ->
                                FilterChip(
                                    selected = speciesDraft.equals(sp, ignoreCase = true),
                                    onClick = {
                                        speciesDraft = sp
                                        onUpdateRow(row.rowId, mapOf("Species" to sp))
                                    },
                                    label = { Text(sp) },
                                )
                            }
                        }
                    }
                }

                // Измерения: Диаметр, Высота, Площадь кроны
                if (useSingleRowMetrics) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        DecimalField(
                            value = diamDraft,
                            onValueChange = { diamDraft = it },
                            label = "Диаметр (см)",
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                        DecimalField(
                            value = heightDraft,
                            onValueChange = { heightDraft = it },
                            label = "Высота (м)",
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                        DecimalField(
                            value = crownDraft,
                            onValueChange = { crownDraft = it },
                            label = "Крона (м²)",
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                    }
                } else {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        DecimalField(
                            value = diamDraft,
                            onValueChange = { diamDraft = it },
                            label = "Диаметр (см)",
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                        DecimalField(
                            value = heightDraft,
                            onValueChange = { heightDraft = it },
                            label = "Высота (м)",
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    DecimalField(
                        value = crownDraft,
                        onValueChange = { crownDraft = it },
                        label = "Площадь кроны (м²)",
                        onDone = { commitDraft() },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                // Состояние (быстрые чипы)
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(
                        text = "Состояние",
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        statusChoices.forEach { st ->
                            FilterChip(
                                selected = row.status == st,
                                onClick = { onUpdateRow(row.rowId, mapOf("Status" to st)) },
                                label = { Text(st) },
                            )
                        }
                    }
                }

                // Габитус и дефекты кроны / ствола
                if (useTwoColumns) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        MultiTagField(
                            label = "Габитус",
                            value = habitusDraft,
                            suggestions = dropdownChoices.habitus,
                            onValueChange = { habitusDraft = it },
                            onApplyImmediately = { updated ->
                                habitusDraft = updated
                                onUpdateRow(row.rowId, mapOf("Habitus" to updated))
                            },
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                        MultiTagField(
                            label = "Дефекты кроны",
                            value = crownDefectsDraft,
                            suggestions = dropdownChoices.crownDefects,
                            onValueChange = { crownDefectsDraft = it },
                            onApplyImmediately = { updated ->
                                crownDefectsDraft = updated
                                onUpdateRow(row.rowId, mapOf("Crown_Defects" to updated))
                            },
                            onDone = { commitDraft() },
                            modifier = Modifier.weight(1f),
                        )
                    }
                } else {
                    MultiTagField(
                        label = "Габитус",
                        value = habitusDraft,
                        suggestions = dropdownChoices.habitus,
                        onValueChange = { habitusDraft = it },
                        onApplyImmediately = { updated ->
                            habitusDraft = updated
                            onUpdateRow(row.rowId, mapOf("Habitus" to updated))
                        },
                        onDone = { commitDraft() },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    MultiTagField(
                        label = "Дефекты кроны",
                        value = crownDefectsDraft,
                        suggestions = dropdownChoices.crownDefects,
                        onValueChange = { crownDefectsDraft = it },
                        onApplyImmediately = { updated ->
                            crownDefectsDraft = updated
                            onUpdateRow(row.rowId, mapOf("Crown_Defects" to updated))
                        },
                        onDone = { commitDraft() },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                MultiTagField(
                    label = "Дефекты ствола",
                    value = stemDefectsDraft,
                    suggestions = dropdownChoices.stemDefects,
                    onValueChange = { stemDefectsDraft = it },
                    onApplyImmediately = { updated ->
                        stemDefectsDraft = updated
                        onUpdateRow(row.rowId, mapOf("Stem_Defects" to updated))
                    },
                    onDone = { commitDraft() },
                    modifier = Modifier.fillMaxWidth(),
                )

                // Примечание
                OutlinedTextField(
                    value = commentDraft,
                    onValueChange = { commentDraft = it },
                    label = { Text("Примечание") },
                    minLines = 2,
                    maxLines = 4,
                    modifier = Modifier.fillMaxWidth(),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { commitDraft() }),
                )

                // Дополнительные столбцы проекта
                if (tableData.extraColumns.isNotEmpty()) {
                    HorizontalDivider()
                    Text(
                        text = "Дополнительные столбцы",
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    val extras = tableData.extraColumns
                    if (useTwoColumns) {
                        extras.chunked(2).forEach { pair ->
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                pair.forEach { col ->
                                    OutlinedTextField(
                                        value = extraDrafts[col].orEmpty(),
                                        onValueChange = { extraDrafts[col] = it },
                                        label = { Text(ProjectTableSchema.headerRuFor(col)) },
                                        singleLine = true,
                                        modifier = Modifier.weight(1f),
                                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                                        keyboardActions = KeyboardActions(onDone = { commitDraft() }),
                                    )
                                }
                                if (pair.size == 1) Spacer(Modifier.weight(1f))
                            }
                        }
                    } else {
                        extras.forEach { col ->
                            OutlinedTextField(
                                value = extraDrafts[col].orEmpty(),
                                onValueChange = { extraDrafts[col] = it },
                                label = { Text(ProjectTableSchema.headerRuFor(col)) },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth(),
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                                keyboardActions = KeyboardActions(onDone = { commitDraft() }),
                            )
                        }
                    }
                }

                // Сворачиваемая секция: Раздел проекта
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Column(modifier = Modifier.fillMaxWidth()) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { sectionExpanded = !sectionExpanded }
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Раздел проекта: ${currentClass.displayNameRu} (${currentClass.code})",
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Icon(
                                imageVector = if (sectionExpanded) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore,
                                contentDescription = null,
                            )
                        }
                        AnimatedVisibility(visible = sectionExpanded) {
                            FlowRow(
                                modifier = Modifier.padding(start = 10.dp, end = 10.dp, bottom = 8.dp),
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                VisionObjectClass.entries.forEach { cls ->
                                    FilterChip(
                                        selected = cls == currentClass,
                                        onClick = {
                                            if (cls != currentClass) {
                                                commitDraft()
                                                pendingClassTarget = cls
                                            }
                                        },
                                        label = { Text("${cls.displayNameRu} (${cls.code})") },
                                    )
                                }
                            }
                        }
                    }
                }

                // Сворачиваемая секция: Координаты и файлы (только чтение)
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f),
                    ),
                    border = BorderStroke(metrics.borderWidth, extra.cardBorder),
                ) {
                    Column(modifier = Modifier.fillMaxWidth()) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { coordsExpanded = !coordsExpanded }
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Координаты и файлы (только чтение)",
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Icon(
                                imageVector = if (coordsExpanded) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore,
                                contentDescription = null,
                            )
                        }
                        AnimatedVisibility(visible = coordsExpanded) {
                            FlowRow(
                                modifier = Modifier.padding(start = 10.dp, end = 10.dp, bottom = 10.dp),
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                FormatBadge("X: ${row.getField("X").ifBlank { "—" }}")
                                FormatBadge("Y: ${row.getField("Y").ifBlank { "—" }}")
                                FormatBadge("Широта: ${row.getField("Lat").ifBlank { "—" }}")
                                FormatBadge("Долгота: ${row.getField("Lon").ifBlank { "—" }}")
                                val wgsPt = coordinatesResult?.pointsByRowId?.get(row.rowId)
                                if (wgsPt != null) {
                                    FormatBadge(
                                        String.format(
                                            Locale("ru", "RU"),
                                            "WGS84: %.6f°, %.6f°",
                                            wgsPt.lat,
                                            wgsPt.lon,
                                        )
                                    )
                                }
                                val photoCnt = row.photos.split(';').count { it.trim().isNotEmpty() }
                                FormatBadge("Фото в таблице: $photoCnt")
                            }
                        }
                    }
                }

                Spacer(Modifier.height(12.dp))
            }
        }
    }

    pendingClassTarget?.let { targetCls ->
        AlertDialog(
            onDismissRequest = { pendingClassTarget = null },
            title = { Text("Перенести в раздел «${targetCls.displayNameRu}»?") },
            text = {
                Text(
                    "Объект «${row.fileName}» (облако точек, фотографии и маски) будет перенесён в папку «${targetCls.folderName}/», а номера всех объектов будут перенумерованы без пропусков."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        pendingClassTarget = null
                        onChangeRowClass(row.rowId, targetCls)
                    },
                ) {
                    Text("Перенести")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { pendingClassTarget = null }) {
                    Text("Отмена")
                }
            },
        )
    }

    if (showDeleteConfirm) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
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
                        showDeleteConfirm = false
                        onDeleteRowToTrash(row.rowId, renumberAfterDelete)
                    },
                ) {
                    Text("В корзину")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { showDeleteConfirm = false }) {
                    Text("Отмена")
                }
            },
        )
    }
}

@Composable
private fun DecimalField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    onDone: () -> Unit,
    modifier: Modifier = Modifier,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Decimal,
            imeAction = ImeAction.Done,
        ),
        keyboardActions = KeyboardActions(onDone = { onDone() }),
        modifier = modifier,
    )
}

@Composable
private fun MultiTagField(
    label: String,
    value: String,
    suggestions: List<String>,
    onValueChange: (String) -> Unit,
    onApplyImmediately: (String) -> Unit,
    onDone: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(3.dp)) {
        OutlinedTextField(
            value = value,
            onValueChange = onValueChange,
            label = { Text(label) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
            trailingIcon = {
                if (value.isNotEmpty()) {
                    IconButton(
                        onClick = {
                            onValueChange("")
                            onApplyImmediately("")
                        },
                    ) {
                        Icon(Icons.Filled.Clear, contentDescription = "Очистить $label")
                    }
                }
            },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { onDone() }),
        )
        if (suggestions.isNotEmpty()) {
            val activeTokens = value.split(',').map { it.trim().lowercase(Locale.ROOT) }.filter { it.isNotEmpty() }.toSet()
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                suggestions.forEach { tag ->
                    val tagLower = tag.lowercase(Locale.ROOT)
                    val isAlready = tagLower in activeTokens
                    FilterChip(
                        selected = isAlready,
                        onClick = {
                            val parts = value.split(',').map { it.trim() }.filter { it.isNotEmpty() }.toMutableList()
                            if (isAlready) {
                                parts.removeAll { it.equals(tag, ignoreCase = true) }
                            } else {
                                parts.add(tag)
                            }
                            onApplyImmediately(parts.joinToString(", "))
                        },
                        label = { Text(tag) },
                    )
                }
            }
        }
    }
}

private fun findSpeciesSuggestions(
    query: String,
    catalog: List<String>,
    limit: Int,
): List<String> {
    if (catalog.isEmpty()) return emptyList()
    val normQ = RussianTextUtils.normalizeYo(query.trim()).lowercase(Locale.ROOT)
    if (normQ.isEmpty()) {
        return catalog.take(limit)
    }
    val startsWith = ArrayList<String>()
    val contains = ArrayList<String>()
    for (item in catalog) {
        val normItem = RussianTextUtils.normalizeYo(item).lowercase(Locale.ROOT)
        when {
            normItem.startsWith(normQ) -> startsWith.add(item)
            normQ in normItem -> contains.add(item)
        }
        if (startsWith.size >= limit) break
    }
    return (startsWith + contains).take(limit)
}
