package com.vision.field.ui.home

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.vision.field.core.model.PaneSlot
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.RecentProjectEntry
import com.vision.field.core.model.VisionObjectClass
import com.vision.field.core.model.WorkspaceLayoutState
import com.vision.field.core.model.WorkspaceSection
import com.vision.field.core.storage.AppPreferencesStore
import com.vision.field.core.storage.ProjectFolderInspector
import com.vision.field.core.storage.ProjectStorage
import com.vision.field.core.storage.ProjectStorageResolver
import com.vision.field.core.storage.ProjectWriteAccess
import com.vision.field.core.storage.StoragePermissionManager
import com.vision.field.core.storage.StorageVolumeLocator
import com.vision.field.data.crs.CrsTransformer
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.ProjectCoordinateResolver
import com.vision.field.data.map.GeoTiffOverlayProvider
import com.vision.field.data.map.LocalMapOverlay
import com.vision.field.data.map.MapBaseLayer
import com.vision.field.data.map.MarkerColorMode
import com.vision.field.data.map.MbtilesTileCache
import com.vision.field.data.map.NearestObjectFinder
import com.vision.field.data.map.NearestObjectMatch
import com.vision.field.data.map.OfflineBasemapScanner
import com.vision.field.data.map.OfflineTileDownloader
import com.vision.field.data.map.SpatialMarkerIndex
import com.vision.field.data.map.TileDiskStore
import com.vision.field.data.map.WebMercator
import com.vision.field.data.photo.CameraPhotoHelper
import com.vision.field.data.photo.PhotoTileLoader
import com.vision.field.data.project.AutoSaveCoordinator
import com.vision.field.data.project.DropdownChoicesLoader
import com.vision.field.data.project.ProjectFileOperations
import com.vision.field.data.project.ProjectRepository
import com.vision.field.data.project.ProjectTrashManager
import com.vision.field.sensors.CompassTracker
import com.vision.field.sensors.LocationTracker
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Главная модель экрана выбора папки проекта, загрузки/сохранения таблиц,
 * раскладки рабочего пространства (1 или 2 окна), операций над объектами и записи на SD-карту.
 */
class HomeViewModel(application: Application) : AndroidViewModel(application) {

    private val prefs = AppPreferencesStore(application)
    private val repository = ProjectRepository()
    private val fileOperations = ProjectFileOperations(repository)
    private val trashManager = ProjectTrashManager(repository, fileOperations)
    private val autoSaveCoordinator = AutoSaveCoordinator(viewModelScope) {
        performSaveOnIo()
    }

    val tileDiskStore = TileDiskStore(application.cacheDir)
    val mbtilesTileCache = MbtilesTileCache()
    val geoTiffOverlayProvider = GeoTiffOverlayProvider()
    private val offlineDownloader = OfflineTileDownloader(tileDiskStore, viewModelScope)
    private val locationTracker = LocationTracker(application)
    private val compassTracker = CompassTracker(application)

    private var currentStorage: ProjectStorage? = null
    private var pendingCaptureRowId: Long? = null
    private var pendingCaptureFile: File? = null

    private val _uiState = MutableStateFlow(
        HomeUiState(
            themeMode = prefs.getThemeMode(),
            gloveMode = prefs.isGloveMode(),
            autoSaveEnabled = prefs.isAutoSaveEnabled(),
            maskEnabled = prefs.isMaskEnabled(),
            maskOpacity = prefs.getMaskOpacity(),
            mapBaseLayer = MapBaseLayer.fromId(prefs.getMapBaseLayerId()),
            markerColorMode = MarkerColorMode.fromId(prefs.getMarkerColorModeId()),
            mapClusteringEnabled = prefs.isMapClusteringEnabled(),
            mapLabelsEnabled = prefs.isMapLabelsEnabled(),
            hasLocationPermission = locationTracker.hasLocationPermission(),
            isCompassAvailable = compassTracker.isAvailable,
            storageAccessMode = StoragePermissionManager.selectAccessMode(Build.VERSION.SDK_INT),
            hasStoragePermission = StoragePermissionManager.hasAllFilesAccess(application),
            recentProjects = prefs.getRecentProjects(),
        )
    )
    val uiState: StateFlow<HomeUiState> = _uiState.asStateFlow()

    init {
        refreshEnvironment()
        viewModelScope.launch {
            locationTracker.location.collect { loc ->
                compassTracker.updateReferenceLocation(loc)
                _uiState.update { it.copy(fieldLocation = loc) }
            }
        }
        viewModelScope.launch {
            locationTracker.providerStatusRu.collect { status ->
                _uiState.update { it.copy(locationProviderStatusRu = status) }
            }
        }
        viewModelScope.launch {
            compassTracker.azimuthDegrees.collect { deg ->
                _uiState.update { it.copy(compassAzimuthDeg = deg) }
            }
        }
        viewModelScope.launch {
            offlineDownloader.progress.collect { prog ->
                _uiState.update { it.copy(offlineDownload = prog) }
            }
        }
    }

    fun refreshEnvironment() {
        val ctx = getApplication<Application>()
        val hasPerm = StoragePermissionManager.hasAllFilesAccess(ctx)
        val hasLocPerm = locationTracker.hasLocationPermission()
        val accessMode = StoragePermissionManager.selectAccessMode(Build.VERSION.SDK_INT)

        viewModelScope.launch {
            val roots = if (hasPerm) {
                withContext(Dispatchers.IO) { StorageVolumeLocator.listStorageRoots(ctx) }
            } else {
                emptyList()
            }
            _uiState.update { state ->
                state.copy(
                    storageAccessMode = accessMode,
                    hasStoragePermission = hasPerm,
                    hasLocationPermission = hasLocPerm,
                    storageRoots = roots,
                    recentProjects = prefs.getRecentProjects(),
                )
            }
        }
    }

    fun cycleThemeMode() {
        val next = _uiState.value.themeMode.next()
        prefs.setThemeMode(next)
        _uiState.update { it.copy(themeMode = next) }
    }

    fun toggleGloveMode() {
        val next = !_uiState.value.gloveMode
        prefs.setGloveMode(next)
        _uiState.update { it.copy(gloveMode = next) }
    }

    fun toggleAutoSave() {
        val next = !_uiState.value.autoSaveEnabled
        prefs.setAutoSaveEnabled(next)
        _uiState.update { it.copy(autoSaveEnabled = next) }
        if (next && _uiState.value.isDirty && currentStorage != null) {
            autoSaveCoordinator.schedule()
        }
    }

    fun openFolderBrowser(startPath: String? = null) {
        val state = _uiState.value
        if (!state.hasStoragePermission) {
            _uiState.update {
                it.copy(errorMessage = "Сначала предоставьте приложению доступ к файлам устройства.")
            }
            return
        }

        val initialDir = sequenceOf(
            startPath,
            prefs.getLastBrowsePath(),
            state.storageRoots.firstOrNull()?.path,
        )
            .filterNotNull()
            .map { File(it) }
            .firstOrNull { it.exists() && it.isDirectory }

        if (initialDir == null) {
            _uiState.update {
                it.copy(errorMessage = "Не удалось обнаружить доступные накопители для просмотра папок.")
            }
            return
        }

        _uiState.update { it.copy(isBrowserOpen = true, errorMessage = null) }
        navigateToDirectory(initialDir.absolutePath)
    }

    fun closeFolderBrowser() {
        _uiState.update { it.copy(isBrowserOpen = false, errorMessage = null) }
    }

    fun navigateToDirectory(path: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true, errorMessage = null) }
            val dir = File(path)
            if (!dir.exists() || !dir.isDirectory) {
                _uiState.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "Папка не найдена или недоступна: $path",
                    )
                }
                return@launch
            }

            prefs.setLastBrowsePath(dir.absolutePath)
            val roots = _uiState.value.storageRoots.map { root ->
                runCatching { File(root.path).canonicalPath }.getOrElse { root.path }
            }.toSet()
            val canonicalDir = runCatching { dir.canonicalPath }.getOrElse { dir.absolutePath }
            val parent = dir.parentFile
            val canGoUp = parent != null && !roots.contains(canonicalDir) && parent.canRead()

            val (summary, subfolders) = withContext(Dispatchers.IO) {
                ProjectFolderInspector.inspect(dir) to ProjectFolderInspector.listSubfolders(dir)
            }

            _uiState.update {
                it.copy(
                    isBusy = false,
                    browsingPath = dir.absolutePath,
                    canNavigateUp = canGoUp,
                    currentFolderSummary = summary,
                    subfolders = subfolders,
                )
            }
        }
    }

    fun navigateUp() {
        val currentPath = _uiState.value.browsingPath
        if (currentPath.isBlank() || !_uiState.value.canNavigateUp) return
        val parent = File(currentPath).parentFile ?: return
        navigateToDirectory(parent.absolutePath)
    }

    fun openProjectFromPath(path: String) {
        viewModelScope.launch {
            if (currentStorage != null) {
                autoSaveCoordinator.flushIfPending()
            } else {
                autoSaveCoordinator.cancel()
            }
            _uiState.update { it.copy(isBusy = true, errorMessage = null, saveStatusMessage = null) }
            val dir = File(path)
            if (!dir.exists() || !dir.isDirectory) {
                _uiState.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "Папка проекта не найдена: $path",
                    )
                }
                return@launch
            }

            PhotoTileLoader.clearCache()
            geoTiffOverlayProvider.clear()
            mbtilesTileCache.close()
            val app = getApplication<Application>()
            val loadBundle = withContext(Dispatchers.IO) {
                val summary = ProjectFolderInspector.inspect(dir)
                val table = repository.loadProject(dir)
                val trash = trashManager.listTrashEntries(dir)
                val choices = DropdownChoicesLoader.load(app, dir)
                val access = ProjectStorageResolver.resolve(app, dir)
                LoadedBundle(summary, table, trash, choices, access)
            }

            val crsSpec = prefs.getProjectCrsOverride(dir.absolutePath)
            val (coordsRes, overlays, cacheBytes) = withContext(Dispatchers.Default) {
                val resolved = ProjectCoordinateResolver.resolve(loadBundle.tableData, crsSpec)
                val fallbackCrs = CrsTransformer.fromOverrideSpec(crsSpec)
                    ?: CrsTransformer.fromCrsInfo(loadBundle.tableData.crsInfo)
                val foundOverlays = withContext(Dispatchers.IO) {
                    OfflineBasemapScanner.scanProject(dir, fallbackCrs)
                }
                val bytes = withContext(Dispatchers.IO) { tileDiskStore.calculateDiskCacheBytes() }
                Triple(resolved, foundOverlays, bytes)
            }
            val updatedRecent = prefs.recordRecentProject(loadBundle.summary)

            when (val access = loadBundle.writeAccess) {
                is ProjectWriteAccess.Ready -> currentStorage = access.storage
                is ProjectWriteAccess.NeedsSdCardGrant -> currentStorage = null
            }
            val needsGrant = loadBundle.writeAccess is ProjectWriteAccess.NeedsSdCardGrant
            val savedLayout = prefs.getWorkspaceLayout()

            _uiState.update {
                it.copy(
                    isBusy = false,
                    isBrowserOpen = false,
                    openedProject = loadBundle.summary,
                    tableData = loadBundle.tableData,
                    dropdownChoices = loadBundle.choices,
                    selectedRowId = loadBundle.tableData.rows.firstOrNull()?.rowId,
                    trashEntries = loadBundle.trashEntries,
                    photoRevision = it.photoRevision + 1,
                    coordinatesResult = coordsRes,
                    projectCrsOverrideSpec = crsSpec,
                    isCrsDialogOpen = false,
                    localOverlays = overlays,
                    tileCacheSizeBytes = cacheBytes,
                    mapFocusRequestSeq = 0,
                    mapOverlayFocusBounds = null,
                    writeAccessLabel = loadBundle.writeAccess.labelRu,
                    needsSdCardGrant = needsGrant,
                    isSdGrantDialogOpen = needsGrant,
                    isDirty = false,
                    saveStatusMessage = "Загружено объектов: ${loadBundle.tableData.rows.size} (${loadBundle.tableData.sourceFormatLabel})",
                    layout = savedLayout ?: WorkspaceLayoutState(),
                    layoutInitialized = savedLayout != null,
                    recentProjects = updatedRecent,
                )
            }
            startOrientationSensorsIfAllowed()
        }
    }

    fun openRecentProject(entry: RecentProjectEntry) {
        if (!_uiState.value.hasStoragePermission) {
            _uiState.update {
                it.copy(errorMessage = "Для открытия проекта предоставьте доступ к файлам.")
            }
            return
        }
        openProjectFromPath(entry.folderPath)
    }

    fun removeRecentProject(folderPath: String) {
        val updated = prefs.removeRecentProject(folderPath)
        _uiState.update { it.copy(recentProjects = updated) }
    }

    // --- Управление раскладкой рабочего пространства (1 или 2 окна) ---

    fun initLayoutIfNeeded(isTablet: Boolean) {
        val state = _uiState.value
        if (state.layoutInitialized) return
        val defaultLayout = if (isTablet) {
            WorkspaceLayoutState(
                primary = WorkspaceSection.TABLE,
                secondary = WorkspaceSection.PHOTOS,
                splitRatio = 0.5f,
            )
        } else {
            WorkspaceLayoutState(
                primary = WorkspaceSection.TABLE,
                secondary = null,
                splitRatio = 0.5f,
            )
        }
        prefs.setWorkspaceLayout(defaultLayout)
        _uiState.update { it.copy(layout = defaultLayout, layoutInitialized = true) }
    }

    fun showSection(section: WorkspaceSection) {
        val next = _uiState.value.layout.showInFocused(section)
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next, layoutInitialized = true) }
    }

    fun openSplitWith(section: WorkspaceSection) {
        val next = _uiState.value.layout.openSplit(section)
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next, layoutInitialized = true) }
    }

    fun applyLayoutPreset(first: WorkspaceSection, second: WorkspaceSection) {
        val next = _uiState.value.layout.applyPreset(first, second)
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next, layoutInitialized = true) }
    }

    fun closePane(slot: PaneSlot) {
        val next = _uiState.value.layout.closeSlot(slot)
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next, layoutInitialized = true) }
    }

    fun closeSecondaryPane() {
        val next = _uiState.value.layout.closeSecondary()
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next, layoutInitialized = true) }
    }

    fun swapPanes() {
        val next = _uiState.value.layout.swap()
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next) }
    }

    fun setSplitRatio(ratio: Float, persist: Boolean) {
        val next = _uiState.value.layout.withRatio(ratio)
        if (persist) {
            prefs.setWorkspaceLayout(next)
        }
        _uiState.update { it.copy(layout = next) }
    }

    fun focusPane(slot: PaneSlot) {
        val current = _uiState.value.layout
        if (current.activeSlot() == slot && current.focused == slot) return
        _uiState.update { it.copy(layout = it.layout.focus(slot)) }
    }

    fun toggleMaximize(slot: PaneSlot) {
        _uiState.update { it.copy(layout = it.layout.toggleMaximize(slot)) }
    }

    fun toggleFullscreen() {
        _uiState.update { it.copy(layout = it.layout.toggleFullscreen()) }
    }

    fun returnFromDetailSection() {
        val layout = _uiState.value.layout
        val target = layout.returnSection ?: return
        val next = layout.showInFocused(target).copy(returnSection = null)
        prefs.setWorkspaceLayout(next)
        _uiState.update { it.copy(layout = next) }
    }

    fun navigateBack(): Boolean {
        val layout = _uiState.value.layout
        if (layout.fullscreen) {
            _uiState.update { it.copy(layout = it.layout.toggleFullscreen()) }
            return true
        }
        if (layout.maximized != null) {
            _uiState.update { it.copy(layout = it.layout.copy(maximized = null)) }
            return true
        }
        val ret = layout.returnSection
        if (ret != null) {
            val next = layout.showInFocused(ret).copy(returnSection = null)
            prefs.setWorkspaceLayout(next)
            _uiState.update { it.copy(layout = next) }
            return true
        }
        return false
    }

    // --- Выбор объекта и переходы ---

    fun selectRow(rowId: Long) {
        _uiState.update { it.copy(selectedRowId = rowId) }
    }

    fun openPhotosForRow(rowId: Long) {
        val nextLayout = _uiState.value.layout.showForRow(WorkspaceSection.PHOTOS)
        prefs.setWorkspaceLayout(nextLayout)
        _uiState.update {
            it.copy(
                selectedRowId = rowId,
                layout = nextLayout,
                layoutInitialized = true,
            )
        }
    }

    fun openCardForRow(rowId: Long) {
        val nextLayout = _uiState.value.layout.showForRow(WorkspaceSection.CARD)
        prefs.setWorkspaceLayout(nextLayout)
        _uiState.update {
            it.copy(
                selectedRowId = rowId,
                layout = nextLayout,
                layoutInitialized = true,
            )
        }
    }

    fun showSelectedRowOnMap(rowId: Long) {
        val currentLayout = _uiState.value.layout
        val nextLayout = if (currentLayout.primary == WorkspaceSection.MAP || currentLayout.secondary == WorkspaceSection.MAP) {
            currentLayout
        } else {
            currentLayout.showInFocused(WorkspaceSection.MAP)
        }
        prefs.setWorkspaceLayout(nextLayout)
        _uiState.update {
            it.copy(
                selectedRowId = rowId,
                layout = nextLayout,
                layoutInitialized = true,
                mapFocusRequestSeq = it.mapFocusRequestSeq + 1,
            )
        }
    }

    // --- Карта, ориентирование (GPS/компас) и офлайн-подложки (Этапы 6–8) ---

    fun setMapBaseLayer(layer: MapBaseLayer) {
        prefs.setMapBaseLayerId(layer.id)
        _uiState.update { it.copy(mapBaseLayer = layer) }
    }

    fun setMarkerColorMode(mode: MarkerColorMode) {
        prefs.setMarkerColorModeId(mode.id)
        _uiState.update { it.copy(markerColorMode = mode) }
    }

    fun setMapClusteringEnabled(enabled: Boolean) {
        prefs.setMapClusteringEnabled(enabled)
        _uiState.update { it.copy(mapClusteringEnabled = enabled) }
    }

    fun setMapLabelsEnabled(enabled: Boolean) {
        prefs.setMapLabelsEnabled(enabled)
        _uiState.update { it.copy(mapLabelsEnabled = enabled) }
    }

    fun toggleLocalOverlay(id: String, enabled: Boolean) {
        _uiState.update { state ->
            state.copy(
                localOverlays = state.localOverlays.map { o ->
                    if (o.id == id) o.copy(enabled = enabled) else o
                }
            )
        }
    }

    fun setLocalOverlayOpacity(id: String, opacity: Float) {
        val clamped = opacity.coerceIn(0.15f, 1.0f)
        _uiState.update { state ->
            state.copy(
                localOverlays = state.localOverlays.map { o ->
                    if (o.id == id) o.copy(opacity = clamped) else o
                }
            )
        }
    }

    fun focusOverlayBounds(bounds: GeoBounds) {
        _uiState.update {
            it.copy(
                mapOverlayFocusBounds = bounds,
                mapOverlayFocusSeq = it.mapOverlayFocusSeq + 1,
            )
        }
    }

    fun addExternalLocalOverlay(uri: Uri) {
        val app = getApplication<Application>()
        viewModelScope.launch {
            _uiState.update { it.copy(isBusy = true, errorMessage = null) }
            val result = withContext(Dispatchers.IO) {
                val displayName = resolveUriFileName(uri) ?: "overlay_${System.currentTimeMillis()}"
                val lower = displayName.lowercase()
                if (!lower.endsWith(".mbtiles") && !lower.endsWith(".tif") && !lower.endsWith(".tiff")) {
                    return@withContext Result.failure<LocalMapOverlay>(
                        IllegalArgumentException("Выберите файл формата .mbtiles, .tif или .tiff")
                    )
                }
                val destDir = File(app.cacheDir, "imported_overlays").apply { mkdirs() }
                val destFile = File(destDir, displayName)
                app.contentResolver.openInputStream(uri)?.use { input ->
                    destFile.outputStream().use { output -> input.copyTo(output) }
                } ?: return@withContext Result.failure(IllegalStateException("Не удалось прочитать выбранный файл"))

                val state = _uiState.value
                val fallbackCrs = CrsTransformer.fromOverrideSpec(state.projectCrsOverrideSpec)
                    ?: CrsTransformer.fromCrsInfo(state.tableData?.crsInfo)
                val overlay = OfflineBasemapScanner.inspectFile(destFile, fallbackCrs)
                    ?: return@withContext Result.failure(IllegalStateException("Неизвестный формат подложки"))
                Result.success(overlay)
            }

            result.fold(
                onSuccess = { overlay ->
                    _uiState.update { state ->
                        val updated = state.localOverlays.filterNot { it.id == overlay.id } + overlay
                        state.copy(
                            isBusy = false,
                            localOverlays = updated,
                            mapOverlayFocusBounds = overlay.bounds,
                            mapOverlayFocusSeq = if (overlay.bounds != null) state.mapOverlayFocusSeq + 1 else state.mapOverlayFocusSeq,
                            saveStatusMessage = "Подключён слой: ${overlay.displayName} (${overlay.detailsRu})",
                        )
                    }
                },
                onFailure = { ex ->
                    _uiState.update {
                        it.copy(
                            isBusy = false,
                            errorMessage = ex.message ?: "Не удалось подключить файл подложки",
                        )
                    }
                },
            )
        }
    }

    private fun resolveUriFileName(uri: Uri): String? {
        val resolver = getApplication<Application>().contentResolver
        runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val name = cursor.getString(0)?.trim()
                    if (!name.isNullOrEmpty()) return name
                }
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() }
    }

    fun startOrientationSensorsIfAllowed() {
        val hasPerm = locationTracker.hasLocationPermission()
        _uiState.update {
            it.copy(
                hasLocationPermission = hasPerm,
                isCompassAvailable = compassTracker.isAvailable,
            )
        }
        if (_uiState.value.openedProject != null) {
            if (hasPerm) locationTracker.start()
            compassTracker.start()
        }
    }

    fun stopOrientationSensors() {
        locationTracker.stop()
        compassTracker.stop()
    }

    fun onLocationPermissionResult(granted: Boolean) {
        val actual = granted || locationTracker.hasLocationPermission()
        _uiState.update { it.copy(hasLocationPermission = actual) }
        if (actual && _uiState.value.openedProject != null) {
            locationTracker.start()
            compassTracker.start()
        } else if (!actual) {
            _uiState.update {
                it.copy(errorMessage = "Разрешение на геопозицию не выдано. Точка GPS на карте недоступна.")
            }
        }
    }

    fun findAndSelectNearestObject(onlyUnfilled: Boolean): NearestObjectMatch? {
        val state = _uiState.value
        val loc = state.fieldLocation
        if (loc == null) {
            _uiState.update {
                it.copy(errorMessage = "Координаты GPS/ГЛОНАСС ещё не определены. Подождите фиксации спутников.")
            }
            return null
        }
        val index = SpatialMarkerIndex.build(state.tableData, state.coordinatesResult)
        val match = NearestObjectFinder.findNearest(loc.toWgs84(), index.allMarkers, onlyUnfilled = onlyUnfilled)
        if (match == null) {
            val msg = if (onlyUnfilled) {
                "Все объекты с координатами уже заполнены!"
            } else {
                "На участке нет объектов с известными координатами."
            }
            _uiState.update { it.copy(saveStatusMessage = msg) }
            return null
        }
        val distText = WebMercator.formatDistanceRu(match.distanceMeters)
        val degText = "${match.bearingDegrees.toInt()}°"
        _uiState.update {
            it.copy(
                selectedRowId = match.marker.rowId,
                mapFocusRequestSeq = it.mapFocusRequestSeq + 1,
                saveStatusMessage = "Ближайший объект: ${match.marker.shortLabel} — $distText (${match.cardinalRu}, $degText)",
            )
        }
        return match
    }

    fun startOfflineDownload(bounds: GeoBounds, layer: MapBaseLayer, minZoom: Int, maxZoom: Int) {
        offlineDownloader.startDownload(bounds, layer, minZoom, maxZoom) {
            refreshTileCacheSize()
        }
    }

    fun togglePauseOfflineDownload() {
        offlineDownloader.togglePause()
    }

    fun cancelOfflineDownload() {
        offlineDownloader.cancel()
        refreshTileCacheSize()
    }

    fun refreshTileCacheSize() {
        viewModelScope.launch {
            val bytes = withContext(Dispatchers.IO) { tileDiskStore.calculateDiskCacheBytes() }
            _uiState.update { it.copy(tileCacheSizeBytes = bytes) }
        }
    }

    fun clearTileCache() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { tileDiskStore.clearDiskCache() }
            _uiState.update {
                it.copy(
                    tileCacheSizeBytes = 0L,
                    saveStatusMessage = "Хранилище загруженных фрагментов карты очищено.",
                )
            }
        }
    }

    fun setMaskEnabled(enabled: Boolean) {
        prefs.setMaskEnabled(enabled)
        _uiState.update { it.copy(maskEnabled = enabled) }
    }

    fun setMaskOpacity(opacity: Float) {
        val clamped = opacity.coerceIn(0.2f, 1f)
        prefs.setMaskOpacity(clamped)
        _uiState.update { it.copy(maskOpacity = clamped) }
    }

    // --- Разрешение на запись на съёмную SD-карту (SAF) ---

    fun openSdGrantDialog() {
        _uiState.update { it.copy(isSdGrantDialogOpen = true) }
    }

    fun dismissSdGrantDialog() {
        _uiState.update { it.copy(isSdGrantDialogOpen = false) }
    }

    fun buildSdCardGrantIntent(): Intent? {
        val dir = _uiState.value.tableData?.projectDir ?: return null
        return ProjectStorageResolver.buildSdCardGrantIntent(getApplication(), dir)
    }

    fun onSdCardGrantResult(uri: Uri?) {
        if (uri == null) return
        val dir = _uiState.value.tableData?.projectDir ?: return
        viewModelScope.launch {
            val access = withContext(Dispatchers.IO) {
                ProjectStorageResolver.onGrantResult(getApplication(), uri, dir)
            }
            when (access) {
                is ProjectWriteAccess.Ready -> {
                    currentStorage = access.storage
                    _uiState.update {
                        it.copy(
                            writeAccessLabel = access.labelRu,
                            needsSdCardGrant = false,
                            isSdGrantDialogOpen = false,
                            errorMessage = null,
                            saveStatusMessage = "Доступ на запись на SD-карту предоставлен.",
                        )
                    }
                    if (_uiState.value.isDirty) {
                        saveProjectNow()
                    }
                }
                is ProjectWriteAccess.NeedsSdCardGrant -> {
                    currentStorage = null
                    _uiState.update {
                        it.copy(
                            writeAccessLabel = access.labelRu,
                            needsSdCardGrant = true,
                            isSdGrantDialogOpen = false,
                            errorMessage = "Выбрана папка, не содержащая проект. Выберите корень SD-карты или папку проекта.",
                        )
                    }
                }
            }
        }
    }

    private fun requireStorageOrPrompt(): ProjectStorage? {
        val storage = currentStorage
        if (storage == null) {
            _uiState.update {
                it.copy(
                    needsSdCardGrant = true,
                    isSdGrantDialogOpen = true,
                    errorMessage = "Нет разрешения на запись на SD-карту. Нажмите «Разрешить запись на карту памяти».",
                )
            }
        }
        return storage
    }

    // --- Редактирование и файловые операции ---

    fun updateRowFields(rowId: Long, updates: Map<String, String>) {
        val currentTable = _uiState.value.tableData ?: return
        val nextTable = currentTable.updateRow(rowId, updates)
        val nextCoords = ProjectCoordinateResolver.resolve(nextTable, _uiState.value.projectCrsOverrideSpec)
        _uiState.update {
            it.copy(
                tableData = nextTable,
                coordinatesResult = nextCoords,
                isDirty = true,
                saveStatusMessage = null,
                errorMessage = null,
            )
        }
        if (_uiState.value.autoSaveEnabled && currentStorage != null) {
            autoSaveCoordinator.schedule()
        }
    }

    fun changeRowClass(rowId: Long, targetClass: VisionObjectClass) {
        val tableData = _uiState.value.tableData ?: return
        val storage = requireStorageOrPrompt() ?: return
        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: tableData
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val result = withContext(Dispatchers.IO) {
                fileOperations.changeObjectClass(latestTable, rowId, targetClass, storage)
            }
            if (result.success) {
                refreshProjectStateAfterMutation(
                    updatedTable = result.updatedTableData ?: latestTable,
                    preferredSelectedRowId = rowId,
                    statusMessage = result.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = result.message,
                    )
                }
            }
        }
    }

    fun renumberProject() {
        val tableData = _uiState.value.tableData ?: return
        val storage = requireStorageOrPrompt() ?: return
        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: tableData
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val result = withContext(Dispatchers.IO) {
                fileOperations.renumberAllObjects(latestTable, storage = storage)
            }
            if (result.success) {
                refreshProjectStateAfterMutation(
                    updatedTable = result.updatedTableData ?: latestTable,
                    preferredSelectedRowId = _uiState.value.selectedRowId,
                    statusMessage = result.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = result.message,
                    )
                }
            }
        }
    }

    fun deleteRowToTrash(rowId: Long, renumberAfter: Boolean) {
        val tableData = _uiState.value.tableData ?: return
        val storage = requireStorageOrPrompt() ?: return
        val idx = tableData.rows.indexOfFirst { it.rowId == rowId }
        val fallbackSelectedId = when {
            idx < 0 -> _uiState.value.selectedRowId
            else -> (tableData.rows.getOrNull(idx + 1) ?: tableData.rows.getOrNull(idx - 1))?.rowId
        }

        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: tableData
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val result = withContext(Dispatchers.IO) {
                trashManager.moveObjectToTrash(latestTable, rowId, renumberAfter = renumberAfter, storage = storage)
            }
            if (result.success) {
                val updatedTable = result.updatedTableData ?: latestTable
                val nextSelected = if (_uiState.value.selectedRowId == rowId) {
                    fallbackSelectedId ?: updatedTable.rows.firstOrNull()?.rowId
                } else {
                    _uiState.value.selectedRowId
                }
                refreshProjectStateAfterMutation(
                    updatedTable = updatedTable,
                    preferredSelectedRowId = nextSelected,
                    statusMessage = result.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = result.message,
                    )
                }
            }
        }
    }

    fun restoreTrashEntry(entryId: String) {
        val tableData = _uiState.value.tableData ?: return
        val storage = requireStorageOrPrompt() ?: return
        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: tableData
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val result = withContext(Dispatchers.IO) {
                trashManager.restoreFromTrash(latestTable, entryId, storage)
            }
            if (result.success) {
                val updated = result.updatedTableData ?: latestTable
                refreshProjectStateAfterMutation(
                    updatedTable = updated,
                    preferredSelectedRowId = updated.rows.lastOrNull()?.rowId,
                    statusMessage = result.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = result.message,
                    )
                }
            }
        }
    }

    fun emptyProjectTrash() {
        val dir = _uiState.value.openedProject?.let { File(it.folderPath) } ?: return
        val storage = requireStorageOrPrompt() ?: return
        viewModelScope.launch {
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val ok = withContext(Dispatchers.IO) { trashManager.emptyTrash(dir, storage) }
            val entries = withContext(Dispatchers.IO) { trashManager.listTrashEntries(dir) }
            _uiState.update {
                it.copy(
                    isSaving = false,
                    trashEntries = entries,
                    saveStatusMessage = if (ok) "Корзина проекта очищена." else "Не удалось полностью очистить корзину.",
                )
            }
        }
    }

    fun prepareCameraCapture(rowId: Long): Uri? {
        requireStorageOrPrompt() ?: return null
        val ctx = getApplication<Application>()
        val captureDir = File(ctx.cacheDir, "camera_capture")
        if (!captureDir.exists() && !captureDir.mkdirs()) {
            _uiState.update { it.copy(errorMessage = "Не удалось подготовить временную папку для камеры.") }
            return null
        }
        val tmpFile = File(captureDir, "capture_${System.currentTimeMillis()}.jpg")
        pendingCaptureRowId = rowId
        pendingCaptureFile = tmpFile
        return runCatching {
            FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", tmpFile)
        }.onFailure { ex ->
            pendingCaptureRowId = null
            pendingCaptureFile = null
            _uiState.update { it.copy(errorMessage = "Не удалось запустить камеру: ${ex.message ?: "сбой доступа"}") }
        }.getOrNull()
    }

    fun onCameraCaptureResult(success: Boolean) {
        val rowId = pendingCaptureRowId
        val tmpFile = pendingCaptureFile
        pendingCaptureRowId = null
        pendingCaptureFile = null

        if (!success || rowId == null || tmpFile == null) {
            runCatching { tmpFile?.delete() }
            return
        }

        val currentTable = _uiState.value.tableData
        val storage = currentStorage
        if (currentTable == null || storage == null) {
            runCatching { tmpFile.delete() }
            if (storage == null) requireStorageOrPrompt()
            return
        }

        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: currentTable
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val res = withContext(Dispatchers.IO) {
                CameraPhotoHelper.commitCapturedPhoto(latestTable, rowId, tmpFile, repository, storage)
            }
            if (res.success) {
                refreshProjectStateAfterMutation(
                    updatedTable = res.updatedTableData ?: latestTable,
                    preferredSelectedRowId = rowId,
                    statusMessage = res.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = res.message,
                    )
                }
            }
        }
    }

    fun deletePhotoToTrash(rowId: Long, photoFile: File) {
        val currentTable = _uiState.value.tableData ?: return
        val storage = requireStorageOrPrompt() ?: return
        viewModelScope.launch {
            autoSaveCoordinator.flushIfPending()
            val latestTable = _uiState.value.tableData ?: currentTable
            _uiState.update { it.copy(isSaving = true, errorMessage = null) }
            val res = withContext(Dispatchers.IO) {
                trashManager.moveSinglePhotoToTrash(latestTable, rowId, photoFile, storage)
            }
            if (res.success) {
                refreshProjectStateAfterMutation(
                    updatedTable = res.updatedTableData ?: latestTable,
                    preferredSelectedRowId = rowId,
                    statusMessage = res.message,
                )
            } else {
                _uiState.update {
                    it.copy(
                        isSaving = false,
                        errorMessage = res.message,
                    )
                }
            }
        }
    }

    fun reportError(message: String) {
        _uiState.update { it.copy(errorMessage = message) }
    }

    fun openCrsPicker() {
        _uiState.update { it.copy(isCrsDialogOpen = true) }
    }

    fun closeCrsPicker() {
        _uiState.update { it.copy(isCrsDialogOpen = false) }
    }

    fun applyProjectCrsOverride(overrideSpec: String?) {
        val tableData = _uiState.value.tableData ?: return
        val projectPath = tableData.projectDir.absolutePath
        prefs.setProjectCrsOverride(projectPath, overrideSpec)
        viewModelScope.launch {
            val nextCoords = withContext(Dispatchers.Default) {
                ProjectCoordinateResolver.resolve(tableData, overrideSpec)
            }
            _uiState.update {
                it.copy(
                    projectCrsOverrideSpec = overrideSpec,
                    coordinatesResult = nextCoords,
                    isCrsDialogOpen = false,
                    saveStatusMessage = "СК: ${nextCoords.effectiveCrsLabel} (точек: ${nextCoords.resolvedCount})",
                )
            }
        }
    }

    fun saveProjectNow() {
        autoSaveCoordinator.cancel()
        if (requireStorageOrPrompt() == null) return
        viewModelScope.launch {
            performSaveOnIo()
        }
    }

    private suspend fun performSaveOnIo() {
        val currentTable = _uiState.value.tableData ?: return
        val storage = currentStorage ?: run {
            _uiState.update {
                it.copy(
                    needsSdCardGrant = true,
                    isSdGrantDialogOpen = true,
                    errorMessage = "Нет разрешения на запись на SD-карту. Нажмите «Разрешить запись на карту памяти».",
                )
            }
            return
        }
        if (_uiState.value.isSaving) return
        _uiState.update { it.copy(isSaving = true, errorMessage = null) }
        val result = withContext(Dispatchers.IO) {
            repository.saveProject(currentTable, storage)
        }
        if (result.success) {
            val savedTable = result.updatedTableData ?: currentTable
            val refreshedSummary = withContext(Dispatchers.IO) {
                ProjectFolderInspector.inspect(savedTable.projectDir)
            }
            val updatedRecent = prefs.recordRecentProject(refreshedSummary)
            _uiState.update {
                it.copy(
                    isSaving = false,
                    isDirty = false,
                    openedProject = refreshedSummary,
                    tableData = savedTable,
                    recentProjects = updatedRecent,
                    saveStatusMessage = result.message,
                )
            }
        } else {
            _uiState.update {
                it.copy(
                    isSaving = false,
                    errorMessage = result.message,
                )
            }
        }
    }

    private suspend fun refreshProjectStateAfterMutation(
        updatedTable: ProjectTableData,
        preferredSelectedRowId: Long?,
        statusMessage: String,
    ) {
        PhotoTileLoader.clearCache()
        val crsSpec = _uiState.value.projectCrsOverrideSpec
        val (summary, trashList, coords) = withContext(Dispatchers.IO) {
            Triple(
                ProjectFolderInspector.inspect(updatedTable.projectDir),
                trashManager.listTrashEntries(updatedTable.projectDir),
                ProjectCoordinateResolver.resolve(updatedTable, crsSpec),
            )
        }
        val updatedRecent = prefs.recordRecentProject(summary)
        val safeSelected = preferredSelectedRowId?.takeIf { id -> updatedTable.rows.any { it.rowId == id } }
            ?: updatedTable.rows.firstOrNull()?.rowId

        _uiState.update {
            it.copy(
                isSaving = false,
                isDirty = false,
                openedProject = summary,
                tableData = updatedTable,
                selectedRowId = safeSelected,
                trashEntries = trashList,
                photoRevision = it.photoRevision + 1,
                coordinatesResult = coords,
                recentProjects = updatedRecent,
                saveStatusMessage = statusMessage,
                errorMessage = null,
            )
        }
    }

    fun closeOpenedProject() {
        viewModelScope.launch {
            if (currentStorage != null) {
                autoSaveCoordinator.flushIfPending()
            } else {
                autoSaveCoordinator.cancel()
            }
            PhotoTileLoader.clearCache()
            geoTiffOverlayProvider.clear()
            mbtilesTileCache.close()
            offlineDownloader.cancel()
            stopOrientationSensors()
            currentStorage = null
            _uiState.update {
                it.copy(
                    openedProject = null,
                    tableData = null,
                    selectedRowId = null,
                    trashEntries = emptyList(),
                    coordinatesResult = null,
                    projectCrsOverrideSpec = null,
                    isCrsDialogOpen = false,
                    localOverlays = emptyList(),
                    mapFocusRequestSeq = 0,
                    mapOverlayFocusBounds = null,
                    writeAccessLabel = "",
                    needsSdCardGrant = false,
                    isSdGrantDialogOpen = false,
                    isDirty = false,
                    saveStatusMessage = null,
                    layout = it.layout.copy(fullscreen = false, maximized = null, returnSection = null),
                    errorMessage = null,
                )
            }
        }
    }

    override fun onCleared() {
        super.onCleared()
        stopOrientationSensors()
        offlineDownloader.cancel()
        mbtilesTileCache.close()
        geoTiffOverlayProvider.clear()
    }

    fun clearStatusMessage() {
        _uiState.update { it.copy(saveStatusMessage = null) }
    }

    fun dismissError() {
        _uiState.update { it.copy(errorMessage = null) }
    }

    private data class LoadedBundle(
        val summary: com.vision.field.core.model.ProjectFolderSummary,
        val tableData: ProjectTableData,
        val trashEntries: List<com.vision.field.data.project.TrashEntry>,
        val choices: com.vision.field.data.project.DropdownChoices,
        val writeAccess: ProjectWriteAccess,
    )
}
