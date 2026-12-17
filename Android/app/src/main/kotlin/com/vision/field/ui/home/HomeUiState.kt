package com.vision.field.ui.home

import com.vision.field.core.model.FolderListItem
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.RecentProjectEntry
import com.vision.field.core.model.StorageRootInfo
import com.vision.field.core.model.WorkspaceLayoutState
import com.vision.field.core.storage.StorageAccessMode
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.ProjectCoordinatesResult
import com.vision.field.data.map.LocalMapOverlay
import com.vision.field.data.map.MapBaseLayer
import com.vision.field.data.map.MarkerColorMode
import com.vision.field.data.map.OfflineDownloadProgress
import com.vision.field.data.project.DropdownChoices
import com.vision.field.data.project.TrashEntry
import com.vision.field.sensors.FieldLocation
import com.vision.field.ui.theme.AppThemeMode

data class HomeUiState(
    val themeMode: AppThemeMode = AppThemeMode.SUNLIGHT,
    val gloveMode: Boolean = false,
    val autoSaveEnabled: Boolean = true,
    val storageAccessMode: StorageAccessMode = StorageAccessMode.LEGACY_RUNTIME_PERMISSIONS,
    val hasStoragePermission: Boolean = false,
    val storageRoots: List<StorageRootInfo> = emptyList(),
    val recentProjects: List<RecentProjectEntry> = emptyList(),
    val isBrowserOpen: Boolean = false,
    val browsingPath: String = "",
    val canNavigateUp: Boolean = false,
    val currentFolderSummary: ProjectFolderSummary? = null,
    val subfolders: List<FolderListItem> = emptyList(),
    val isBusy: Boolean = false,
    val openedProject: ProjectFolderSummary? = null,
    val tableData: ProjectTableData? = null,
    val dropdownChoices: DropdownChoices = DropdownChoices(),
    val selectedRowId: Long? = null,
    val trashEntries: List<TrashEntry> = emptyList(),
    val maskEnabled: Boolean = true,
    val maskOpacity: Float = 0.65f,
    val photoRevision: Int = 0,
    val coordinatesResult: ProjectCoordinatesResult? = null,
    val projectCrsOverrideSpec: String? = null,
    val isCrsDialogOpen: Boolean = false,
    val mapBaseLayer: MapBaseLayer = MapBaseLayer.OSM,
    val markerColorMode: MarkerColorMode = MarkerColorMode.BY_STATUS,
    val mapClusteringEnabled: Boolean = true,
    val mapLabelsEnabled: Boolean = true,
    val localOverlays: List<LocalMapOverlay> = emptyList(),
    val hasLocationPermission: Boolean = false,
    val fieldLocation: FieldLocation? = null,
    val compassAzimuthDeg: Float? = null,
    val isCompassAvailable: Boolean = false,
    val locationProviderStatusRu: String = "Геопозиция отключена",
    val offlineDownload: OfflineDownloadProgress = OfflineDownloadProgress(),
    val tileCacheSizeBytes: Long = 0L,
    val mapFocusRequestSeq: Int = 0,
    val mapOverlayFocusBounds: GeoBounds? = null,
    val mapOverlayFocusSeq: Int = 0,
    val writeAccessLabel: String = "",
    val needsSdCardGrant: Boolean = false,
    val isSdGrantDialogOpen: Boolean = false,
    val isDirty: Boolean = false,
    val isSaving: Boolean = false,
    val saveStatusMessage: String? = null,
    val layout: WorkspaceLayoutState = WorkspaceLayoutState(),
    val layoutInitialized: Boolean = false,
    val errorMessage: String? = null,
)
