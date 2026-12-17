package com.vision.field.core.storage

import com.vision.field.core.model.FolderListItem
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.VisionObjectClass
import java.io.File
import java.util.EnumMap
import java.util.Locale

/**
 * Быстрый инспектор папок проекта Vision на базе java.io.File (совместим с API 24+).
 * Строго не открывает и не декодирует содержимое файлов .las / .laz — учитывает только их наличие и счётчики.
 */
object ProjectFolderInspector {

    private val PHOTO_EXTENSIONS = setOf("jpg", "jpeg", "png", "webp", "bmp")
    private val CLOUD_EXTENSIONS = setOf("las", "laz")

    /**
     * Анализирует папку-кандидат и формирует сводку структуры проекта Vision.
     */
    fun inspect(folder: File): ProjectFolderSummary {
        if (!folder.exists() || !folder.isDirectory) {
            return ProjectFolderSummary(
                folderPath = folder.absolutePath,
                folderName = folder.name.ifEmpty { folder.absolutePath },
                csvFileNames = emptyList(),
                xlsxFileNames = emptyList(),
                gpkgFileNames = emptyList(),
                preferredTableFileName = null,
                hasPhotosDir = false,
                photoCount = 0,
                hasMaskDir = false,
                maskCount = 0,
                cloudCountsByClass = emptyMap(),
                hasCameraMeta = false,
                hasDropdownChoices = false,
                hasBasemapsDir = false,
                isVisionProject = false,
            )
        }

        val rootFiles = folder.listFiles().orEmpty()

        fun findTables(ext: String, preferredSuffix: String): List<String> {
            val all = rootFiles
                .filter { f ->
                    f.isFile &&
                        !f.name.startsWith("~$") &&
                        !f.name.startsWith(".") &&
                        !f.name.endsWith(".bak", ignoreCase = true) &&
                        f.extension.lowercase(Locale.ROOT) == ext
                }
                .map { it.name }
                .sorted()
            val pref = all.filter { it.endsWith(preferredSuffix, ignoreCase = true) }
            val rest = all.filterNot { it.endsWith(preferredSuffix, ignoreCase = true) }
            return pref + rest
        }

        val csvFiles = findTables("csv", "_Tree_WGS.csv")
        val xlsxFiles = findTables("xlsx", "_Tree_WGS.xlsx")
        val gpkgFiles = findTables("gpkg", "_Tree_WGS.gpkg")

        val preferredTable = choosePreferredTable(csvFiles, xlsxFiles, gpkgFiles)

        val photosDir = File(folder, "photos")
        val hasPhotosDir = photosDir.exists() && photosDir.isDirectory
        val maskDir = File(photosDir, "mask")
        val hasMaskDir = maskDir.exists() && maskDir.isDirectory

        val photoCount = if (hasPhotosDir) {
            countFilesByExtension(
                dir = photosDir,
                extensions = PHOTO_EXTENSIONS,
                skipDirNamed = "mask",
                countMode = ImageCountMode.PHOTOS_ONLY,
            )
        } else {
            0
        }

        val maskCountInMaskDir = if (hasMaskDir) {
            countFilesByExtension(
                dir = maskDir,
                extensions = PHOTO_EXTENSIONS,
                countMode = ImageCountMode.ALL_IMAGES,
            )
        } else {
            0
        }
        val inlineMaskCount = if (hasPhotosDir) {
            countFilesByExtension(
                dir = photosDir,
                extensions = PHOTO_EXTENSIONS,
                skipDirNamed = "mask",
                countMode = ImageCountMode.MASK_SUFFIX_ONLY,
            )
        } else {
            0
        }
        val maskCount = maskCountInMaskDir + inlineMaskCount

        val cloudCounts = EnumMap<VisionObjectClass, Int>(VisionObjectClass::class.java)
        for (cls in VisionObjectClass.entries) {
            val classDir = File(folder, cls.folderName)
            if (classDir.exists() && classDir.isDirectory) {
                val cnt = classDir.listFiles().orEmpty().count { f ->
                    f.isFile && f.extension.lowercase(Locale.ROOT) in CLOUD_EXTENSIONS
                }
                if (cnt > 0) {
                    cloudCounts[cls] = cnt
                }
            }
        }

        val hasCameraMeta = File(folder, "camera_meta.json").isFile
        val hasDropdownChoices = File(folder, "dropdown_choices.json").isFile
        val basemapsDir = File(folder, "basemaps")
        val hasBasemapsDir = basemapsDir.exists() && basemapsDir.isDirectory

        val totalClouds = cloudCounts.values.sum()
        val hasAnyTable = csvFiles.isNotEmpty() || xlsxFiles.isNotEmpty() || gpkgFiles.isNotEmpty()
        val isVisionProject = hasAnyTable || totalClouds > 0 || photoCount > 0 || hasCameraMeta

        return ProjectFolderSummary(
            folderPath = folder.absolutePath,
            folderName = folder.name.ifEmpty { folder.absolutePath },
            csvFileNames = csvFiles,
            xlsxFileNames = xlsxFiles,
            gpkgFileNames = gpkgFiles,
            preferredTableFileName = preferredTable,
            hasPhotosDir = hasPhotosDir,
            photoCount = photoCount,
            hasMaskDir = hasMaskDir,
            maskCount = maskCount,
            cloudCountsByClass = cloudCounts,
            hasCameraMeta = hasCameraMeta,
            hasDropdownChoices = hasDropdownChoices,
            hasBasemapsDir = hasBasemapsDir,
            isVisionProject = isVisionProject,
        )
    }

    /**
     * Формирует отсортированный список подпапок с пометкой найденных проектов Vision.
     */
    fun listSubfolders(parentDir: File): List<FolderListItem> {
        if (!parentDir.exists() || !parentDir.isDirectory) return emptyList()
        val dirs = parentDir.listFiles().orEmpty()
            .filter { it.isDirectory && !it.name.startsWith(".") }
            .sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it.name })

        val items = dirs.map { sub ->
            val summary = inspect(sub)
            FolderListItem(
                path = sub.absolutePath,
                name = sub.name,
                isVisionProject = summary.isVisionProject,
                hasTables = summary.hasAnyTable,
                photoCount = summary.photoCount,
                cloudCount = summary.totalCloudCount,
            )
        }

        // Сначала показываем распознанные проекты Vision, затем остальные папки по алфавиту
        return items.sortedWith(
            compareByDescending<FolderListItem> { it.isVisionProject }
                .thenBy(String.CASE_INSENSITIVE_ORDER) { it.name }
        )
    }

    private fun choosePreferredTable(
        csv: List<String>,
        xlsx: List<String>,
        gpkg: List<String>,
    ): String? {
        val treeCsv = csv.firstOrNull { it.endsWith("_Tree_WGS.csv", ignoreCase = true) }
        if (treeCsv != null) return treeCsv
        val treeXlsx = xlsx.firstOrNull { it.endsWith("_Tree_WGS.xlsx", ignoreCase = true) }
        if (treeXlsx != null) return treeXlsx
        val treeGpkg = gpkg.firstOrNull { it.endsWith("_Tree_WGS.gpkg", ignoreCase = true) }
        if (treeGpkg != null) return treeGpkg
        return csv.firstOrNull() ?: xlsx.firstOrNull() ?: gpkg.firstOrNull()
    }

    private enum class ImageCountMode {
        PHOTOS_ONLY,
        MASK_SUFFIX_ONLY,
        ALL_IMAGES,
    }

    private fun countFilesByExtension(
        dir: File,
        extensions: Set<String>,
        skipDirNamed: String? = null,
        countMode: ImageCountMode = ImageCountMode.ALL_IMAGES,
    ): Int {
        var count = 0
        val children = dir.listFiles().orEmpty()
        for (child in children) {
            if (child.isDirectory) {
                if (skipDirNamed != null && child.name.equals(skipDirNamed, ignoreCase = true)) {
                    continue
                }
                count += countFilesByExtension(
                    dir = child,
                    extensions = extensions,
                    skipDirNamed = null,
                    countMode = countMode,
                )
            } else if (child.isFile) {
                val ext = child.extension.lowercase(Locale.ROOT)
                if (ext in extensions) {
                    val isMaskNamed = child.nameWithoutExtension.endsWith("_mask", ignoreCase = true)
                    val matches = when (countMode) {
                        ImageCountMode.PHOTOS_ONLY -> !isMaskNamed
                        ImageCountMode.MASK_SUFFIX_ONLY -> isMaskNamed
                        ImageCountMode.ALL_IMAGES -> true
                    }
                    if (matches) {
                        count++
                    }
                }
            }
        }
        return count
    }
}
