package com.vision.field.data.map

import com.vision.field.data.crs.GeoBounds
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.max
import kotlin.math.min

data class TileCoord(
    val z: Int,
    val x: Int,
    val y: Int,
)

enum class OfflineAreaMode(val titleRu: String) {
    PROJECT_BOUNDS("По границам проекта"),
    CURRENT_VIEWPORT("Текущий экран"),
}

data class OfflineDownloadEstimate(
    val bounds: GeoBounds,
    val layer: MapBaseLayer,
    val minZoom: Int,
    val maxZoom: Int,
    val tileCount: Long,
    val estimatedMb: Double,
    val exceedsCap: Boolean,
)

data class OfflineDownloadProgress(
    val isRunning: Boolean = false,
    val isPaused: Boolean = false,
    val isFinished: Boolean = false,
    val layer: MapBaseLayer = MapBaseLayer.OSM,
    val completed: Int = 0,
    val skippedCached: Int = 0,
    val failed: Int = 0,
    val total: Int = 0,
    val bytesDownloaded: Long = 0L,
    val statusTextRu: String = "",
) {
    val fraction: Float
        get() = if (total <= 0) 0f else (completed.toFloat() / total.toFloat()).coerceIn(0f, 1f)
}

/**
 * Офлайн-загрузчик картографических плиток по заданному прямоугольнику и диапазону масштабов.
 * Поддерживает оценку объёма до скачивания, докачку (пропуск уже сохранённых плиток), паузу и отмену.
 */
class OfflineTileDownloader(
    private val tileDiskStore: TileDiskStore,
    private val scope: CoroutineScope,
) {
    private val _progress = MutableStateFlow(OfflineDownloadProgress())
    val progress: StateFlow<OfflineDownloadProgress> = _progress.asStateFlow()

    @Volatile
    private var paused = false
    private var activeJob: Job? = null

    fun startDownload(
        bounds: GeoBounds,
        layer: MapBaseLayer,
        minZoom: Int,
        maxZoom: Int,
        onFinished: () -> Unit = {},
    ) {
        if (layer == MapBaseLayer.NONE_GRID) return
        activeJob?.cancel()
        paused = false

        val coords = enumerateTiles(bounds, minZoom, maxZoom, MAX_DOWNLOAD_TILES)
        if (coords.isEmpty()) {
            _progress.value = OfflineDownloadProgress(
                isRunning = false,
                isFinished = true,
                layer = layer,
                statusTextRu = "Нет плиток для загрузки в выбранной области.",
            )
            return
        }

        val total = coords.size
        _progress.value = OfflineDownloadProgress(
            isRunning = true,
            isPaused = false,
            isFinished = false,
            layer = layer,
            total = total,
            statusTextRu = "Подготовка загрузки ($total шт.)…",
        )

        activeJob = scope.launch(Dispatchers.IO) {
            val nextIdx = AtomicInteger(0)
            val doneCount = AtomicInteger(0)
            val skipCount = AtomicInteger(0)
            val failCount = AtomicInteger(0)
            val byteSum = AtomicLong(0L)

            try {
                coroutineScope {
                    val workerCount = 3
                    val workers = List(workerCount) {
                        launch {
                            while (true) {
                                while (paused) {
                                    delay(200)
                                }
                                val idx = nextIdx.getAndIncrement()
                                if (idx >= coords.size) break
                                val c = coords[idx]
                                val res = tileDiskStore.downloadAndStoreOnly(layer, c.z, c.x, c.y)
                                when {
                                    res < 0 -> skipCount.incrementAndGet()
                                    res > 0 -> byteSum.addAndGet(res.toLong())
                                    else -> failCount.incrementAndGet()
                                }
                                val done = doneCount.incrementAndGet()
                                if (done % 4 == 0 || done == total) {
                                    _progress.value = _progress.value.copy(
                                        isRunning = true,
                                        isPaused = paused,
                                        completed = done,
                                        skippedCached = skipCount.get(),
                                        failed = failCount.get(),
                                        bytesDownloaded = byteSum.get(),
                                        statusTextRu = "Загружено $done из $total",
                                    )
                                }
                            }
                        }
                    }
                    workers.joinAll()
                }

                val skipped = skipCount.get()
                val failed = failCount.get()
                val loadedNew = (total - skipped - failed).coerceAtLeast(0)
                _progress.value = OfflineDownloadProgress(
                    isRunning = false,
                    isPaused = false,
                    isFinished = true,
                    layer = layer,
                    completed = total,
                    skippedCached = skipped,
                    failed = failed,
                    total = total,
                    bytesDownloaded = byteSum.get(),
                    statusTextRu = "Готово: новых $loadedNew, уже было $skipped" +
                        if (failed > 0) ", ошибок $failed" else "",
                )
                onFinished()
            } catch (_: CancellationException) {
                _progress.value = _progress.value.copy(
                    isRunning = false,
                    isPaused = false,
                    statusTextRu = "Загрузка отменена (${doneCount.get()} из $total)",
                )
            }
        }
    }

    fun togglePause() {
        val current = _progress.value
        if (!current.isRunning) return
        paused = !paused
        _progress.value = current.copy(
            isPaused = paused,
            statusTextRu = if (paused) "Пауза (${current.completed} из ${current.total})"
            else "Возобновление (${current.completed} из ${current.total})…",
        )
    }

    fun cancel() {
        paused = false
        activeJob?.cancel()
        activeJob = null
    }

    companion object {
        const val MAX_DOWNLOAD_TILES: Int = 8_000

        fun estimateTiles(
            bounds: GeoBounds,
            layer: MapBaseLayer,
            minZoom: Int,
            maxZoom: Int,
        ): OfflineDownloadEstimate {
            val zMin = min(minZoom, maxZoom).coerceIn(2, layer.maxNativeZoom)
            val zMax = max(minZoom, maxZoom).coerceIn(zMin, layer.maxNativeZoom)
            var count = 0L

            for (z in zMin..zMax) {
                val x0 = WebMercator.lonToTileX(min(bounds.minLon, bounds.maxLon), z)
                val x1 = WebMercator.lonToTileX(max(bounds.minLon, bounds.maxLon), z)
                val y0 = WebMercator.latToTileY(max(bounds.minLat, bounds.maxLat), z)
                val y1 = WebMercator.latToTileY(min(bounds.minLat, bounds.maxLat), z)
                val cols = (x1 - x0 + 1).coerceAtLeast(1).toLong()
                val rows = (y1 - y0 + 1).coerceAtLeast(1).toLong()
                count += cols * rows
            }

            val estMb = (count.toDouble() * layer.avgTileKb.toDouble()) / 1024.0
            return OfflineDownloadEstimate(
                bounds = bounds,
                layer = layer,
                minZoom = zMin,
                maxZoom = zMax,
                tileCount = count,
                estimatedMb = estMb,
                exceedsCap = count > MAX_DOWNLOAD_TILES,
            )
        }

        fun enumerateTiles(
            bounds: GeoBounds,
            minZoom: Int,
            maxZoom: Int,
            maxTilesCap: Int = MAX_DOWNLOAD_TILES,
        ): List<TileCoord> {
            val zMin = min(minZoom, maxZoom).coerceIn(2, 19)
            val zMax = max(minZoom, maxZoom).coerceIn(zMin, 19)
            val list = ArrayList<TileCoord>(256)

            for (z in zMin..zMax) {
                val x0 = WebMercator.lonToTileX(min(bounds.minLon, bounds.maxLon), z)
                val x1 = WebMercator.lonToTileX(max(bounds.minLon, bounds.maxLon), z)
                val y0 = WebMercator.latToTileY(max(bounds.minLat, bounds.maxLat), z)
                val y1 = WebMercator.latToTileY(min(bounds.minLat, bounds.maxLat), z)
                for (y in y0..y1) {
                    for (x in x0..x1) {
                        if (list.size >= maxTilesCap) return list
                        list.add(TileCoord(z, x, y))
                    }
                }
            }
            return list
        }
    }
}
