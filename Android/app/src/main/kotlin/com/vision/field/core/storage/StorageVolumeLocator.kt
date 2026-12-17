package com.vision.field.core.storage

import android.content.Context
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.os.storage.StorageManager
import androidx.core.content.ContextCompat
import com.vision.field.core.model.StorageRootInfo
import java.io.File
import java.util.LinkedHashMap

/**
 * Поиск доступных накопителей (внутренняя память, съёмная SD-карта, USB-флешка)
 * без использования скрытых API на Android 7.0–15.
 */
object StorageVolumeLocator {

    fun listStorageRoots(context: Context): List<StorageRootInfo> {
        val byCanonicalPath = LinkedHashMap<String, StorageRootInfo>()

        fun addCandidate(file: File?, label: String, isRemovable: Boolean) {
            if (file == null || !file.exists() || !file.isDirectory) return
            val canonical = runCatching { file.canonicalPath }.getOrElse { file.absolutePath }
            if (byCanonicalPath.containsKey(canonical)) return
            val (free, total) = readSpaceStats(file)
            byCanonicalPath[canonical] = StorageRootInfo(
                id = canonical,
                label = label,
                path = file.absolutePath,
                isRemovable = isRemovable,
                freeBytes = free,
                totalBytes = total,
            )
        }

        // 1. Основная внутренняя память устройства
        @Suppress("DEPRECATION")
        val primaryRoot = Environment.getExternalStorageDirectory()
        addCandidate(
            file = primaryRoot,
            label = "Внутренняя память",
            isRemovable = false,
        )

        // 2. Съёмные накопители через StorageManager на Android 11+ (API 30+)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val sm = context.getSystemService(Context.STORAGE_SERVICE) as? StorageManager
            sm?.storageVolumes?.forEachIndexed { idx, vol ->
                val dir = vol.directory
                if (dir != null) {
                    val desc = vol.getDescription(context)?.takeIf { it.isNotBlank() }
                        ?: if (vol.isRemovable) "Съёмный накопитель ${idx + 1}" else "Внутренняя память"
                    addCandidate(
                        file = dir,
                        label = desc,
                        isRemovable = vol.isRemovable,
                    )
                }
            }
        }

        // 3. Безопасный fallback для Android 7.0–10: извлечение корня тома из getExternalFilesDirs
        val extDirs = ContextCompat.getExternalFilesDirs(context, null)
        var removableIdx = 1
        extDirs.forEach { appSpecificDir ->
            val volumeRoot = extractVolumeRootFromAppDir(appSpecificDir)
            if (volumeRoot != null) {
                val canonical = runCatching { volumeRoot.canonicalPath }.getOrElse { volumeRoot.absolutePath }
                if (!byCanonicalPath.containsKey(canonical)) {
                    val isRemovable = runCatching {
                        Environment.isExternalStorageRemovable(volumeRoot)
                    }.getOrDefault(true)
                    val label = if (isRemovable) {
                        "SD-карта / Накопитель $removableIdx".also { removableIdx++ }
                    } else {
                        "Внутренняя память"
                    }
                    addCandidate(
                        file = volumeRoot,
                        label = label,
                        isRemovable = isRemovable,
                    )
                }
            }
        }

        return byCanonicalPath.values.toList()
    }

    /**
     * Извлекает корень накопителя из пути вида /storage/XXXX-XXXX/Android/data/<pkg>/files.
     */
    internal fun extractVolumeRootFromAppDir(appDir: File?): File? {
        if (appDir == null) return null
        val path = appDir.absolutePath.replace('\\', '/')
        val marker = "/Android/data/"
        val idx = path.indexOf(marker)
        if (idx <= 0) return null
        val root = File(path.substring(0, idx))
        return if (root.exists() && root.isDirectory) root else null
    }

    private fun readSpaceStats(dir: File): Pair<Long, Long> {
        return runCatching {
            val stat = StatFs(dir.absolutePath)
            val free = stat.availableBytes
            val total = stat.totalBytes
            free to total
        }.getOrDefault(0L to 0L)
    }
}
