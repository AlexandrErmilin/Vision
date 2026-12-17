package com.vision.field.ui.photo

import android.graphics.Bitmap
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.FullscreenExit
import androidx.compose.material.icons.filled.Layers
import androidx.compose.material.icons.filled.Opacity
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.ZoomOutMap
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.data.photo.ImageMeta
import com.vision.field.data.photo.NormalizedRect
import com.vision.field.data.photo.PhotoTileLoader
import com.vision.field.data.photo.TileCropResult
import com.vision.field.data.project.ProjectPhotoIndex
import com.vision.field.ui.theme.LocalVisionTouchMetrics
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Экран просмотра фотографий на всё окно с адаптивными наложенными панелями:
 * - панели скрываются по одиночному касанию фото и автоматически при открытии клавиатуры в соседнем окне;
 * - на узких окнах (< 460 dp, 7" планшет в два окна) нижняя панель компактна и умещается без обрезания;
 * - щипок увеличивает до 10×, двойное касание 1×↔2.5×, перелистывание при масштабе 1×.
 */
@Composable
fun PhotoPane(
    tableData: ProjectTableData?,
    selectedRowId: Long?,
    maskEnabled: Boolean,
    maskOpacity: Float,
    photoRevision: Int,
    isFullscreen: Boolean,
    isImeVisible: Boolean = false,
    onSelectRow: (Long) -> Unit,
    onToggleMask: (Boolean) -> Unit,
    onChangeMaskOpacity: (Float) -> Unit,
    onCapturePhoto: (Long) -> Unit,
    onDeletePhoto: (Long, File) -> Unit,
    onToggleFullscreen: () -> Unit,
) {
    val metrics = LocalVisionTouchMetrics.current

    if (tableData == null || tableData.rows.isEmpty()) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(Color(0xFF101214))
                .padding(metrics.cardPadding),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Icon(
                imageVector = Icons.Filled.PhotoLibrary,
                contentDescription = null,
                tint = Color.LightGray,
                modifier = Modifier.size(48.dp),
            )
            Spacer(Modifier.size(12.dp))
            Text(
                text = "В проекте пока нет объектов для просмотра фотографий.",
                style = MaterialTheme.typography.bodyLarge,
                color = Color.White,
            )
        }
        return
    }

    val rows = tableData.rows
    val currentIndex = remember(rows, selectedRowId) {
        val idx = rows.indexOfFirst { it.rowId == selectedRowId }
        if (idx >= 0) idx else 0
    }
    val currentRow: ProjectObjectRow = rows[currentIndex]

    val photoIndex = remember(tableData.projectDir, photoRevision, rows.size) {
        ProjectPhotoIndex(tableData.projectDir)
    }
    val objectPhotos = remember(photoIndex, currentRow, photoRevision) {
        photoIndex.getPhotosForRow(currentRow)
    }

    var selectedPhotoIdx by remember(currentRow.rowId, photoRevision) { mutableIntStateOf(0) }
    val safePhotoIdx = if (objectPhotos.isEmpty()) 0 else selectedPhotoIdx.coerceIn(0, objectPhotos.lastIndex)
    val currentPhoto = objectPhotos.getOrNull(safePhotoIdx)
    val currentMaskFile = remember(currentPhoto, photoIndex, photoRevision) {
        currentPhoto?.let { photoIndex.findMaskForPhoto(it) }
    }

    var photoMeta by remember(currentPhoto?.absolutePath, photoRevision) { mutableStateOf<ImageMeta?>(null) }
    var previewBitmap by remember(currentPhoto?.absolutePath, photoRevision) { mutableStateOf<Bitmap?>(null) }
    var maskBitmap by remember(currentMaskFile?.absolutePath, maskEnabled, photoRevision) { mutableStateOf<Bitmap?>(null) }
    var tileCrop by remember(currentPhoto?.absolutePath, photoRevision) { mutableStateOf<TileCropResult?>(null) }
    var thumbsByPath by remember(objectPhotos, photoRevision) { mutableStateOf<Map<String, Bitmap>>(emptyMap()) }

    var controlsVisible by remember { mutableStateOf(true) }
    var opacityMenuOpen by remember { mutableStateOf(false) }
    var pendingDeletePhoto by remember { mutableStateOf<File?>(null) }

    LaunchedEffect(currentPhoto?.absolutePath, photoRevision) {
        previewBitmap = null
        photoMeta = null
        tileCrop = null
        if (currentPhoto != null) {
            val (meta, bmp) = withContext(Dispatchers.IO) {
                PhotoTileLoader.readImageMeta(currentPhoto) to
                    PhotoTileLoader.loadPreviewBitmap(currentPhoto, maxSidePx = 1920, isMask = false)
            }
            photoMeta = meta
            previewBitmap = bmp
        }
    }

    LaunchedEffect(currentMaskFile?.absolutePath, maskEnabled, photoRevision) {
        if (!maskEnabled || currentMaskFile == null) {
            maskBitmap = null
        } else {
            maskBitmap = withContext(Dispatchers.IO) {
                PhotoTileLoader.loadPreviewBitmap(currentMaskFile, maxSidePx = 1920, isMask = true)
            }
        }
    }

    LaunchedEffect(objectPhotos, photoRevision) {
        if (objectPhotos.size <= 1) {
            thumbsByPath = emptyMap()
        } else {
            thumbsByPath = withContext(Dispatchers.IO) {
                val map = LinkedHashMap<String, Bitmap>(objectPhotos.size)
                for (p in objectPhotos) {
                    PhotoTileLoader.loadThumbnail(p, maxSidePx = 144)?.let { bmp ->
                        map[p.absolutePath] = bmp
                    }
                }
                map
            }
        }
    }

    val photoKey = currentPhoto?.absolutePath ?: "empty_${currentRow.rowId}"
    var scale by remember(photoKey, photoRevision) { mutableFloatStateOf(1f) }
    var offsetX by remember(photoKey, photoRevision) { mutableFloatStateOf(0f) }
    var offsetY by remember(photoKey, photoRevision) { mutableFloatStateOf(0f) }

    val goNextPhotoOrObject: () -> Unit = {
        if (safePhotoIdx < objectPhotos.lastIndex) {
            selectedPhotoIdx = safePhotoIdx + 1
        } else if (currentIndex < rows.lastIndex) {
            onSelectRow(rows[currentIndex + 1].rowId)
        }
    }
    val goPrevPhotoOrObject: () -> Unit = {
        if (safePhotoIdx > 0) {
            selectedPhotoIdx = safePhotoIdx - 1
        } else if (currentIndex > 0) {
            onSelectRow(rows[currentIndex - 1].rowId)
        }
    }
    val latestNext by rememberUpdatedState(goNextPhotoOrObject)
    val latestPrev by rememberUpdatedState(goPrevPhotoOrObject)

    val overlayBg = Color.Black.copy(alpha = 0.55f)
    val showOverlays = controlsVisible && !isImeVisible

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0E1012))
            .clipToBounds(),
    ) {
        val density = LocalDensity.current
        val isWidePane = maxWidth >= 460.dp
        val vw = with(density) { maxWidth.toPx() }.coerceAtLeast(1f)
        val vh = with(density) { maxHeight.toPx() }.coerceAtLeast(1f)
        val swipeThresholdPx = with(density) { 96.dp.toPx() }

        val dispW = (photoMeta?.displayWidth ?: previewBitmap?.width ?: 1).toFloat().coerceAtLeast(1f)
        val dispH = (photoMeta?.displayHeight ?: previewBitmap?.height ?: 1).toFloat().coerceAtLeast(1f)
        val fitScale = min(vw / dispW, vh / dispH)
        val fittedW = dispW * fitScale
        val fittedH = dispH * fitScale
        val baseLeft = (vw - fittedW) / 2f
        val baseTop = (vh - fittedH) / 2f

        fun clampOffsets(rawX: Float, rawY: Float, s: Float): Pair<Float, Float> {
            val maxX = max(0f, (fittedW * s - vw) / 2f)
            val maxY = max(0f, (fittedH * s - vh) / 2f)
            return rawX.coerceIn(-maxX, maxX) to rawY.coerceIn(-maxY, maxY)
        }

        // Догрузка фрагмента высокого разрешения при сильном приближении
        LaunchedEffect(photoKey, photoMeta, scale, offsetX, offsetY, vw, vh) {
            val meta = photoMeta
            if (currentPhoto == null || meta == null || scale < 1.85f || max(meta.displayWidth, meta.displayHeight) <= 1920) {
                tileCrop = null
                return@LaunchedEffect
            }
            delay(180)
            val imgLeftScreen = vw / 2f + offsetX - (fittedW * scale) / 2f
            val imgTopScreen = vh / 2f + offsetY - (fittedH * scale) / 2f
            val visLeft = ((0f - imgLeftScreen) / (fittedW * scale)).coerceIn(0f, 1f)
            val visTop = ((0f - imgTopScreen) / (fittedH * scale)).coerceIn(0f, 1f)
            val visRight = ((vw - imgLeftScreen) / (fittedW * scale)).coerceIn(0f, 1f)
            val visBottom = ((vh - imgTopScreen) / (fittedH * scale)).coerceIn(0f, 1f)
            if (visRight > visLeft + 0.02f && visBottom > visTop + 0.02f) {
                tileCrop = withContext(Dispatchers.IO) {
                    PhotoTileLoader.loadHighResTile(
                        file = currentPhoto,
                        displayNormRect = NormalizedRect(visLeft, visTop, visRight, visBottom),
                        meta = meta,
                        targetViewportPx = max(vw, vh).roundToInt().coerceIn(720, 1800),
                    )
                }
            }
        }

        // 1. Основная область фото + синхронная маска
        if (currentPhoto == null) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(Unit) {
                        detectTapGestures(onTap = { controlsVisible = !controlsVisible })
                    },
                contentAlignment = Alignment.Center,
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Icon(
                        imageVector = Icons.Filled.PhotoLibrary,
                        contentDescription = null,
                        tint = Color.LightGray,
                        modifier = Modifier.size(44.dp),
                    )
                    Text(
                        text = "У объекта ${currentRow.fileName} нет снимков",
                        style = MaterialTheme.typography.titleMedium,
                        color = Color.White,
                    )
                    Button(
                        onClick = { onCapturePhoto(currentRow.rowId) },
                        modifier = Modifier.heightIn(min = metrics.minButtonHeight),
                    ) {
                        Icon(Icons.Filled.CameraAlt, contentDescription = null)
                        Spacer(Modifier.width(8.dp))
                        Text("Сделать фото")
                    }
                }
            }
        } else {
            val center = Offset(vw / 2f, vh / 2f)
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(photoKey, vw, vh) {
                        detectTapGestures(
                            onTap = { controlsVisible = !controlsVisible },
                            onDoubleTap = { tapPos ->
                                if (scale > 1.25f) {
                                    scale = 1f
                                    offsetX = 0f
                                    offsetY = 0f
                                } else {
                                    val targetScale = 2.5f
                                    val raw = (tapPos - center) * (1f - targetScale)
                                    val (cx, cy) = clampOffsets(raw.x, raw.y, targetScale)
                                    scale = targetScale
                                    offsetX = cx
                                    offsetY = cy
                                }
                            },
                        )
                    }
                    .pointerInput(photoKey, fittedW, fittedH, vw, vh) {
                        val touchSlop = viewConfiguration.touchSlop
                        awaitEachGesture {
                            awaitFirstDown(requireUnconsumed = false)
                            var accumSwipeX = 0f
                            var totalMove = 0f
                            var wasMultiTouch = false
                            do {
                                val event = awaitPointerEvent()
                                val zoom = event.calculateZoom()
                                val pan = event.calculatePan()
                                val centroid = event.calculateCentroid(useCurrent = false)
                                val pointerCount = event.changes.count { it.pressed }
                                if (pointerCount > 1) wasMultiTouch = true

                                totalMove += abs(pan.x) + abs(pan.y)

                                if (scale > 1.01f || pointerCount > 1 || zoom != 1f) {
                                    val oldScale = scale
                                    val nextScale = (oldScale * zoom).coerceIn(1f, 10f)
                                    val zFactor = nextScale / oldScale
                                    val currentOffset = Offset(offsetX, offsetY)
                                    val rawNext = if (centroid != Offset.Unspecified) {
                                        (centroid - center) - ((centroid - center) - currentOffset) * zFactor + pan
                                    } else {
                                        currentOffset * zFactor + pan
                                    }
                                    val (cx, cy) = clampOffsets(rawNext.x, rawNext.y, nextScale)
                                    scale = nextScale
                                    offsetX = cx
                                    offsetY = cy
                                    if (pointerCount > 1 || totalMove > touchSlop) {
                                        event.changes.forEach { if (it.positionChanged()) it.consume() }
                                    }
                                } else if (pan.x != 0f) {
                                    accumSwipeX += pan.x
                                    if (totalMove > touchSlop) {
                                        event.changes.forEach { if (it.positionChanged()) it.consume() }
                                    }
                                }
                            } while (event.changes.any { it.pressed })

                            if (!wasMultiTouch && scale <= 1.01f && abs(accumSwipeX) > swipeThresholdPx) {
                                if (accumSwipeX < 0f) {
                                    latestNext()
                                } else {
                                    latestPrev()
                                }
                            }
                        }
                    },
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .graphicsLayer {
                            scaleX = scale
                            scaleY = scale
                            translationX = offsetX
                            translationY = offsetY
                        },
                ) {
                    previewBitmap?.let { bmp ->
                        Image(
                            bitmap = bmp.asImageBitmap(),
                            contentDescription = "Фотография ${currentPhoto.name}",
                            contentScale = ContentScale.Fit,
                            modifier = Modifier.fillMaxSize(),
                        )
                    }

                    tileCrop?.let { tile ->
                        val tileLeft = baseLeft + tile.normalizedRect.left * fittedW
                        val tileTop = baseTop + tile.normalizedRect.top * fittedH
                        val tileW = (tile.normalizedRect.right - tile.normalizedRect.left) * fittedW
                        val tileH = (tile.normalizedRect.bottom - tile.normalizedRect.top) * fittedH
                        if (tileW > 1f && tileH > 1f) {
                            Image(
                                bitmap = tile.bitmap.asImageBitmap(),
                                contentDescription = null,
                                contentScale = ContentScale.FillBounds,
                                modifier = Modifier
                                    .offset { IntOffset(tileLeft.roundToInt(), tileTop.roundToInt()) }
                                    .size(
                                        width = with(density) { tileW.toDp() },
                                        height = with(density) { tileH.toDp() },
                                    ),
                            )
                        }
                    }

                    if (maskEnabled) {
                        maskBitmap?.let { mBmp ->
                            Image(
                                bitmap = mBmp.asImageBitmap(),
                                contentDescription = "Готовая маска объекта",
                                contentScale = ContentScale.Fit,
                                alpha = maskOpacity.coerceIn(0.1f, 1f),
                                modifier = Modifier.fillMaxSize(),
                            )
                        }
                    }
                }
            }
        }

        // 2. Индикатор масштаба под верхней панелью
        if (currentPhoto != null && scale > 1.05f) {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.9f),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = if (showOverlays) 42.dp else 8.dp, end = 8.dp)
                    .clickable {
                        scale = 1f
                        offsetX = 0f
                        offsetY = 0f
                    },
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Filled.ZoomOutMap,
                        contentDescription = "Сброс масштаба",
                        modifier = Modifier.size(15.dp),
                    )
                    Spacer(Modifier.width(4.dp))
                    Text(
                        text = String.format(Locale.US, "%.1f× Сброс", scale),
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
        }

        // 3. Полупрозрачная верхняя панель 36 dp
        AnimatedVisibility(
            visible = showOverlays,
            enter = fadeIn(),
            exit = fadeOut(),
            modifier = Modifier.align(Alignment.TopCenter),
        ) {
            Surface(
                color = overlayBg,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(36.dp),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(start = 2.dp, end = if (isFullscreen) 156.dp else 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconButton(
                        onClick = { if (currentIndex > 0) onSelectRow(rows[currentIndex - 1].rowId) },
                        enabled = currentIndex > 0,
                        modifier = Modifier.size(34.dp),
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowLeft,
                            contentDescription = "Предыдущий объект",
                            tint = Color.White,
                        )
                    }

                    val speciesText = currentRow.species.ifBlank { currentRow.lifeForm }
                    val resInfo = if (isWidePane) {
                        photoMeta?.let { " • ${it.displayWidth}×${it.displayHeight}" }.orEmpty()
                    } else {
                        ""
                    }
                    Text(
                        text = "${currentRow.fileName.ifBlank { "#${currentRow.rowId}" }} • $speciesText (${currentIndex + 1}/${rows.size})$resInfo",
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = Color.White,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )

                    IconButton(
                        onClick = { if (currentIndex < rows.lastIndex) onSelectRow(rows[currentIndex + 1].rowId) },
                        enabled = currentIndex < rows.lastIndex,
                        modifier = Modifier.size(34.dp),
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                            contentDescription = "Следующий объект",
                            tint = Color.White,
                        )
                    }
                }
            }
        }

        // 4. Полупрозрачная нижняя панель 44 dp + компактная лента миниатюр 48 dp
        AnimatedVisibility(
            visible = showOverlays,
            enter = fadeIn(),
            exit = fadeOut(),
            modifier = Modifier.align(Alignment.BottomCenter),
        ) {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (objectPhotos.size > 1) {
                    Surface(
                        color = Color.Black.copy(alpha = 0.45f),
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.padding(bottom = 4.dp, start = 6.dp, end = 6.dp),
                    ) {
                        Row(
                            modifier = Modifier
                                .height(48.dp)
                                .horizontalScroll(rememberScrollState())
                                .padding(horizontal = 4.dp, vertical = 3.dp),
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            objectPhotos.forEachIndexed { idx, file ->
                                val isSel = idx == safePhotoIdx
                                val thumb = thumbsByPath[file.absolutePath]
                                Surface(
                                    shape = RoundedCornerShape(5.dp),
                                    border = BorderStroke(
                                        width = if (isSel) 2.dp else 1.dp,
                                        color = if (isSel) Color.White else Color.White.copy(alpha = 0.35f),
                                    ),
                                    modifier = Modifier
                                        .size(42.dp)
                                        .clip(RoundedCornerShape(5.dp))
                                        .clickable { selectedPhotoIdx = idx },
                                ) {
                                    Box(contentAlignment = Alignment.Center) {
                                        if (thumb != null) {
                                            Image(
                                                bitmap = thumb.asImageBitmap(),
                                                contentDescription = file.name,
                                                contentScale = ContentScale.Crop,
                                                modifier = Modifier.fillMaxSize(),
                                            )
                                        } else {
                                            Text("${idx + 1}", color = Color.White, fontWeight = FontWeight.Bold)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Surface(
                    color = overlayBg,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(44.dp),
                ) {
                    val hasMask = currentMaskFile != null
                    Row(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(horizontal = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceEvenly,
                    ) {
                        if (objectPhotos.isNotEmpty()) {
                            IconButton(
                                onClick = { if (safePhotoIdx > 0) selectedPhotoIdx = safePhotoIdx - 1 },
                                enabled = safePhotoIdx > 0,
                                modifier = Modifier.size(34.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.AutoMirrored.Filled.KeyboardArrowLeft,
                                    contentDescription = "Предыдущий снимок",
                                    tint = if (safePhotoIdx > 0) Color.White else Color.White.copy(alpha = 0.35f),
                                )
                            }
                            Text(
                                text = "${safePhotoIdx + 1}/${objectPhotos.size}",
                                style = MaterialTheme.typography.bodyMedium,
                                color = Color.White,
                                fontWeight = FontWeight.SemiBold,
                            )
                            IconButton(
                                onClick = { if (safePhotoIdx < objectPhotos.lastIndex) selectedPhotoIdx = safePhotoIdx + 1 },
                                enabled = safePhotoIdx < objectPhotos.lastIndex,
                                modifier = Modifier.size(34.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                                    contentDescription = "Следующий снимок",
                                    tint = if (safePhotoIdx < objectPhotos.lastIndex) Color.White else Color.White.copy(alpha = 0.35f),
                                )
                            }
                        }

                        // Маска
                        Surface(
                            color = if (maskEnabled && hasMask) MaterialTheme.colorScheme.primary.copy(alpha = 0.85f)
                            else Color.Transparent,
                            shape = RoundedCornerShape(6.dp),
                            modifier = Modifier
                                .heightIn(min = 34.dp)
                                .clickable(enabled = hasMask) { onToggleMask(!maskEnabled) },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = if (isWidePane) 8.dp else 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    imageVector = Icons.Filled.Layers,
                                    contentDescription = "Маска",
                                    tint = if (hasMask) Color.White else Color.White.copy(alpha = 0.35f),
                                    modifier = Modifier.size(20.dp),
                                )
                                if (isWidePane) {
                                    Spacer(Modifier.width(4.dp))
                                    Text(
                                        text = if (hasMask) "Маска" else "Нет маски",
                                        color = if (hasMask) Color.White else Color.White.copy(alpha = 0.45f),
                                        style = MaterialTheme.typography.bodyMedium,
                                    )
                                }
                            }
                        }

                        // Прозрачность маски
                        if (hasMask && maskEnabled) {
                            Box {
                                Surface(
                                    color = Color.Transparent,
                                    shape = RoundedCornerShape(6.dp),
                                    modifier = Modifier
                                        .heightIn(min = 34.dp)
                                        .clickable { opacityMenuOpen = true },
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = if (isWidePane) 8.dp else 6.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Opacity,
                                            contentDescription = "Прозрачность",
                                            tint = Color.White,
                                            modifier = Modifier.size(20.dp),
                                        )
                                        if (isWidePane) {
                                            Spacer(Modifier.width(4.dp))
                                            Text(
                                                text = "Прозрачность",
                                                color = Color.White,
                                                style = MaterialTheme.typography.bodyMedium,
                                            )
                                        }
                                    }
                                }
                                DropdownMenu(
                                    expanded = opacityMenuOpen,
                                    onDismissRequest = { opacityMenuOpen = false },
                                ) {
                                    Column(
                                        modifier = Modifier
                                            .width(230.dp)
                                            .padding(horizontal = 14.dp, vertical = 8.dp),
                                    ) {
                                        Text(
                                            text = "Прозрачность маски: ${(maskOpacity * 100).roundToInt()}%",
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                        Slider(
                                            value = maskOpacity.coerceIn(0.2f, 1f),
                                            onValueChange = onChangeMaskOpacity,
                                            valueRange = 0.2f..1f,
                                        )
                                    }
                                }
                            }
                        }

                        // Камера
                        IconButton(
                            onClick = { onCapturePhoto(currentRow.rowId) },
                            modifier = Modifier.size(36.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Filled.CameraAlt,
                                contentDescription = "Сделать фото",
                                tint = Color.White,
                            )
                        }

                        // Удалить фото
                        if (currentPhoto != null) {
                            IconButton(
                                onClick = { pendingDeletePhoto = currentPhoto },
                                modifier = Modifier.size(36.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Filled.Delete,
                                    contentDescription = "Удалить фото",
                                    tint = Color.White,
                                )
                            }
                        }

                        // Во весь экран
                        IconButton(
                            onClick = onToggleFullscreen,
                            modifier = Modifier.size(36.dp),
                        ) {
                            Icon(
                                imageVector = if (isFullscreen) Icons.Filled.FullscreenExit else Icons.Filled.Fullscreen,
                                contentDescription = if (isFullscreen) "Показать панели" else "Во весь экран",
                                tint = Color.White,
                            )
                        }
                    }
                }
            }
        }
    }

    pendingDeletePhoto?.let { photoToDelete ->
        AlertDialog(
            onDismissRequest = { pendingDeletePhoto = null },
            title = { Text("Переместить фото в корзину?") },
            text = {
                Text(
                    "Снимок «${photoToDelete.name}» (и его маска при наличии) будут перенесены в корзину проекта «.vision_trash» с возможностью восстановления."
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        onDeletePhoto(currentRow.rowId, photoToDelete)
                        pendingDeletePhoto = null
                    },
                ) {
                    Text("В корзину")
                }
            },
            dismissButton = {
                OutlinedButton(onClick = { pendingDeletePhoto = null }) {
                    Text("Отмена")
                }
            },
        )
    }
}
