package com.vision.field.ui.workspace

import android.content.res.Configuration
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.CloseFullscreen
import androidx.compose.material.icons.filled.OpenInFull
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.changedToDown
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.PaneSlot
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.WorkspaceSection
import com.vision.field.ui.card.ObjectCardPane
import com.vision.field.ui.home.HomeUiState
import com.vision.field.ui.home.HomeViewModel
import com.vision.field.ui.photo.PhotoPane
import com.vision.field.ui.table.ObjectTablePane
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.trash.ProjectTrashPanel

/**
 * Контейнер рабочего пространства: одно окно или два настраиваемых окна.
 * Ориентация деления привязана к физической ориентации экрана (Configuration.orientation),
 * чтобы появление экранной клавиатуры не переключало Row ↔ Column.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun SplitWorkspace(
    state: HomeUiState,
    project: ProjectFolderSummary,
    viewModel: HomeViewModel,
    isTabletLayout: Boolean,
    onCapturePhoto: (rowId: Long) -> Unit,
    onLaunchSdCardGrant: () -> Unit,
    onRequestLocationPermission: () -> Unit = {},
    onPickOverlayFile: () -> Unit = {},
) {
    val layout = state.layout
    val configuration = LocalConfiguration.current
    val isHorizontalSplit = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
    val isImeVisible = rememberKeyboardVisible()

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val density = LocalDensity.current
        val widthPx = with(density) { maxWidth.toPx() }.coerceAtLeast(1f)
        val heightPx = with(density) { maxHeight.toPx() }.coerceAtLeast(1f)

        val secondary = layout.secondary
        if (secondary == null || layout.maximized != null || layout.fullscreen) {
            val singleSlot = when {
                secondary == null -> PaneSlot.PRIMARY
                layout.fullscreen -> layout.activeSlot()
                else -> layout.maximized ?: PaneSlot.PRIMARY
            }
            val singleSection = if (singleSlot == PaneSlot.PRIMARY) layout.primary else secondary ?: layout.primary
            val showFrameHeader = !layout.fullscreen && secondary != null && layout.maximized != null

            PaneFrame(
                slot = singleSlot,
                section = singleSection,
                focused = true,
                showHeader = showFrameHeader,
                isMaximized = layout.maximized == singleSlot,
                modifier = Modifier.fillMaxSize(),
                onFocus = { viewModel.focusPane(singleSlot) },
                onSelectSectionForSlot = { chosen ->
                    viewModel.focusPane(singleSlot)
                    viewModel.showSection(chosen)
                },
                onSwap = viewModel::swapPanes,
                onToggleMaximize = { viewModel.toggleMaximize(singleSlot) },
                onClose = { viewModel.closePane(singleSlot) },
            ) {
                SectionContent(
                    section = singleSection,
                    state = state,
                    project = project,
                    viewModel = viewModel,
                    isTabletLayout = isTabletLayout,
                    isImeVisible = isImeVisible,
                    onCapturePhoto = onCapturePhoto,
                    onLaunchSdCardGrant = onLaunchSdCardGrant,
                    onRequestLocationPermission = onRequestLocationPermission,
                    onPickOverlayFile = onPickOverlayFile,
                )
            }
        } else {
            val totalAxisPx = if (isHorizontalSplit) widthPx else heightPx
            val ratio = layout.splitRatio.coerceIn(0.25f, 0.75f)
            val dividerThicknessDp = 12.dp

            val handleDragDelta: (Float) -> Unit = { deltaPx ->
                val nextRatio = layout.splitRatio + (deltaPx / totalAxisPx)
                viewModel.setSplitRatio(nextRatio, persist = false)
            }
            val handleDragEnd: () -> Unit = {
                viewModel.setSplitRatio(layout.splitRatio, persist = true)
            }
            val handleResetRatio: () -> Unit = {
                viewModel.setSplitRatio(0.5f, persist = true)
            }

            if (isHorizontalSplit) {
                Row(modifier = Modifier.fillMaxSize()) {
                    PaneFrame(
                        slot = PaneSlot.PRIMARY,
                        section = layout.primary,
                        focused = layout.activeSlot() == PaneSlot.PRIMARY,
                        showHeader = true,
                        isMaximized = false,
                        modifier = Modifier
                            .weight(ratio)
                            .fillMaxHeight(),
                        onFocus = { viewModel.focusPane(PaneSlot.PRIMARY) },
                        onSelectSectionForSlot = { chosen ->
                            viewModel.focusPane(PaneSlot.PRIMARY)
                            viewModel.showSection(chosen)
                        },
                        onSwap = viewModel::swapPanes,
                        onToggleMaximize = { viewModel.toggleMaximize(PaneSlot.PRIMARY) },
                        onClose = { viewModel.closePane(PaneSlot.PRIMARY) },
                    ) {
                        SectionContent(
                            section = layout.primary,
                            state = state,
                            project = project,
                            viewModel = viewModel,
                            isTabletLayout = isTabletLayout,
                            isImeVisible = isImeVisible,
                            onCapturePhoto = onCapturePhoto,
                            onLaunchSdCardGrant = onLaunchSdCardGrant,
                            onRequestLocationPermission = onRequestLocationPermission,
                            onPickOverlayFile = onPickOverlayFile,
                        )
                    }

                    SplitDividerHandle(
                        orientation = Orientation.Horizontal,
                        thicknessDp = dividerThicknessDp,
                        onDragDelta = handleDragDelta,
                        onDragStopped = handleDragEnd,
                        onDoubleTapReset = handleResetRatio,
                    )

                    PaneFrame(
                        slot = PaneSlot.SECONDARY,
                        section = secondary,
                        focused = layout.activeSlot() == PaneSlot.SECONDARY,
                        showHeader = true,
                        isMaximized = false,
                        modifier = Modifier
                            .weight(1f - ratio)
                            .fillMaxHeight(),
                        onFocus = { viewModel.focusPane(PaneSlot.SECONDARY) },
                        onSelectSectionForSlot = { chosen ->
                            viewModel.focusPane(PaneSlot.SECONDARY)
                            viewModel.showSection(chosen)
                        },
                        onSwap = viewModel::swapPanes,
                        onToggleMaximize = { viewModel.toggleMaximize(PaneSlot.SECONDARY) },
                        onClose = { viewModel.closePane(PaneSlot.SECONDARY) },
                    ) {
                        SectionContent(
                            section = secondary,
                            state = state,
                            project = project,
                            viewModel = viewModel,
                            isTabletLayout = isTabletLayout,
                            isImeVisible = isImeVisible,
                            onCapturePhoto = onCapturePhoto,
                            onLaunchSdCardGrant = onLaunchSdCardGrant,
                            onRequestLocationPermission = onRequestLocationPermission,
                            onPickOverlayFile = onPickOverlayFile,
                        )
                    }
                }
            } else {
                Column(modifier = Modifier.fillMaxSize()) {
                    PaneFrame(
                        slot = PaneSlot.PRIMARY,
                        section = layout.primary,
                        focused = layout.activeSlot() == PaneSlot.PRIMARY,
                        showHeader = true,
                        isMaximized = false,
                        modifier = Modifier
                            .weight(ratio)
                            .fillMaxWidth(),
                        onFocus = { viewModel.focusPane(PaneSlot.PRIMARY) },
                        onSelectSectionForSlot = { chosen ->
                            viewModel.focusPane(PaneSlot.PRIMARY)
                            viewModel.showSection(chosen)
                        },
                        onSwap = viewModel::swapPanes,
                        onToggleMaximize = { viewModel.toggleMaximize(PaneSlot.PRIMARY) },
                        onClose = { viewModel.closePane(PaneSlot.PRIMARY) },
                    ) {
                        SectionContent(
                            section = layout.primary,
                            state = state,
                            project = project,
                            viewModel = viewModel,
                            isTabletLayout = isTabletLayout,
                            isImeVisible = isImeVisible,
                            onCapturePhoto = onCapturePhoto,
                            onLaunchSdCardGrant = onLaunchSdCardGrant,
                            onRequestLocationPermission = onRequestLocationPermission,
                            onPickOverlayFile = onPickOverlayFile,
                        )
                    }

                    SplitDividerHandle(
                        orientation = Orientation.Vertical,
                        thicknessDp = dividerThicknessDp,
                        onDragDelta = handleDragDelta,
                        onDragStopped = handleDragEnd,
                        onDoubleTapReset = handleResetRatio,
                    )

                    PaneFrame(
                        slot = PaneSlot.SECONDARY,
                        section = secondary,
                        focused = layout.activeSlot() == PaneSlot.SECONDARY,
                        showHeader = true,
                        isMaximized = false,
                        modifier = Modifier
                            .weight(1f - ratio)
                            .fillMaxWidth(),
                        onFocus = { viewModel.focusPane(PaneSlot.SECONDARY) },
                        onSelectSectionForSlot = { chosen ->
                            viewModel.focusPane(PaneSlot.SECONDARY)
                            viewModel.showSection(chosen)
                        },
                        onSwap = viewModel::swapPanes,
                        onToggleMaximize = { viewModel.toggleMaximize(PaneSlot.SECONDARY) },
                        onClose = { viewModel.closePane(PaneSlot.SECONDARY) },
                    ) {
                        SectionContent(
                            section = secondary,
                            state = state,
                            project = project,
                            viewModel = viewModel,
                            isTabletLayout = isTabletLayout,
                            isImeVisible = isImeVisible,
                            onCapturePhoto = onCapturePhoto,
                            onLaunchSdCardGrant = onLaunchSdCardGrant,
                            onRequestLocationPermission = onRequestLocationPermission,
                            onPickOverlayFile = onPickOverlayFile,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun SectionContent(
    section: WorkspaceSection,
    state: HomeUiState,
    project: ProjectFolderSummary,
    viewModel: HomeViewModel,
    isTabletLayout: Boolean,
    isImeVisible: Boolean,
    onCapturePhoto: (rowId: Long) -> Unit,
    onLaunchSdCardGrant: () -> Unit,
    onRequestLocationPermission: () -> Unit,
    onPickOverlayFile: () -> Unit,
) {
    when (section) {
        WorkspaceSection.OVERVIEW -> OverviewPane(
            project = project,
            tableData = state.tableData,
            coordinatesResult = state.coordinatesResult,
            trashCount = state.trashEntries.size,
            writeAccessLabel = state.writeAccessLabel,
            needsSdCardGrant = state.needsSdCardGrant,
            isTabletLayout = isTabletLayout,
            onRequestSdGrant = onLaunchSdCardGrant,
            onOpenCrsPicker = viewModel::openCrsPicker,
            onOpenTrashChecks = { viewModel.showSection(WorkspaceSection.CHECKS) },
            onRenumberProject = viewModel::renumberProject,
        )
        WorkspaceSection.MAP -> MapPane(
            state = state,
            viewModel = viewModel,
            isImeVisible = isImeVisible,
            onRequestLocationPermission = onRequestLocationPermission,
            onPickOverlayFile = onPickOverlayFile,
        )
        WorkspaceSection.PHOTOS -> PhotoPane(
            tableData = state.tableData,
            selectedRowId = state.selectedRowId,
            maskEnabled = state.maskEnabled,
            maskOpacity = state.maskOpacity,
            photoRevision = state.photoRevision,
            isFullscreen = state.layout.fullscreen,
            isImeVisible = isImeVisible,
            onSelectRow = viewModel::selectRow,
            onToggleMask = viewModel::setMaskEnabled,
            onChangeMaskOpacity = viewModel::setMaskOpacity,
            onCapturePhoto = onCapturePhoto,
            onDeletePhoto = viewModel::deletePhotoToTrash,
            onToggleFullscreen = viewModel::toggleFullscreen,
        )
        WorkspaceSection.TABLE -> ObjectTablePane(
            tableData = state.tableData,
            coordinatesResult = state.coordinatesResult,
            selectedRowId = state.selectedRowId,
            onSelectRow = viewModel::selectRow,
            onOpenCardForRow = viewModel::openCardForRow,
            onOpenPhotoForRow = viewModel::openPhotosForRow,
            onChangeRowClass = viewModel::changeRowClass,
            onDeleteRowToTrash = viewModel::deleteRowToTrash,
            onRenumberProject = viewModel::renumberProject,
        )
        WorkspaceSection.CARD -> ObjectCardPane(
            tableData = state.tableData,
            dropdownChoices = state.dropdownChoices,
            coordinatesResult = state.coordinatesResult,
            selectedRowId = state.selectedRowId,
            returnSection = state.layout.returnSection,
            onSelectRow = viewModel::selectRow,
            onOpenPhotoForRow = viewModel::openPhotosForRow,
            onUpdateRow = viewModel::updateRowFields,
            onChangeRowClass = viewModel::changeRowClass,
            onDeleteRowToTrash = viewModel::deleteRowToTrash,
            onReturnBack = viewModel::returnFromDetailSection,
        )
        WorkspaceSection.CHECKS -> ProjectTrashPanel(
            trashEntries = state.trashEntries,
            onRestoreEntry = viewModel::restoreTrashEntry,
            onEmptyTrash = viewModel::emptyProjectTrash,
        )
    }
}

@Composable
private fun PaneFrame(
    slot: PaneSlot,
    section: WorkspaceSection,
    focused: Boolean,
    showHeader: Boolean,
    isMaximized: Boolean,
    modifier: Modifier = Modifier,
    onFocus: () -> Unit,
    onSelectSectionForSlot: (WorkspaceSection) -> Unit,
    onSwap: () -> Unit,
    onToggleMaximize: () -> Unit,
    onClose: () -> Unit,
    content: @Composable () -> Unit,
) {
    val extra = LocalVisionExtraColors.current
    var menuExpanded by remember { mutableStateOf(false) }
    val latestFocused by rememberUpdatedState(focused)
    val latestOnFocus by rememberUpdatedState(onFocus)

    val frameModifier = modifier.pointerInput(slot) {
        awaitPointerEventScope {
            while (true) {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                if (!latestFocused && event.changes.any { it.changedToDown() }) {
                    latestOnFocus()
                }
            }
        }
    }

    if (!showHeader) {
        Box(modifier = frameModifier) {
            content()
        }
        return
    }

    Surface(
        modifier = frameModifier,
        border = BorderStroke(
            width = if (focused) 2.dp else 1.dp,
            color = if (focused) MaterialTheme.colorScheme.primary else extra.cardBorder,
        ),
        color = MaterialTheme.colorScheme.background,
    ) {
        Column(modifier = Modifier.fillMaxSize()) {
            Surface(
                color = if (focused) MaterialTheme.colorScheme.primaryContainer
                else MaterialTheme.colorScheme.surfaceVariant,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(32.dp),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Box {
                        Surface(
                            shape = RoundedCornerShape(6.dp),
                            color = MaterialTheme.colorScheme.surface.copy(alpha = 0.75f),
                            modifier = Modifier.clickable {
                                if (!latestFocused) latestOnFocus()
                                menuExpanded = true
                            },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = section.titleRu,
                                    style = MaterialTheme.typography.bodyMedium,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Icon(
                                    imageVector = Icons.Filled.ArrowDropDown,
                                    contentDescription = "Выбрать раздел окна",
                                    modifier = Modifier.size(16.dp),
                                )
                            }
                        }
                        DropdownMenu(
                            expanded = menuExpanded,
                            onDismissRequest = { menuExpanded = false },
                        ) {
                            WorkspaceSection.entries.forEach { sec ->
                                DropdownMenuItem(
                                    text = { Text(sec.titleRu) },
                                    onClick = {
                                        menuExpanded = false
                                        onSelectSectionForSlot(sec)
                                    },
                                )
                            }
                        }
                    }

                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconButton(
                            onClick = onSwap,
                            modifier = Modifier.size(28.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Filled.SwapHoriz,
                                contentDescription = "Поменять окна местами",
                                modifier = Modifier.size(16.dp),
                            )
                        }
                        IconButton(
                            onClick = onToggleMaximize,
                            modifier = Modifier.size(28.dp),
                        ) {
                            Icon(
                                imageVector = if (isMaximized) Icons.Filled.CloseFullscreen else Icons.Filled.OpenInFull,
                                contentDescription = if (isMaximized) "Вернуть оба окна" else "Только это окно",
                                modifier = Modifier.size(16.dp),
                            )
                        }
                        IconButton(
                            onClick = onClose,
                            modifier = Modifier.size(28.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Filled.Close,
                                contentDescription = "Закрыть окно",
                                modifier = Modifier.size(16.dp),
                            )
                        }
                    }
                }
            }

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                content()
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun SplitDividerHandle(
    orientation: Orientation,
    thicknessDp: Dp,
    onDragDelta: (Float) -> Unit,
    onDragStopped: () -> Unit,
    onDoubleTapReset: () -> Unit,
) {
    val dragState = rememberDraggableState { delta -> onDragDelta(delta) }
    val sizeModifier = if (orientation == Orientation.Horizontal) {
        Modifier.width(thicknessDp).fillMaxHeight()
    } else {
        Modifier.height(thicknessDp).fillMaxWidth()
    }

    Box(
        modifier = sizeModifier
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .combinedClickable(
                onClick = {},
                onDoubleClick = onDoubleTapReset,
            )
            .draggable(
                state = dragState,
                orientation = orientation,
                onDragStopped = { onDragStopped() },
            ),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier = if (orientation == Orientation.Horizontal) {
                Modifier
                    .width(4.dp)
                    .height(28.dp)
                    .background(
                        MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                        RoundedCornerShape(2.dp),
                    )
            } else {
                Modifier
                    .width(28.dp)
                    .height(4.dp)
                    .background(
                        MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                        RoundedCornerShape(2.dp),
                    )
            },
        )
    }
}
