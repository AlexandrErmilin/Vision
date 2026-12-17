package com.vision.field.ui.map

import android.graphics.Bitmap
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Badge
import androidx.compose.material.icons.filled.CenterFocusStrong
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.GpsFixed
import androidx.compose.material.icons.filled.Layers
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.NearMe
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectTableData
import com.vision.field.data.crs.GeoBounds
import com.vision.field.data.crs.ProjectCoordinatesResult
import com.vision.field.data.crs.Wgs84Point
import com.vision.field.data.map.GeoTiffOverlayProvider
import com.vision.field.data.map.LocalOverlayKind
import com.vision.field.data.map.MapBaseLayer
import com.vision.field.data.map.MbtilesTileCache
import com.vision.field.data.map.SpatialMarkerIndex
import com.vision.field.data.map.TileDiskStore
import com.vision.field.data.map.WebMercator
import com.vision.field.sensors.FieldLocation
import com.vision.field.ui.home.HomeUiState
import com.vision.field.ui.home.HomeViewModel
import com.vision.field.ui.theme.AppThemeMode
import com.vision.field.ui.theme.LocalVisionExtraColors
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

private enum class MapFollowMode {
    FREE,
    FOLLOW_GPS,
    FOLLOW_COMPASS,
}

/**
 * Интерактивная карта участка с подложками OSM/OTM/Спутник, сеткой, слоями MBTiles и GeoTIFF,
 * быстрой отрисовкой до 5 000 объектов, позицией GPS/ГЛОНАСС, лучом компаса и навигацией к ближайшему дереву.
 */
@Composable
fun FieldMapPane(
    state: HomeUiState,
    viewModel: HomeViewModel,
    isImeVisible: Boolean,
    onRequestLocationPermission: () -> Unit,
    onPickOverlayFile: () -> Unit,
) {
    val tableData: ProjectTableData? = state.tableData
    val coordsResult: ProjectCoordinatesResult? = state.coordinatesResult
    val metrics = LocalVisionTouchMetrics.current
    val extra = LocalVisionExtraColors.current
    val density = LocalDensity.current
    val scope = rememberCoroutineScope()

    val markerIndex = remember(tableData, coordsResult) {
        SpatialMarkerIndex.build(tableData, coordsResult)
    }
    val selectedRow = remember(tableData, state.selectedRowId) {
        tableData?.rows?.firstOrNull { it.rowId == state.selectedRowId }
    }
    val selectedMarker = remember(markerIndex, state.selectedRowId) {
        state.selectedRowId?.let { markerIndex.byRowId[it] }
    }

    var centerLat by remember(state.openedProject?.folderPath) {
        mutableDoubleStateOf(coordsResult?.bounds?.centerLat ?: 59.9386)
    }
    var centerLon by remember(state.openedProject?.folderPath) {
        mutableDoubleStateOf(coordsResult?.bounds?.centerLon ?: 30.3141)
    }
    var zoom by remember(state.openedProject?.folderPath) { mutableDoubleStateOf(16.0) }
    var followMode by remember { mutableStateOf(MapFollowMode.FREE) }
    var initialFitDone by remember(state.openedProject?.folderPath) { mutableStateOf(false) }

    var showLayersDialog by remember { mutableStateOf(false) }
    var showOfflineDialog by remember { mutableStateOf(false) }
    var showNearestMenu by remember { mutableStateOf(false) }

    // Счётчик перерисовок при подгрузке плиток с диска/сети и ортофотопланов
    var tileRevision by remember { mutableIntStateOf(0) }
    val pendingLoads = remember { HashSet<String>() }
    var lastViewportWidthPx by remember { mutableFloatStateOf(800f) }
    var lastViewportHeightPx by remember { mutableFloatStateOf(600f) }

    // Синхронизация вращения карты в режиме «По компасу»
    val rawCompass = state.compassAzimuthDeg
    val mapRotationDeg = if (followMode == MapFollowMode.FOLLOW_COMPASS && rawCompass != null) {
        -rawCompass
    } else {
        0f
    }

    // При обновлении геопозиции центрируем камеру, если активен режим слежения
    LaunchedEffect(state.fieldLocation, followMode) {
        val loc = state.fieldLocation ?: return@LaunchedEffect
        if (followMode != MapFollowMode.FREE) {
            centerLat = loc.lat
            centerLon = loc.lon
        }
    }

    // Принудительный переход к выбранному объекту (из таблицы или кнопкой «Ближайшее дерево»)
    LaunchedEffect(state.mapFocusRequestSeq) {
        if (state.mapFocusRequestSeq > 0) {
            val pt = state.selectedRowId?.let { coordsResult?.pointsByRowId?.get(it) }
            if (pt != null && pt.isValid()) {
                followMode = MapFollowMode.FREE
                centerLat = pt.lat
                centerLon = pt.lon
                if (zoom < 18.0) zoom = 18.5
            }
        }
    }

    // Принудительный переход к границам выбранного локального слоя (GeoTIFF / MBTiles)
    LaunchedEffect(state.mapOverlayFocusSeq) {
        val b = state.mapOverlayFocusBounds
        if (state.mapOverlayFocusSeq > 0 && b != null) {
            followMode = MapFollowMode.FREE
            centerLat = b.centerLat
            centerLon = b.centerLon
            zoom = 16.5
        }
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val widthPx = with(density) { maxWidth.toPx() }.coerceAtLeast(1f)
        val heightPx = with(density) { maxHeight.toPx() }.coerceAtLeast(1f)
        lastViewportWidthPx = widthPx
        lastViewportHeightPx = heightPx
        val paneHeightDp = maxHeight

        // Однократная подгонка охвата при открытии проекта
        LaunchedEffect(initialFitDone, coordsResult?.bounds, widthPx, heightPx) {
            val bounds = coordsResult?.bounds ?: return@LaunchedEffect
            if (!initialFitDone && widthPx > 32f && heightPx > 32f) {
                val (fitCenter, fitZoom) = WebMercator.computeFitCamera(bounds, widthPx, heightPx, paddingPx = 64f)
                centerLat = fitCenter.lat
                centerLon = fitCenter.lon
                zoom = fitZoom
                initialFitDone = true
            }
        }

        // Предзагрузка растровых обзоров включённых GeoTIFF слоёв в ОЗУ
        LaunchedEffect(state.localOverlays, state.projectCrsOverrideSpec) {
            val fallbackCrs = com.vision.field.data.crs.CrsTransformer.fromOverrideSpec(state.projectCrsOverrideSpec)
                ?: com.vision.field.data.crs.CrsTransformer.fromCrsInfo(tableData?.crsInfo)
            state.localOverlays.forEach { overlay ->
                if (overlay.enabled && overlay.kind == LocalOverlayKind.GEOTIFF) {
                    val existing = viewModel.geoTiffOverlayProvider.getMemoryBitmap(overlay.file.absolutePath)
                    if (existing == null) {
                        scope.launch {
                            val (_, bmp) = viewModel.geoTiffOverlayProvider.loadOverviewBitmap(
                                file = overlay.file,
                                fallbackCrs = fallbackCrs,
                                maxTargetDim = 768,
                            )
                            if (bmp != null) tileRevision++
                        }
                    }
                }
            }
        }

        val currentCenterLat by rememberUpdatedState(centerLat)
        val currentCenterLon by rememberUpdatedState(centerLon)
        val currentZoom by rememberUpdatedState(zoom)
        val currentRotation by rememberUpdatedState(mapRotationDeg)
        val currentMarkerIndex by rememberUpdatedState(markerIndex)
        val currentClustering by rememberUpdatedState(state.mapClusteringEnabled)
        val currentSelectedId by rememberUpdatedState(state.selectedRowId)
        val hitRadiusPx = with(density) { (if (metrics.gloveMode) 36.dp else 28.dp).toPx() }
        val clusterCellPx = with(density) { 52.dp.toPx() }

        val mapBgColor = when (state.themeMode) {
            AppThemeMode.DARK -> Color(0xFF1A1F26)
            AppThemeMode.SUNLIGHT -> Color(0xFFF3F6F4)
            AppThemeMode.LIGHT -> Color(0xFFEDF2EE)
        }
        val gridLineColor = when (state.themeMode) {
            AppThemeMode.DARK -> Color(0xFF394654)
            else -> Color(0xFFBAC8BE)
        }
        val isDarkMap = state.themeMode == AppThemeMode.DARK

        Canvas(
            modifier = Modifier
                .fillMaxSize()
                .clipToBounds()
                .background(mapBgColor)
                .pointerInput(Unit) {
                    detectTransformGestures { centroid, pan, gestureZoom, _ ->
                        if (pan != Offset.Zero) {
                            followMode = MapFollowMode.FREE
                        }
                        val prevZoom = currentZoom
                        val nextZoom = if (gestureZoom != 1f) {
                            (prevZoom + kotlin.math.ln(gestureZoom.toDouble()) / kotlin.math.ln(2.0))
                                .coerceIn(WebMercator.MIN_ZOOM, WebMercator.MAX_ZOOM)
                        } else {
                            prevZoom
                        }

                        val rotRad = Math.toRadians(-currentRotation.toDouble())
                        val cosR = cos(rotRad)
                        val sinR = sin(rotRad)
                        val unrotPanX = pan.x * cosR - pan.y * sinR
                        val unrotPanY = pan.x * sinR + pan.y * cosR

                        val oldWorld = WebMercator.worldSize(prevZoom)
                        var nx = WebMercator.lonToNormX(currentCenterLon) - unrotPanX / oldWorld
                        var ny = WebMercator.latToNormY(currentCenterLat) - unrotPanY / oldWorld

                        if (nextZoom != prevZoom) {
                            val newWorld = WebMercator.worldSize(nextZoom)
                            val cx = centroid.x - widthPx / 2f
                            val cy = centroid.y - heightPx / 2f
                            val uCx = cx * cosR - cy * sinR
                            val uCy = cx * sinR + cy * cosR
                            nx += uCx * (1.0 / oldWorld - 1.0 / newWorld)
                            ny += uCy * (1.0 / oldWorld - 1.0 / newWorld)
                        }

                        centerLon = WebMercator.normXToLon(nx.coerceIn(0.0, 1.0))
                        centerLat = WebMercator.normYToLat(ny.coerceIn(0.0001, 0.9999))
                        zoom = nextZoom
                    }
                }
                .pointerInput(Unit) {
                    detectTapGestures(
                        onDoubleTap = { tap ->
                            val prevZoom = currentZoom
                            val nextZoom = (prevZoom + 1.2).coerceIn(WebMercator.MIN_ZOOM, WebMercator.MAX_ZOOM)
                            val rotRad = Math.toRadians(-currentRotation.toDouble())
                            val cosR = cos(rotRad)
                            val sinR = sin(rotRad)
                            val dx = tap.x - widthPx / 2f
                            val dy = tap.y - heightPx / 2f
                            val uDx = dx * cosR - dy * sinR
                            val uDy = dx * sinR + dy * cosR
                            val oldWorld = WebMercator.worldSize(prevZoom)
                            val newWorld = WebMercator.worldSize(nextZoom)
                            val nx = WebMercator.lonToNormX(currentCenterLon) + uDx * (1.0 / oldWorld - 1.0 / newWorld)
                            val ny = WebMercator.latToNormY(currentCenterLat) + uDy * (1.0 / oldWorld - 1.0 / newWorld)
                            followMode = MapFollowMode.FREE
                            centerLon = WebMercator.normXToLon(nx.coerceIn(0.0, 1.0))
                            centerLat = WebMercator.normYToLat(ny.coerceIn(0.0001, 0.9999))
                            zoom = nextZoom
                        },
                        onTap = { tap ->
                            val cNx = WebMercator.lonToNormX(currentCenterLon)
                            val cNy = WebMercator.latToNormY(currentCenterLat)
                            val visible = queryVisibleMarkers(
                                index = currentMarkerIndex,
                                centerNx = cNx,
                                centerNy = cNy,
                                zoom = currentZoom,
                                widthPx = widthPx,
                                heightPx = heightPx,
                                rotated = currentRotation != 0f,
                            )
                            val plan = SpatialMarkerIndex.buildRenderItems(
                                visible = visible,
                                zoom = currentZoom,
                                selectedRowId = currentSelectedId,
                                clusteringEnabled = currentClustering,
                                clusterCellPx = clusterCellPx,
                            )
                            val (marker, cluster) = SpatialMarkerIndex.findNearestOnScreen(
                                tapX = tap.x,
                                tapY = tap.y,
                                plan = plan,
                                centerNormX = cNx,
                                centerNormY = cNy,
                                zoom = currentZoom,
                                viewWidthPx = widthPx,
                                viewHeightPx = heightPx,
                                rotationDeg = currentRotation,
                                hitRadiusPx = hitRadiusPx,
                            )
                            if (marker != null) {
                                viewModel.selectRow(marker.rowId)
                            } else if (cluster != null) {
                                followMode = MapFollowMode.FREE
                                centerLon = WebMercator.normXToLon(cluster.centerNormX)
                                centerLat = WebMercator.normYToLat(cluster.centerNormY)
                                zoom = (currentZoom + 2.0).coerceIn(WebMercator.MIN_ZOOM, 19.0)
                            }
                        },
                    )
                },
        ) {
            // Считываем счётчик ревизий для обновления слоя после подгрузки плиток
            @Suppress("UNUSED_VARIABLE")
            val revTick = tileRevision

            val cNx = WebMercator.lonToNormX(centerLon)
            val cNy = WebMercator.latToNormY(centerLat)
            val worldPx = WebMercator.worldSize(zoom)
            val hw = size.width / 2f
            val hh = size.height / 2f

            // 1. Отрисовка базовых плиток или координатной сетки
            val baseLayer = state.mapBaseLayer
            if (baseLayer == MapBaseLayer.NONE_GRID) {
                drawCoordinateGrid(
                    centerNx = cNx,
                    centerNy = cNy,
                    worldPx = worldPx,
                    halfW = hw,
                    halfH = hh,
                    rotationDeg = mapRotationDeg,
                    lineColor = gridLineColor,
                    isDark = isDarkMap,
                )
            } else {
                drawWebTileLayer(
                    layer = baseLayer,
                    centerNx = cNx,
                    centerNy = cNy,
                    zoom = zoom,
                    halfW = hw,
                    halfH = hh,
                    rotationDeg = mapRotationDeg,
                    alphaFloat = 1.0f,
                    tileDiskStore = viewModel.tileDiskStore,
                    mbtilesCache = null,
                    overlayFile = null,
                    pendingLoads = pendingLoads,
                    onTileLoaded = { tileRevision++ },
                )
            }

            // 2. Отрисовка подключённых локальных слоёв MBTiles и GeoTIFF
            for (overlay in state.localOverlays) {
                if (!overlay.enabled) continue
                when (overlay.kind) {
                    LocalOverlayKind.MBTILES -> {
                        drawWebTileLayer(
                            layer = MapBaseLayer.OSM,
                            centerNx = cNx,
                            centerNy = cNy,
                            zoom = zoom.coerceIn(overlay.minZoom.toDouble(), overlay.maxZoom.toDouble()),
                            halfW = hw,
                            halfH = hh,
                            rotationDeg = mapRotationDeg,
                            alphaFloat = overlay.opacity,
                            tileDiskStore = null,
                            mbtilesCache = viewModel.mbtilesTileCache,
                            overlayFile = overlay.file,
                            pendingLoads = pendingLoads,
                            onTileLoaded = { tileRevision++ },
                        )
                    }
                    LocalOverlayKind.GEOTIFF -> {
                        val bmp = viewModel.geoTiffOverlayProvider.getMemoryBitmap(overlay.file.absolutePath)
                        val b = overlay.bounds
                        if (bmp != null && b != null) {
                            drawGeoTiffOverlayBitmap(
                                bitmap = bmp,
                                bounds = b,
                                alphaFloat = overlay.opacity,
                                centerNx = cNx,
                                centerNy = cNy,
                                worldPx = worldPx,
                                halfW = hw,
                                halfH = hh,
                                rotationDeg = mapRotationDeg,
                            )
                        }
                    }
                }
            }

            // 3. Пунктирная линия направления от специалиста к выбранному объекту
            val loc = state.fieldLocation
            if (loc != null && selectedMarker != null) {
                val uNx = WebMercator.lonToNormX(loc.lon)
                val uNy = WebMercator.latToNormY(loc.lat)
                val (ux, uy) = SpatialMarkerIndex.normToScreen(uNx, uNy, cNx, cNy, worldPx, hw, hh, mapRotationDeg)
                val (tx, ty) = SpatialMarkerIndex.normToScreen(
                    selectedMarker.normX, selectedMarker.normY, cNx, cNy, worldPx, hw, hh, mapRotationDeg,
                )
                drawLine(
                    color = Color(0xFF0D47A1),
                    start = Offset(ux, uy),
                    end = Offset(tx, ty),
                    strokeWidth = if (metrics.gloveMode) 5f else 3.5f,
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(16f, 10f), 0f),
                )
            }

            // 4. Быстрая отрисовка точек участка (с поддержкой 5 000+ объектов)
            val visible = queryVisibleMarkers(
                index = markerIndex,
                centerNx = cNx,
                centerNy = cNy,
                zoom = zoom,
                widthPx = size.width,
                heightPx = size.height,
                rotated = mapRotationDeg != 0f,
            )
            val plan = SpatialMarkerIndex.buildRenderItems(
                visible = visible,
                zoom = zoom,
                selectedRowId = state.selectedRowId,
                clusteringEnabled = state.mapClusteringEnabled,
                clusterCellPx = clusterCellPx,
            )

            drawMarkersAndClusters(
                plan = plan,
                colorMode = state.markerColorMode,
                selectedRowId = state.selectedRowId,
                showLabels = state.mapLabelsEnabled && zoom >= 18.2,
                centerNx = cNx,
                centerNy = cNy,
                worldPx = worldPx,
                halfW = hw,
                halfH = hh,
                rotationDeg = mapRotationDeg,
                gloveMode = metrics.gloveMode,
                isDark = isDarkMap,
            )

            // 5. Точка специалиста (GPS/ГЛОНАСС), круг точности и луч компаса
            if (loc != null) {
                drawUserLocationAndCompassBeam(
                    loc = loc,
                    compassDeg = state.compassAzimuthDeg,
                    centerNx = cNx,
                    centerNy = cNy,
                    worldPx = worldPx,
                    zoom = zoom,
                    halfW = hw,
                    halfH = hh,
                    rotationDeg = mapRotationDeg,
                )
            }
        }

        // --- Верхняя панель телеметрии карты (компактная для 7") ---
        Column(
            modifier = Modifier
                .align(Alignment.TopStart)
                .padding(8.dp)
                .widthIn(max = (maxWidth - 68.dp).coerceAtLeast(160.dp)),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Surface(
                shape = RoundedCornerShape(10.dp),
                color = MaterialTheme.colorScheme.surface.copy(alpha = 0.92f),
                border = BorderStroke(1.dp, extra.cardBorder),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 5.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    val gpsText = when {
                        state.fieldLocation != null -> "±${state.fieldLocation.accuracyMeters.toInt()} м"
                        !state.hasLocationPermission -> "Нет GPS"
                        else -> "Поиск GPS…"
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.clickable {
                            if (!state.hasLocationPermission) onRequestLocationPermission()
                        },
                    ) {
                        Icon(
                            imageVector = Icons.Filled.GpsFixed,
                            contentDescription = null,
                            tint = if (state.fieldLocation != null) Color(0xFF1565C0)
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(Modifier.width(4.dp))
                        Text(
                            text = gpsText,
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }

                    Text(
                        text = "• ${markerIndex.allMarkers.size}/${tableData?.rows?.size ?: 0}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )

                    if (coordsResult?.needsManualCrsSelection == true) {
                        Text(
                            text = "Задать СК",
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.error,
                            modifier = Modifier.clickable { viewModel.openCrsPicker() },
                        )
                    }
                }
            }

            if (state.fieldLocation != null && selectedMarker != null) {
                val distM = WebMercator.distanceMeters(
                    state.fieldLocation.toWgs84(),
                    Wgs84Point(selectedMarker.lat, selectedMarker.lon),
                )
                val az = WebMercator.bearingDegrees(
                    state.fieldLocation.toWgs84(),
                    Wgs84Point(selectedMarker.lat, selectedMarker.lon),
                )
                val cardinal = WebMercator.azimuthToCardinalRu(az)
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.94f),
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary),
                ) {
                    Text(
                        text = "До ${selectedMarker.shortLabel}: ${WebMercator.formatDistanceRu(distM)} ($cardinal, ${az.toInt()}°)",
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                }
            }
        }

        // Индикатор поворота карты (возвращает север наверх при касании)
        if (abs(mapRotationDeg) > 2f) {
            Surface(
                shape = CircleShape,
                color = MaterialTheme.colorScheme.surface.copy(alpha = 0.92f),
                border = BorderStroke(1.dp, extra.cardBorder),
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = 8.dp, end = 60.dp)
                    .clickable { followMode = MapFollowMode.FOLLOW_GPS },
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Filled.Explore,
                        contentDescription = "Ориентировать на север",
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(16.dp),
                    )
                    Spacer(Modifier.width(3.dp))
                    Text("С", style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Bold)
                }
            }
        }

        // --- Правая вертикальная панель кнопок управления ---
        val fabSize = if (metrics.gloveMode) 46.dp else 38.dp
        Column(
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            horizontalAlignment = Alignment.End,
        ) {
            SmallFloatingActionButton(
                onClick = { showLayersDialog = true },
                containerColor = MaterialTheme.colorScheme.surface,
                contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(fabSize),
            ) {
                Icon(Icons.Filled.Layers, contentDescription = "Слои карты")
            }

            SmallFloatingActionButton(
                onClick = {
                    val b = coordsResult?.bounds
                    if (b != null) {
                        followMode = MapFollowMode.FREE
                        val (fc, fz) = WebMercator.computeFitCamera(b, widthPx, heightPx, paddingPx = 64f)
                        centerLat = fc.lat
                        centerLon = fc.lon
                        zoom = fz
                    }
                },
                containerColor = MaterialTheme.colorScheme.surface,
                contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(fabSize),
            ) {
                Icon(Icons.Filled.CenterFocusStrong, contentDescription = "Весь участок")
            }

            SmallFloatingActionButton(
                onClick = {
                    if (!state.hasLocationPermission) {
                        onRequestLocationPermission()
                        return@SmallFloatingActionButton
                    }
                    followMode = when (followMode) {
                        MapFollowMode.FREE -> MapFollowMode.FOLLOW_GPS
                        MapFollowMode.FOLLOW_GPS -> if (state.isCompassAvailable) MapFollowMode.FOLLOW_COMPASS else MapFollowMode.FREE
                        MapFollowMode.FOLLOW_COMPASS -> MapFollowMode.FREE
                    }
                    state.fieldLocation?.let { loc ->
                        centerLat = loc.lat
                        centerLon = loc.lon
                        if (zoom < 17.0) zoom = 18.0
                    }
                },
                containerColor = if (followMode != MapFollowMode.FREE) MaterialTheme.colorScheme.primary
                else MaterialTheme.colorScheme.surface,
                contentColor = if (followMode != MapFollowMode.FREE) MaterialTheme.colorScheme.onPrimary
                else MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(fabSize),
            ) {
                Icon(
                    imageVector = if (followMode == MapFollowMode.FOLLOW_COMPASS) Icons.Filled.Explore
                    else Icons.Filled.MyLocation,
                    contentDescription = "Моё местоположение и слежение",
                )
            }

            Box {
                SmallFloatingActionButton(
                    onClick = { showNearestMenu = true },
                    containerColor = MaterialTheme.colorScheme.surface,
                    contentColor = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(fabSize),
                ) {
                    Icon(Icons.Filled.NearMe, contentDescription = "Ближайший объект")
                }
                DropdownMenu(
                    expanded = showNearestMenu,
                    onDismissRequest = { showNearestMenu = false },
                ) {
                    DropdownMenuItem(
                        text = { Text("Ближайший объект") },
                        onClick = {
                            showNearestMenu = false
                            followMode = MapFollowMode.FREE
                            viewModel.findAndSelectNearestObject(onlyUnfilled = false)
                        },
                    )
                    DropdownMenuItem(
                        text = { Text("Ближайший незаполненный") },
                        onClick = {
                            showNearestMenu = false
                            followMode = MapFollowMode.FREE
                            viewModel.findAndSelectNearestObject(onlyUnfilled = true)
                        },
                    )
                }
            }

            SmallFloatingActionButton(
                onClick = { zoom = (zoom + 1.0).coerceIn(WebMercator.MIN_ZOOM, WebMercator.MAX_ZOOM) },
                containerColor = MaterialTheme.colorScheme.surface,
                contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(fabSize),
            ) {
                Icon(Icons.Filled.Add, contentDescription = "Приблизить")
            }

            SmallFloatingActionButton(
                onClick = { zoom = (zoom - 1.0).coerceIn(WebMercator.MIN_ZOOM, WebMercator.MAX_ZOOM) },
                containerColor = MaterialTheme.colorScheme.surface,
                contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(fabSize),
            ) {
                Icon(Icons.Filled.Remove, contentDescription = "Отдалить")
            }
        }

        // --- Нижняя левая область: масштабная линейка и компактная плашка выбранного объекта ---
        Column(
            modifier = Modifier
                .align(Alignment.BottomStart)
                .padding(8.dp)
                .widthIn(max = (maxWidth - 64.dp).coerceAtLeast(160.dp)),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            val maxBarPx = with(density) { 108.dp.toPx() }
            val scaleSpec = WebMercator.computeScaleBar(centerLat, zoom, maxBarPx)
            val barWidthDp = with(density) { scaleSpec.widthPx.toDp() }

            Surface(
                shape = RoundedCornerShape(6.dp),
                color = MaterialTheme.colorScheme.surface.copy(alpha = 0.88f),
            ) {
                Column(modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Text(
                            text = scaleSpec.labelRu,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(
                            text = state.mapBaseLayer.attributionRu,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                        )
                    }
                    Box(
                        modifier = Modifier
                            .padding(top = 2.dp)
                            .width(barWidthDp)
                            .height(4.dp)
                            .background(MaterialTheme.colorScheme.onSurface),
                    )
                }
            }

            if (selectedRow != null && !isImeVisible && paneHeightDp >= 250.dp) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.surface.copy(alpha = 0.95f),
                    border = BorderStroke(1.5.dp, MaterialTheme.colorScheme.primary),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Column(modifier = Modifier.weight(1f, fill = false)) {
                            val titleParts = buildList {
                                add(selectedRow.fileName.substringBeforeLast('.').ifBlank { "#${selectedRow.rowId}" })
                                if (selectedRow.species.isNotBlank()) add(selectedRow.species)
                                if (selectedRow.diamCm > 0.0) add("${selectedRow.diamCm.toInt()} см")
                            }
                            Text(
                                text = titleParts.joinToString(" • "),
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "${selectedRow.objectClass.displayNameRu} • ${selectedRow.status}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        TextButton(
                            onClick = { viewModel.openPhotosForRow(selectedRow.rowId) },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Icon(Icons.Filled.PhotoLibrary, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Фото")
                        }
                        TextButton(
                            onClick = { viewModel.openCardForRow(selectedRow.rowId) },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Icon(Icons.Filled.Badge, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Карточка")
                        }
                    }
                }
            }
        }
    }

    if (showLayersDialog) {
        LaunchedEffect(Unit) {
            viewModel.refreshTileCacheSize()
        }
        MapLayersDialog(
            selectedBaseLayer = state.mapBaseLayer,
            markerColorMode = state.markerColorMode,
            clusteringEnabled = state.mapClusteringEnabled,
            labelsEnabled = state.mapLabelsEnabled,
            localOverlays = state.localOverlays,
            cacheSizeBytes = state.tileCacheSizeBytes,
            onSelectBaseLayer = viewModel::setMapBaseLayer,
            onSelectColorMode = viewModel::setMarkerColorMode,
            onToggleClustering = viewModel::setMapClusteringEnabled,
            onToggleLabels = viewModel::setMapLabelsEnabled,
            onToggleOverlay = viewModel::toggleLocalOverlay,
            onChangeOverlayOpacity = viewModel::setLocalOverlayOpacity,
            onCenterOnOverlay = viewModel::focusOverlayBounds,
            onPickOverlayFile = onPickOverlayFile,
            onOpenOfflineDownload = { showOfflineDialog = true },
            onClearTileStorage = viewModel::clearTileCache,
            onDismiss = { showLayersDialog = false },
        )
    }

    if (showOfflineDialog) {
        val cNx = WebMercator.lonToNormX(centerLon)
        val cNy = WebMercator.latToNormY(centerLat)
        val worldPx = WebMercator.worldSize(zoom)
        val halfNormW = (lastViewportWidthPx / 2.0) / worldPx
        val halfNormH = (lastViewportHeightPx / 2.0) / worldPx
        val viewportBounds = GeoBounds(
            minLat = WebMercator.normYToLat(cNy + halfNormH),
            maxLat = WebMercator.normYToLat(cNy - halfNormH),
            minLon = WebMercator.normXToLon(cNx - halfNormW),
            maxLon = WebMercator.normXToLon(cNx + halfNormW),
        )
        OfflineDownloadDialog(
            projectBounds = coordsResult?.bounds,
            viewportBounds = viewportBounds,
            initialLayer = state.mapBaseLayer,
            progress = state.offlineDownload,
            onStartDownload = viewModel::startOfflineDownload,
            onTogglePause = viewModel::togglePauseOfflineDownload,
            onCancelDownload = viewModel::cancelOfflineDownload,
            onDismiss = { showOfflineDialog = false },
        )
    }
}

private fun queryVisibleMarkers(
    index: SpatialMarkerIndex,
    centerNx: Double,
    centerNy: Double,
    zoom: Double,
    widthPx: Float,
    heightPx: Float,
    rotated: Boolean,
): List<com.vision.field.data.map.IndexedMarker> {
    val worldPx = WebMercator.worldSize(zoom)
    val padFactor = if (rotated) 0.78 else 0.56
    val spanX = (max(widthPx, if (rotated) heightPx else widthPx) * padFactor) / worldPx
    val spanY = (max(heightPx, if (rotated) widthPx else heightPx) * padFactor) / worldPx
    return index.queryViewport(
        viewMinNormX = (centerNx - spanX).coerceIn(0.0, 1.0),
        viewMaxNormX = (centerNx + spanX).coerceIn(0.0, 1.0),
        viewMinNormY = (centerNy - spanY).coerceIn(0.0, 1.0),
        viewMaxNormY = (centerNy + spanY).coerceIn(0.0, 1.0),
    )
}

private fun DrawScope.drawCoordinateGrid(
    centerNx: Double,
    centerNy: Double,
    worldPx: Double,
    halfW: Float,
    halfH: Float,
    rotationDeg: Float,
    lineColor: Color,
    isDark: Boolean,
) {
    val diag = kotlin.math.hypot(size.width.toDouble(), size.height.toDouble())
    val minLon = WebMercator.normXToLon((centerNx - diag / worldPx).coerceIn(0.0, 1.0))
    val maxLon = WebMercator.normXToLon((centerNx + diag / worldPx).coerceIn(0.0, 1.0))
    val maxLat = WebMercator.normYToLat((centerNy - diag / worldPx).coerceIn(0.0, 1.0))
    val minLat = WebMercator.normYToLat((centerNy + diag / worldPx).coerceIn(0.0, 1.0))

    val latSpan = (maxLat - minLat).coerceAtLeast(1e-5)
    val stepDeg = when {
        latSpan > 20.0 -> 5.0
        latSpan > 5.0 -> 1.0
        latSpan > 1.0 -> 0.25
        latSpan > 0.2 -> 0.05
        latSpan > 0.04 -> 0.01
        latSpan > 0.008 -> 0.002
        else -> 0.0005
    }

    val labelPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = if (isDark) android.graphics.Color.LTGRAY else android.graphics.Color.DKGRAY
        textSize = 24f
    }

    var lon = floor(minLon / stepDeg) * stepDeg
    var guard = 0
    while (lon <= maxLon && guard++ < 40) {
        val nx = WebMercator.lonToNormX(lon)
        val (x1, y1) = SpatialMarkerIndex.normToScreen(nx, WebMercator.latToNormY(maxLat), centerNx, centerNy, worldPx, halfW, halfH, rotationDeg)
        val (x2, y2) = SpatialMarkerIndex.normToScreen(nx, WebMercator.latToNormY(minLat), centerNx, centerNy, worldPx, halfW, halfH, rotationDeg)
        drawLine(lineColor, Offset(x1, y1), Offset(x2, y2), strokeWidth = 1.2f)
        drawIntoCanvas { canvas ->
            canvas.nativeCanvas.drawText(String.format("%.4f°", lon), x1 + 6f, 28f, labelPaint)
        }
        lon += stepDeg
    }

    var lat = floor(minLat / stepDeg) * stepDeg
    guard = 0
    while (lat <= maxLat && guard++ < 40) {
        val ny = WebMercator.latToNormY(lat)
        val (x1, y1) = SpatialMarkerIndex.normToScreen(WebMercator.lonToNormX(minLon), ny, centerNx, centerNy, worldPx, halfW, halfH, rotationDeg)
        val (x2, y2) = SpatialMarkerIndex.normToScreen(WebMercator.lonToNormX(maxLon), ny, centerNx, centerNy, worldPx, halfW, halfH, rotationDeg)
        drawLine(lineColor, Offset(x1, y1), Offset(x2, y2), strokeWidth = 1.2f)
        drawIntoCanvas { canvas ->
            canvas.nativeCanvas.drawText(String.format("%.4f°", lat), 10f, y1 - 6f, labelPaint)
        }
        lat += stepDeg
    }
}

private fun DrawScope.drawWebTileLayer(
    layer: MapBaseLayer,
    centerNx: Double,
    centerNy: Double,
    zoom: Double,
    halfW: Float,
    halfH: Float,
    rotationDeg: Float,
    alphaFloat: Float,
    tileDiskStore: TileDiskStore?,
    mbtilesCache: MbtilesTileCache?,
    overlayFile: java.io.File?,
    pendingLoads: HashSet<String>,
    onTileLoaded: () -> Unit,
) {
    val intZoom = floor(zoom).toInt().coerceIn(2, layer.maxNativeZoom)
    val n = 1 shl intZoom
    val tileScale = 2.0.pow(zoom - intZoom).toFloat()
    val tileDrawPx = (WebMercator.TILE_SIZE * tileScale).toFloat()

    val radiusPx = if (rotationDeg == 0f) halfW to halfH else {
        val d = kotlin.math.hypot(halfW.toDouble(), halfH.toDouble()).toFloat()
        d to d
    }

    val centerTileX = centerNx * n
    val centerTileY = centerNy * n
    val tilesLeft = floor(centerTileX - radiusPx.first / tileDrawPx).toInt().coerceIn(0, n - 1)
    val tilesRight = ceil(centerTileX + radiusPx.first / tileDrawPx).toInt().coerceIn(0, n - 1)
    val tilesTop = floor(centerTileY - radiusPx.second / tileDrawPx).toInt().coerceIn(0, n - 1)
    val tilesBottom = ceil(centerTileY + radiusPx.second / tileDrawPx).toInt().coerceIn(0, n - 1)

    val bitmapPaint = Paint(Paint.FILTER_BITMAP_FLAG).apply {
        alpha = (alphaFloat.coerceIn(0f, 1f) * 255f).toInt()
    }
    val destRect = RectF()
    val srcRect = Rect()

    drawIntoCanvas { canvas ->
        val nc = canvas.nativeCanvas
        nc.save()
        if (rotationDeg != 0f) {
            nc.rotate(rotationDeg, halfW, halfH)
        }

        for (ty in tilesTop..tilesBottom) {
            val drawTop = halfH + ((ty - centerTileY) * tileDrawPx).toFloat()
            for (tx in tilesLeft..tilesRight) {
                val drawLeft = halfW + ((tx - centerTileX) * tileDrawPx).toFloat()
                destRect.set(drawLeft, drawTop, drawLeft + tileDrawPx + 0.8f, drawTop + tileDrawPx + 0.8f)

                var bmp: Bitmap? = null
                if (tileDiskStore != null) {
                    bmp = tileDiskStore.getFromMemory(layer, intZoom, tx, ty)
                    if (bmp == null) {
                        val key = "${layer.id}:$intZoom:$tx:$ty"
                        if (pendingLoads.add(key)) {
                            kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Main).launch {
                                try {
                                    val loaded = tileDiskStore.loadOrFetchTile(layer, intZoom, tx, ty, allowNetwork = true)
                                    if (loaded != null) onTileLoaded()
                                } finally {
                                    pendingLoads.remove(key)
                                }
                            }
                        }
                        // Резервная отрисовка фрагмента родительской плитки (z-1) без белого мерцания
                        if (intZoom > 2) {
                            val pz = intZoom - 1
                            val ptx = tx shr 1
                            val pty = ty shr 1
                            val parentBmp = tileDiskStore.getFromMemory(layer, pz, ptx, pty)
                            if (parentBmp != null) {
                                val pw = parentBmp.width / 2
                                val ph = parentBmp.height / 2
                                val sx = (tx and 1) * pw
                                val sy = (ty and 1) * ph
                                srcRect.set(sx, sy, sx + pw, sy + ph)
                                nc.drawBitmap(parentBmp, srcRect, destRect, bitmapPaint)
                            }
                        }
                    }
                } else if (mbtilesCache != null && overlayFile != null) {
                    bmp = mbtilesCache.getMemoryTile(overlayFile.absolutePath, intZoom, tx, ty)
                    if (bmp == null) {
                        val key = "mb:${overlayFile.absolutePath}:$intZoom:$tx:$ty"
                        if (pendingLoads.add(key)) {
                            kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Main).launch {
                                try {
                                    val loaded = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                                        mbtilesCache.loadTile(overlayFile, intZoom, tx, ty)
                                    }
                                    if (loaded != null) onTileLoaded()
                                } finally {
                                    pendingLoads.remove(key)
                                }
                            }
                        }
                    }
                }

                if (bmp != null) {
                    nc.drawBitmap(bmp, null, destRect, bitmapPaint)
                }
            }
        }
        nc.restore()
    }
}

private fun DrawScope.drawGeoTiffOverlayBitmap(
    bitmap: Bitmap,
    bounds: GeoBounds,
    alphaFloat: Float,
    centerNx: Double,
    centerNy: Double,
    worldPx: Double,
    halfW: Float,
    halfH: Float,
    rotationDeg: Float,
) {
    val minNx = WebMercator.lonToNormX(bounds.minLon)
    val maxNx = WebMercator.lonToNormX(bounds.maxLon)
    val minNy = WebMercator.latToNormY(bounds.maxLat) // северный край (меньший Y)
    val maxNy = WebMercator.latToNormY(bounds.minLat) // южный край (больший Y)

    val left = halfW + ((minNx - centerNx) * worldPx).toFloat()
    val right = halfW + ((maxNx - centerNx) * worldPx).toFloat()
    val top = halfH + ((minNy - centerNy) * worldPx).toFloat()
    val bottom = halfH + ((maxNy - centerNy) * worldPx).toFloat()

    val paint = Paint(Paint.FILTER_BITMAP_FLAG).apply {
        alpha = (alphaFloat.coerceIn(0f, 1f) * 255f).toInt()
    }
    val dst = RectF(left, top, right, bottom)
    drawIntoCanvas { canvas ->
        val nc = canvas.nativeCanvas
        nc.save()
        if (rotationDeg != 0f) {
            nc.rotate(rotationDeg, halfW, halfH)
        }
        nc.drawBitmap(bitmap, null, dst, paint)
        nc.restore()
    }
}

private fun DrawScope.drawMarkersAndClusters(
    plan: com.vision.field.data.map.MarkerRenderPlan,
    colorMode: com.vision.field.data.map.MarkerColorMode,
    selectedRowId: Long?,
    showLabels: Boolean,
    centerNx: Double,
    centerNy: Double,
    worldPx: Double,
    halfW: Float,
    halfH: Float,
    rotationDeg: Float,
    gloveMode: Boolean,
    isDark: Boolean,
) {
    val clusterTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = android.graphics.Color.WHITE
        textSize = if (gloveMode) 30f else 26f
        typeface = Typeface.DEFAULT_BOLD
        textAlign = Paint.Align.CENTER
    }
    val labelTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = if (isDark) android.graphics.Color.WHITE else android.graphics.Color.BLACK
        textSize = if (gloveMode) 26f else 22f
        typeface = Typeface.DEFAULT_BOLD
    }
    val labelBgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = if (isDark) android.graphics.Color.argb(190, 20, 24, 30) else android.graphics.Color.argb(215, 255, 255, 255)
        style = Paint.Style.FILL
    }

    // 1. Группы близких точек
    val clusterRadius = if (gloveMode) 22f else 18f
    for (cluster in plan.clusters) {
        val (sx, sy) = SpatialMarkerIndex.normToScreen(
            cluster.centerNormX, cluster.centerNormY, centerNx, centerNy, worldPx, halfW, halfH, rotationDeg,
        )
        drawCircle(
            color = if (cluster.unfilledCount > 0) Color(0xFFEF6C00) else Color(0xFF1B5E20),
            radius = clusterRadius,
            center = Offset(sx, sy),
        )
        drawCircle(
            color = Color.White,
            radius = clusterRadius,
            center = Offset(sx, sy),
            style = Stroke(width = 3f),
        )
        drawIntoCanvas { canvas ->
            val nc = canvas.nativeCanvas
            nc.drawText(
                cluster.count.toString(),
                sx,
                sy - (clusterTextPaint.descent() + clusterTextPaint.ascent()) / 2f,
                clusterTextPaint,
            )
        }
    }

    // 2. Одиночные точки участка (выбранную точку и подписи без наложения рисуем аккуратно)
    val baseRadius = if (gloveMode) 11f else 8.5f
    var selectedToDraw: Triple<com.vision.field.data.map.IndexedMarker, Float, Float>? = null
    val pendingLabels = ArrayList<Triple<String, Float, Float>>()

    for (m in plan.singles) {
        val (sx, sy) = SpatialMarkerIndex.normToScreen(
            m.normX, m.normY, centerNx, centerNy, worldPx, halfW, halfH, rotationDeg,
        )
        if (m.rowId == selectedRowId) {
            selectedToDraw = Triple(m, sx, sy)
            continue
        }
        val fill = Color(m.colorFor(colorMode).toInt())
        if (m.isUnfilled) {
            drawCircle(
                color = Color(0xFFFFB300),
                radius = baseRadius + 4.5f,
                center = Offset(sx, sy),
                style = Stroke(width = 2.6f),
            )
        }
        drawCircle(color = fill, radius = baseRadius, center = Offset(sx, sy))
        drawCircle(
            color = if (isDark) Color.White else Color.Black,
            radius = baseRadius,
            center = Offset(sx, sy),
            style = Stroke(width = 1.8f),
        )
        if (showLabels) {
            pendingLabels.add(Triple(m.shortLabel, sx + baseRadius + 5f, sy + 5f))
        }
    }

    val occupiedRects = ArrayList<RectF>(32)

    if (selectedToDraw != null) {
        val (m, sx, sy) = selectedToDraw
        val selRadius = baseRadius + 4.5f
        drawCircle(
            color = Color(0xFF00B0FF).copy(alpha = 0.35f),
            radius = selRadius + 9f,
            center = Offset(sx, sy),
        )
        drawCircle(
            color = Color(m.colorFor(colorMode).toInt()),
            radius = selRadius,
            center = Offset(sx, sy),
        )
        drawCircle(
            color = Color(0xFF0091EA),
            radius = selRadius + 2f,
            center = Offset(sx, sy),
            style = Stroke(width = 4f),
        )
        drawPointLabelIfFree(
            text = m.shortLabel,
            x = sx + selRadius + 6f,
            y = sy + 6f,
            textPaint = labelTextPaint,
            bgPaint = labelBgPaint,
            occupiedRects = occupiedRects,
            forceDraw = true,
        )
    }

    if (showLabels) {
        for ((text, lx, ly) in pendingLabels) {
            if (occupiedRects.size >= 40) break
            drawPointLabelIfFree(
                text = text,
                x = lx,
                y = ly,
                textPaint = labelTextPaint,
                bgPaint = labelBgPaint,
                occupiedRects = occupiedRects,
                forceDraw = false,
            )
        }
    }
}

private fun DrawScope.drawPointLabelIfFree(
    text: String,
    x: Float,
    y: Float,
    textPaint: Paint,
    bgPaint: Paint,
    occupiedRects: MutableList<RectF>,
    forceDraw: Boolean,
) {
    val w = textPaint.measureText(text)
    val pad = 6f
    val rect = RectF(x - pad, y - textPaint.textSize, x + w + pad, y + 6f)
    if (!forceDraw) {
        for (i in occupiedRects.indices) {
            if (RectF.intersects(occupiedRects[i], rect)) {
                return
            }
        }
    }
    occupiedRects.add(rect)
    drawIntoCanvas { canvas ->
        canvas.nativeCanvas.drawRoundRect(rect, 6f, 6f, bgPaint)
        canvas.nativeCanvas.drawText(text, x, y, textPaint)
    }
}

private fun DrawScope.drawUserLocationAndCompassBeam(
    loc: FieldLocation,
    compassDeg: Float?,
    centerNx: Double,
    centerNy: Double,
    worldPx: Double,
    zoom: Double,
    halfW: Float,
    halfH: Float,
    rotationDeg: Float,
) {
    val uNx = WebMercator.lonToNormX(loc.lon)
    val uNy = WebMercator.latToNormY(loc.lat)
    val (ux, uy) = SpatialMarkerIndex.normToScreen(uNx, uNy, centerNx, centerNy, worldPx, halfW, halfH, rotationDeg)

    // 1. Полупрозрачный круг точности GPS/ГЛОНАСС
    val mpp = WebMercator.metersPerPixel(loc.lat, zoom).toFloat().coerceAtLeast(0.01f)
    val accRadiusPx = (loc.accuracyMeters / mpp).coerceIn(14f, max(size.width, size.height) * 0.45f)
    drawCircle(
        color = Color(0xFF1E88E5).copy(alpha = 0.16f),
        radius = accRadiusPx,
        center = Offset(ux, uy),
    )
    drawCircle(
        color = Color(0xFF1E88E5).copy(alpha = 0.55f),
        radius = accRadiusPx,
        center = Offset(ux, uy),
        style = Stroke(width = 2f),
    )

    // 2. Сектор направления взгляда (луч компаса, 60 градусов)
    val azDeg = compassDeg ?: loc.bearingDegrees
    if (azDeg != null && azDeg.isFinite()) {
        val screenAzimuthDeg = azDeg + rotationDeg - 90f // 0° экрана = вправо (3 часа), север = -90°
        val beamRadius = 110f
        val conePath = Path().apply {
            moveTo(ux, uy)
            arcTo(
                rect = androidx.compose.ui.geometry.Rect(
                    left = ux - beamRadius,
                    top = uy - beamRadius,
                    right = ux + beamRadius,
                    bottom = uy + beamRadius,
                ),
                startAngleDegrees = screenAzimuthDeg - 30f,
                sweepAngleDegrees = 60f,
                forceMoveTo = false,
            )
            close()
        }
        drawPath(
            path = conePath,
            color = Color(0xFF00ACC1).copy(alpha = 0.28f),
        )
        val centerRad = Math.toRadians(screenAzimuthDeg.toDouble())
        drawLine(
            color = Color(0xFF00838F),
            start = Offset(ux, uy),
            end = Offset(
                ux + (cos(centerRad) * beamRadius).toFloat(),
                uy + (sin(centerRad) * beamRadius).toFloat(),
            ),
            strokeWidth = 3f,
        )
    }

    // 3. Точка специалиста
    drawCircle(
        color = Color.White,
        radius = 12f,
        center = Offset(ux, uy),
    )
    drawCircle(
        color = Color(0xFF1565C0),
        radius = 8.5f,
        center = Offset(ux, uy),
    )
}
