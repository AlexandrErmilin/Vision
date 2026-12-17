package com.vision.field.ui.workspace

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.FactCheck
import androidx.compose.material.icons.automirrored.filled.MenuOpen
import androidx.compose.material.icons.filled.Badge
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.FolderOpen
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.FullscreenExit
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Save
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material.icons.filled.TableChart
import androidx.compose.material.icons.filled.VerticalSplit
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.WorkspaceSection
import com.vision.field.ui.home.HomeUiState
import com.vision.field.ui.home.HomeViewModel
import kotlinx.coroutines.launch

@Composable
fun ProjectShellScreen(
    state: HomeUiState,
    project: ProjectFolderSummary,
    viewModel: HomeViewModel,
    onCapturePhoto: (rowId: Long) -> Unit,
    onLaunchSdCardGrant: () -> Unit,
    onRequestLocationPermission: () -> Unit = {},
    onPickOverlayFile: () -> Unit = {},
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()

    var windowsMenuOpen by remember { mutableStateOf(false) }
    var showCloseConfirm by remember { mutableStateOf(false) }
    var isRailVisible by rememberSaveable { mutableStateOf(true) }

    LaunchedEffect(state.saveStatusMessage) {
        val msg = state.saveStatusMessage ?: return@LaunchedEffect
        snackbarHostState.showSnackbar(
            message = msg,
            duration = SnackbarDuration.Short,
        )
        viewModel.clearStatusMessage()
    }

    LaunchedEffect(state.errorMessage) {
        val err = state.errorMessage ?: return@LaunchedEffect
        val res = snackbarHostState.showSnackbar(
            message = err,
            actionLabel = "Закрыть",
            duration = SnackbarDuration.Long,
        )
        if (res == SnackbarResult.ActionPerformed || res == SnackbarResult.Dismissed) {
            viewModel.dismissError()
        }
    }

    BackHandler {
        when {
            drawerState.isOpen -> scope.launch { drawerState.close() }
            !viewModel.navigateBack() -> showCloseConfirm = true
        }
    }

    val configuration = LocalConfiguration.current
    val isImeVisible = rememberKeyboardVisible()
    val isFullscreen = state.layout.fullscreen
    val showTopBar = !isFullscreen && !(isImeVisible && configuration.screenHeightDp < 640)
    val activeSec = state.layout.activeSection()

    ModalNavigationDrawer(
        drawerState = drawerState,
        gesturesEnabled = false,
        drawerContent = {
            ModalDrawerSheet(modifier = Modifier.width(300.dp)) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState())
                        .padding(vertical = 8.dp),
                ) {
                    Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) {
                        Text(
                            text = project.folderName + if (state.isDirty) " *" else "",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = "Объектов: ${state.tableData?.rows?.size ?: 0}",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))

                    Text(
                        text = "Разделы проекта",
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                    )
                    WorkspaceSection.entries.forEach { section ->
                        NavigationDrawerItem(
                            label = { Text(section.titleRu) },
                            selected = activeSec == section,
                            icon = { Icon(sectionIcon(section), contentDescription = null) },
                            onClick = {
                                scope.launch { drawerState.close() }
                                viewModel.showSection(section)
                            },
                            modifier = Modifier.padding(horizontal = 8.dp),
                        )
                    }

                    HorizontalDivider(modifier = Modifier.padding(vertical = 6.dp))
                    Text(
                        text = "Два окна одновременно",
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                    )
                    val presets = listOf(
                        "Таблица + Фото" to (WorkspaceSection.TABLE to WorkspaceSection.PHOTOS),
                        "Таблица + Карточка" to (WorkspaceSection.TABLE to WorkspaceSection.CARD),
                        "Фото + Карточка" to (WorkspaceSection.PHOTOS to WorkspaceSection.CARD),
                        "Карта + Таблица" to (WorkspaceSection.MAP to WorkspaceSection.TABLE),
                        "Карта + Фото" to (WorkspaceSection.MAP to WorkspaceSection.PHOTOS),
                        "Карта + Карточка" to (WorkspaceSection.MAP to WorkspaceSection.CARD),
                    )
                    presets.forEach { (title, pair) ->
                        val isActivePreset = state.layout.primary == pair.first && state.layout.secondary == pair.second
                        NavigationDrawerItem(
                            label = { Text(title) },
                            selected = isActivePreset,
                            icon = { Icon(Icons.Filled.VerticalSplit, contentDescription = null) },
                            onClick = {
                                scope.launch { drawerState.close() }
                                viewModel.applyLayoutPreset(pair.first, pair.second)
                            },
                            modifier = Modifier.padding(horizontal = 8.dp),
                        )
                    }
                    if (state.layout.secondary != null) {
                        NavigationDrawerItem(
                            label = { Text("Одно окно") },
                            selected = false,
                            onClick = {
                                scope.launch { drawerState.close() }
                                viewModel.closeSecondaryPane()
                            },
                            modifier = Modifier.padding(horizontal = 8.dp),
                        )
                    }

                    HorizontalDivider(modifier = Modifier.padding(vertical = 6.dp))
                    NavigationDrawerItem(
                        label = { Text("Автосохранение") },
                        selected = false,
                        badge = {
                            if (state.autoSaveEnabled) Icon(Icons.Filled.Check, contentDescription = null)
                        },
                        onClick = viewModel::toggleAutoSave,
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                    NavigationDrawerItem(
                        label = { Text("Режим перчаток") },
                        selected = false,
                        badge = {
                            if (state.gloveMode) Icon(Icons.Filled.Check, contentDescription = null)
                        },
                        onClick = viewModel::toggleGloveMode,
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                    NavigationDrawerItem(
                        label = { Text("Тема: ${state.themeMode.titleRu}") },
                        selected = false,
                        onClick = viewModel::cycleThemeMode,
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                    if (state.needsSdCardGrant) {
                        NavigationDrawerItem(
                            label = { Text("Разрешить запись на SD-карту", color = MaterialTheme.colorScheme.error) },
                            selected = false,
                            icon = { Icon(Icons.Filled.Lock, contentDescription = null, tint = MaterialTheme.colorScheme.error) },
                            onClick = {
                                scope.launch { drawerState.close() }
                                viewModel.openSdGrantDialog()
                            },
                            modifier = Modifier.padding(horizontal = 8.dp),
                        )
                    }
                    NavigationDrawerItem(
                        label = { Text("Сменить проект") },
                        selected = false,
                        icon = { Icon(Icons.Filled.FolderOpen, contentDescription = null) },
                        onClick = {
                            scope.launch { drawerState.close() }
                            showCloseConfirm = true
                        },
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                }
            }
        },
    ) {
        BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
            val shellMaxWidth = maxWidth
            val isTabletLayout = shellMaxWidth >= 600.dp
            val isWideTablet = shellMaxWidth >= 1100.dp

            LaunchedEffect(isTabletLayout) {
                viewModel.initLayoutIfNeeded(isTabletLayout)
            }

            Scaffold(
                snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
                topBar = {
                    if (showTopBar) {
                        Column {
                            Surface(
                                color = MaterialTheme.colorScheme.surface,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(44.dp),
                            ) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxSize()
                                        .padding(horizontal = 4.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    IconButton(
                                        onClick = { scope.launch { drawerState.open() } },
                                        modifier = Modifier.size(38.dp),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Menu,
                                            contentDescription = "Открыть меню разделов",
                                        )
                                    }

                                    if (isWideTablet) {
                                        IconButton(
                                            onClick = { isRailVisible = !isRailVisible },
                                            modifier = Modifier.size(36.dp),
                                        ) {
                                            Icon(
                                                imageVector = Icons.AutoMirrored.Filled.MenuOpen,
                                                contentDescription = if (isRailVisible) "Скрыть боковую панель" else "Показать боковую панель",
                                            )
                                        }
                                    }

                                    val rowCount = state.tableData?.rows?.size ?: 0
                                    val dirtyStar = if (state.isDirty) "*" else ""
                                    Text(
                                        text = "${project.folderName}$dirtyStar • $rowCount",
                                        style = MaterialTheme.typography.titleMedium,
                                        fontWeight = FontWeight.Bold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f),
                                    )

                                    if (shellMaxWidth >= 640.dp) {
                                        val quickTabs = listOf(
                                            WorkspaceSection.TABLE,
                                            WorkspaceSection.PHOTOS,
                                            WorkspaceSection.CARD,
                                            WorkspaceSection.MAP,
                                        )
                                        Row(
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                            modifier = Modifier.padding(horizontal = 4.dp),
                                        ) {
                                            quickTabs.forEach { sec ->
                                                val selected = activeSec == sec
                                                FilterChip(
                                                    selected = selected,
                                                    onClick = { viewModel.showSection(sec) },
                                                    label = { Text(sec.shortRu, maxLines = 1) },
                                                    modifier = Modifier.height(32.dp),
                                                )
                                            }
                                        }
                                    }

                                    if (state.needsSdCardGrant) {
                                        OutlinedButton(
                                            onClick = viewModel::openSdGrantDialog,
                                            modifier = Modifier
                                                .heightIn(min = 34.dp)
                                                .padding(end = 4.dp),
                                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 2.dp),
                                        ) {
                                            Icon(
                                                imageVector = Icons.Filled.Lock,
                                                contentDescription = "Разрешить запись на карту памяти",
                                                tint = MaterialTheme.colorScheme.error,
                                                modifier = Modifier.size(15.dp),
                                            )
                                            Spacer(Modifier.width(3.dp))
                                            Text("SD", color = MaterialTheme.colorScheme.error, maxLines = 1)
                                        }
                                    }

                                    Button(
                                        onClick = viewModel::saveProjectNow,
                                        enabled = !state.isSaving && state.tableData != null,
                                        modifier = Modifier
                                            .heightIn(min = 34.dp)
                                            .padding(end = 2.dp),
                                        contentPadding = PaddingValues(
                                            horizontal = if (state.isDirty) 8.dp else 6.dp,
                                            vertical = 2.dp,
                                        ),
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = if (state.isDirty) MaterialTheme.colorScheme.secondary
                                            else MaterialTheme.colorScheme.primary,
                                        ),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Save,
                                            contentDescription = "Сохранить таблицы",
                                            modifier = Modifier.size(16.dp),
                                        )
                                        if (state.isDirty) {
                                            Spacer(Modifier.width(4.dp))
                                            Text("Сохранить", maxLines = 1)
                                        }
                                    }

                                    Box {
                                        IconButton(
                                            onClick = { windowsMenuOpen = true },
                                            modifier = Modifier.size(36.dp),
                                        ) {
                                            Icon(
                                                imageVector = Icons.Filled.VerticalSplit,
                                                contentDescription = "Два окна",
                                            )
                                        }
                                        WindowsLayoutMenu(
                                            expanded = windowsMenuOpen,
                                            hasTwoPanes = state.layout.secondary != null,
                                            onDismiss = { windowsMenuOpen = false },
                                            onApplyPreset = { a, b ->
                                                windowsMenuOpen = false
                                                viewModel.applyLayoutPreset(a, b)
                                            },
                                            onSwap = {
                                                windowsMenuOpen = false
                                                viewModel.swapPanes()
                                            },
                                            onSinglePane = {
                                                windowsMenuOpen = false
                                                viewModel.closeSecondaryPane()
                                            },
                                        )
                                    }

                                    IconButton(
                                        onClick = viewModel::toggleFullscreen,
                                        modifier = Modifier.size(36.dp),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Fullscreen,
                                            contentDescription = "Скрыть панели",
                                        )
                                    }
                                }
                            }
                            if (state.isSaving || state.isBusy) {
                                LinearProgressIndicator(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(3.dp),
                                )
                            } else {
                                HorizontalDivider()
                            }
                        }
                    }
                },
                bottomBar = {
                    if (!isFullscreen && !isTabletLayout && !isImeVisible) {
                        val phoneSections = listOf(
                            WorkspaceSection.OVERVIEW,
                            WorkspaceSection.MAP,
                            WorkspaceSection.PHOTOS,
                            WorkspaceSection.TABLE,
                            WorkspaceSection.CARD,
                        )
                        NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                            phoneSections.forEach { section ->
                                NavigationBarItem(
                                    selected = activeSec == section,
                                    onClick = { viewModel.showSection(section) },
                                    icon = {
                                        Icon(
                                            imageVector = sectionIcon(section),
                                            contentDescription = section.titleRu,
                                        )
                                    },
                                    label = {
                                        Text(
                                            text = section.shortRu,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    },
                                )
                            }
                        }
                    }
                },
            ) { innerPadding ->
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(innerPadding),
                ) {
                    Row(modifier = Modifier.fillMaxSize()) {
                        if (!isFullscreen && isWideTablet && isRailVisible) {
                            NavigationRail(
                                containerColor = MaterialTheme.colorScheme.surface,
                                modifier = Modifier
                                    .width(76.dp)
                                    .fillMaxHeight(),
                            ) {
                                Spacer(Modifier.size(6.dp))
                                WorkspaceSection.entries.forEach { section ->
                                    NavigationRailItem(
                                        selected = activeSec == section,
                                        onClick = { viewModel.showSection(section) },
                                        icon = {
                                            Icon(
                                                imageVector = sectionIcon(section),
                                                contentDescription = section.titleRu,
                                            )
                                        },
                                        label = {
                                            Text(
                                                text = section.shortRu,
                                                maxLines = 1,
                                            )
                                        },
                                    )
                                }
                                Spacer(Modifier.weight(1f))
                                NavigationRailItem(
                                    selected = state.layout.secondary != null,
                                    onClick = { windowsMenuOpen = true },
                                    icon = {
                                        Icon(
                                            imageVector = Icons.Filled.VerticalSplit,
                                            contentDescription = "Два окна",
                                        )
                                    },
                                    label = { Text("Окна", maxLines = 1) },
                                )
                                Spacer(Modifier.size(6.dp))
                            }
                        }

                        Box(modifier = Modifier.weight(1f).fillMaxSize()) {
                            SplitWorkspace(
                                state = state,
                                project = project,
                                viewModel = viewModel,
                                isTabletLayout = isTabletLayout,
                                onCapturePhoto = onCapturePhoto,
                                onLaunchSdCardGrant = onLaunchSdCardGrant,
                                onRequestLocationPermission = onRequestLocationPermission,
                                onPickOverlayFile = onPickOverlayFile,
                            )
                        }
                    }

                    if (isFullscreen) {
                        Surface(
                            color = Color.Black.copy(alpha = 0.55f),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .align(Alignment.TopEnd)
                                .padding(10.dp),
                            onClick = viewModel::toggleFullscreen,
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    imageVector = Icons.Filled.FullscreenExit,
                                    contentDescription = "Показать панели",
                                    tint = Color.White,
                                    modifier = Modifier.size(18.dp),
                                )
                                Spacer(Modifier.width(6.dp))
                                Text(
                                    text = "Показать панели",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = Color.White,
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    if (state.isSdGrantDialogOpen) {
        AlertDialog(
            onDismissRequest = viewModel::dismissSdGrantDialog,
            title = { Text("Разрешить запись на SD-карту") },
            text = {
                Text(
                    "На Android 7–10 приложения не могут записывать на съёмную карту памяти без отдельного разрешения. Нажмите «Разрешить», затем в системном окне подтвердите доступ к SD-карте (или выберите корень карты / папку проекта)."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        viewModel.dismissSdGrantDialog()
                        onLaunchSdCardGrant()
                    },
                ) {
                    Text("Разрешить")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = viewModel::dismissSdGrantDialog) {
                    Text("Позже")
                }
            },
        )
    }

    if (showCloseConfirm) {
        AlertDialog(
            onDismissRequest = { showCloseConfirm = false },
            title = { Text("Закрыть проект?") },
            text = {
                Text(
                    if (state.isDirty) "В таблице есть несохранённые изменения. Закрыть текущий проект и вернуться к выбору папки?"
                    else "Закрыть проект «${project.folderName}» и вернуться к списку проектов?"
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showCloseConfirm = false
                        viewModel.closeOpenedProject()
                    },
                ) {
                    Text("Закрыть")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { showCloseConfirm = false }) {
                    Text("Отмена")
                }
            },
        )
    }
}

@Composable
private fun WindowsLayoutMenu(
    expanded: Boolean,
    hasTwoPanes: Boolean,
    onDismiss: () -> Unit,
    onApplyPreset: (WorkspaceSection, WorkspaceSection) -> Unit,
    onSwap: () -> Unit,
    onSinglePane: () -> Unit,
) {
    DropdownMenu(
        expanded = expanded,
        onDismissRequest = onDismiss,
    ) {
        DropdownMenuItem(
            text = { Text("Таблица + Фото") },
            onClick = { onApplyPreset(WorkspaceSection.TABLE, WorkspaceSection.PHOTOS) },
        )
        DropdownMenuItem(
            text = { Text("Таблица + Карточка") },
            onClick = { onApplyPreset(WorkspaceSection.TABLE, WorkspaceSection.CARD) },
        )
        DropdownMenuItem(
            text = { Text("Фото + Карточка") },
            onClick = { onApplyPreset(WorkspaceSection.PHOTOS, WorkspaceSection.CARD) },
        )
        DropdownMenuItem(
            text = { Text("Карта + Таблица") },
            onClick = { onApplyPreset(WorkspaceSection.MAP, WorkspaceSection.TABLE) },
        )
        DropdownMenuItem(
            text = { Text("Карта + Фото") },
            onClick = { onApplyPreset(WorkspaceSection.MAP, WorkspaceSection.PHOTOS) },
        )
        DropdownMenuItem(
            text = { Text("Карта + Карточка") },
            onClick = { onApplyPreset(WorkspaceSection.MAP, WorkspaceSection.CARD) },
        )
        HorizontalDivider()
        DropdownMenuItem(
            text = { Text("Поменять окна местами") },
            leadingIcon = { Icon(Icons.Filled.SwapHoriz, contentDescription = null) },
            enabled = hasTwoPanes,
            onClick = onSwap,
        )
        DropdownMenuItem(
            text = { Text("Одно окно") },
            enabled = hasTwoPanes,
            onClick = onSinglePane,
        )
    }
}

private fun sectionIcon(section: WorkspaceSection): ImageVector = when (section) {
    WorkspaceSection.OVERVIEW -> Icons.Filled.Info
    WorkspaceSection.MAP -> Icons.Filled.Map
    WorkspaceSection.PHOTOS -> Icons.Filled.PhotoLibrary
    WorkspaceSection.TABLE -> Icons.Filled.TableChart
    WorkspaceSection.CARD -> Icons.Filled.Badge
    WorkspaceSection.CHECKS -> Icons.AutoMirrored.Filled.FactCheck
}
