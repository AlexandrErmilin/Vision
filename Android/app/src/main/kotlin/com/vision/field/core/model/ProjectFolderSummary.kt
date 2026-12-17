package com.vision.field.core.model

/**
 * Сводка содержимого выбранной папки проекта Vision (без декодирования .las/.laz).
 */
data class ProjectFolderSummary(
    val folderPath: String,
    val folderName: String,
    val csvFileNames: List<String>,
    val xlsxFileNames: List<String>,
    val gpkgFileNames: List<String>,
    val preferredTableFileName: String?,
    val hasPhotosDir: Boolean,
    val photoCount: Int,
    val hasMaskDir: Boolean,
    val maskCount: Int,
    val cloudCountsByClass: Map<VisionObjectClass, Int>,
    val hasCameraMeta: Boolean,
    val hasDropdownChoices: Boolean,
    val hasBasemapsDir: Boolean,
    val isVisionProject: Boolean,
) {
    val hasCsv: Boolean get() = csvFileNames.isNotEmpty()
    val hasXlsx: Boolean get() = xlsxFileNames.isNotEmpty()
    val hasGpkg: Boolean get() = gpkgFileNames.isNotEmpty()
    val hasAnyTable: Boolean get() = hasCsv || hasXlsx || hasGpkg
    val totalCloudCount: Int get() = cloudCountsByClass.values.sum()
}

/**
 * Запись в списке недавно открытых проектов.
 */
data class RecentProjectEntry(
    val folderPath: String,
    val folderName: String,
    val lastOpenedEpochMs: Long,
    val hasCsv: Boolean,
    val hasXlsx: Boolean,
    val hasGpkg: Boolean,
    val photoCount: Int,
    val cloudCount: Int,
)

/**
 * Корневой накопитель устройства (внутренняя память, SD-карта, USB-накопитель).
 */
data class StorageRootInfo(
    val id: String,
    val label: String,
    val path: String,
    val isRemovable: Boolean,
    val freeBytes: Long,
    val totalBytes: Long,
)

/**
 * Подпапка при просмотре каталогов в проводнике проекта.
 */
data class FolderListItem(
    val path: String,
    val name: String,
    val isVisionProject: Boolean,
    val hasTables: Boolean,
    val photoCount: Int,
    val cloudCount: Int,
)
