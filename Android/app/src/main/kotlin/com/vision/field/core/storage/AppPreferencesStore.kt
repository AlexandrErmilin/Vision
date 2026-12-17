package com.vision.field.core.storage

import android.content.Context
import com.vision.field.core.model.ProjectFolderSummary
import com.vision.field.core.model.RecentProjectEntry
import com.vision.field.core.model.WorkspaceLayoutCodec
import com.vision.field.core.model.WorkspaceLayoutState
import com.vision.field.ui.theme.AppThemeMode

/**
 * Сериализация и управление списком недавних проектов на чистом Kotlin
 * (без зависимости от android-заглушек org.json в локальных тестах).
 */
object RecentProjectsCodec {
    const val MAX_RECENT = 15
    private const val FIELD_SEP = "\u001F"
    private const val RECORD_SEP = "\u001E"

    fun serialize(entries: List<RecentProjectEntry>): String {
        return entries.take(MAX_RECENT).joinToString(separator = RECORD_SEP) { item ->
            listOf(
                escapeField(item.folderPath),
                escapeField(item.folderName),
                item.lastOpenedEpochMs.toString(),
                item.hasCsv.toString(),
                item.hasXlsx.toString(),
                item.hasGpkg.toString(),
                item.photoCount.toString(),
                item.cloudCount.toString(),
            ).joinToString(separator = FIELD_SEP)
        }
    }

    fun deserialize(raw: String?): List<RecentProjectEntry> {
        if (raw.isNullOrBlank()) return emptyList()
        return raw.split(RECORD_SEP)
            .asSequence()
            .filter { it.isNotEmpty() }
            .mapNotNull { record ->
                val parts = record.split(FIELD_SEP)
                if (parts.size < 8) return@mapNotNull null
                val path = unescapeField(parts[0]).trim()
                if (path.isEmpty()) return@mapNotNull null
                RecentProjectEntry(
                    folderPath = path,
                    folderName = unescapeField(parts[1]).ifEmpty { path },
                    lastOpenedEpochMs = parts[2].toLongOrNull() ?: 0L,
                    hasCsv = parts[3].toBooleanStrictOrNull() ?: false,
                    hasXlsx = parts[4].toBooleanStrictOrNull() ?: false,
                    hasGpkg = parts[5].toBooleanStrictOrNull() ?: false,
                    photoCount = parts[6].toIntOrNull() ?: 0,
                    cloudCount = parts[7].toIntOrNull() ?: 0,
                )
            }
            .take(MAX_RECENT)
            .toList()
    }

    fun upsert(
        current: List<RecentProjectEntry>,
        summary: ProjectFolderSummary,
        nowEpochMs: Long,
    ): List<RecentProjectEntry> {
        val newEntry = RecentProjectEntry(
            folderPath = summary.folderPath,
            folderName = summary.folderName,
            lastOpenedEpochMs = nowEpochMs,
            hasCsv = summary.hasCsv,
            hasXlsx = summary.hasXlsx,
            hasGpkg = summary.hasGpkg,
            photoCount = summary.photoCount,
            cloudCount = summary.totalCloudCount,
        )
        val filtered = current.filterNot { it.folderPath == summary.folderPath }
        return (listOf(newEntry) + filtered).take(MAX_RECENT)
    }

    fun remove(current: List<RecentProjectEntry>, folderPath: String): List<RecentProjectEntry> {
        return current.filterNot { it.folderPath == folderPath }
    }

    private fun escapeField(value: String): String {
        return value
            .replace("\\", "\\\\")
            .replace(FIELD_SEP, "\\u001f")
            .replace(RECORD_SEP, "\\u001e")
    }

    private fun unescapeField(value: String): String {
        val sb = StringBuilder(value.length)
        var i = 0
        while (i < value.length) {
            val ch = value[i]
            if (ch == '\\' && i + 1 < value.length) {
                if (value.startsWith("\\u001f", i)) {
                    sb.append(FIELD_SEP)
                    i += 6
                    continue
                }
                if (value.startsWith("\\u001e", i)) {
                    sb.append(RECORD_SEP)
                    i += 6
                    continue
                }
                if (value[i + 1] == '\\') {
                    sb.append('\\')
                    i += 2
                    continue
                }
            }
            sb.append(ch)
            i++
        }
        return sb.toString()
    }
}

/**
 * Хранение выбранной вручную системы координат для каждого проекта (по пути папки).
 */
object ProjectCrsOverrideCodec {
    private const val FIELD_SEP = "\u001F"
    private const val RECORD_SEP = "\u001E"

    fun serialize(map: Map<String, String>): String {
        return map.entries
            .filter { it.key.isNotBlank() && it.value.isNotBlank() }
            .joinToString(separator = RECORD_SEP) { (k, v) ->
                escape(k) + FIELD_SEP + escape(v)
            }
    }

    fun deserialize(raw: String?): Map<String, String> {
        if (raw.isNullOrBlank()) return emptyMap()
        val out = LinkedHashMap<String, String>()
        for (record in raw.split(RECORD_SEP)) {
            if (record.isEmpty()) continue
            val idx = record.indexOf(FIELD_SEP)
            if (idx <= 0) continue
            val key = unescape(record.substring(0, idx))
            val value = unescape(record.substring(idx + 1))
            if (key.isNotBlank() && value.isNotBlank()) {
                out[key] = value
            }
        }
        return out
    }

    private fun escape(s: String): String {
        return s.replace("\\", "\\\\")
            .replace(FIELD_SEP, "\\u001f")
            .replace(RECORD_SEP, "\\u001e")
    }

    private fun unescape(s: String): String {
        val sb = StringBuilder(s.length)
        var i = 0
        while (i < s.length) {
            val ch = s[i]
            if (ch == '\\' && i + 1 < s.length) {
                if (s.startsWith("\\u001f", i)) {
                    sb.append(FIELD_SEP)
                    i += 6
                    continue
                }
                if (s.startsWith("\\u001e", i)) {
                    sb.append(RECORD_SEP)
                    i += 6
                    continue
                }
                if (s[i + 1] == '\\') {
                    sb.append('\\')
                    i += 2
                    continue
                }
            }
            sb.append(ch)
            i++
        }
        return sb.toString()
    }
}

/**
 * Хранилище настроек интерфейса и списка недавних проектов Vision Полевой.
 */
class AppPreferencesStore(context: Context) {
    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun getThemeMode(): AppThemeMode {
        val raw = prefs.getString(KEY_THEME_MODE, AppThemeMode.SUNLIGHT.name)
        return AppThemeMode.fromStorageKey(raw)
    }

    fun setThemeMode(mode: AppThemeMode) {
        prefs.edit().putString(KEY_THEME_MODE, mode.name).apply()
    }

    fun isGloveMode(): Boolean = prefs.getBoolean(KEY_GLOVE_MODE, false)

    fun setGloveMode(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_GLOVE_MODE, enabled).apply()
    }

    fun isAutoSaveEnabled(): Boolean = prefs.getBoolean(KEY_AUTO_SAVE, true)

    fun setAutoSaveEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_AUTO_SAVE, enabled).apply()
    }

    fun getWorkspaceLayout(): WorkspaceLayoutState? =
        WorkspaceLayoutCodec.deserialize(prefs.getString(KEY_WORKSPACE_LAYOUT, null))

    fun setWorkspaceLayout(state: WorkspaceLayoutState) {
        prefs.edit().putString(KEY_WORKSPACE_LAYOUT, WorkspaceLayoutCodec.serialize(state)).apply()
    }

    fun isMaskEnabled(): Boolean = prefs.getBoolean(KEY_MASK_ENABLED, true)

    fun setMaskEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_MASK_ENABLED, enabled).apply()
    }

    fun getMaskOpacity(): Float = prefs.getFloat(KEY_MASK_OPACITY, 0.65f).coerceIn(0.2f, 1f)

    fun setMaskOpacity(opacity: Float) {
        prefs.edit().putFloat(KEY_MASK_OPACITY, opacity.coerceIn(0.2f, 1f)).apply()
    }

    fun getRecentProjects(): List<RecentProjectEntry> {
        return RecentProjectsCodec.deserialize(prefs.getString(KEY_RECENT_PROJECTS, null))
    }

    fun recordRecentProject(summary: ProjectFolderSummary, nowEpochMs: Long = System.currentTimeMillis()): List<RecentProjectEntry> {
        val updated = RecentProjectsCodec.upsert(getRecentProjects(), summary, nowEpochMs)
        prefs.edit().putString(KEY_RECENT_PROJECTS, RecentProjectsCodec.serialize(updated)).apply()
        return updated
    }

    fun removeRecentProject(folderPath: String): List<RecentProjectEntry> {
        val updated = RecentProjectsCodec.remove(getRecentProjects(), folderPath)
        prefs.edit().putString(KEY_RECENT_PROJECTS, RecentProjectsCodec.serialize(updated)).apply()
        return updated
    }

    fun getLastBrowsePath(): String? = prefs.getString(KEY_LAST_BROWSE_PATH, null)

    fun setLastBrowsePath(path: String) {
        prefs.edit().putString(KEY_LAST_BROWSE_PATH, path).apply()
    }

    fun getProjectCrsOverride(projectPath: String): String? {
        val map = ProjectCrsOverrideCodec.deserialize(prefs.getString(KEY_CRS_OVERRIDES, null))
        return map[projectPath]
    }

    fun setProjectCrsOverride(projectPath: String, overrideSpec: String?) {
        val map = ProjectCrsOverrideCodec.deserialize(prefs.getString(KEY_CRS_OVERRIDES, null)).toMutableMap()
        if (overrideSpec.isNullOrBlank()) {
            map.remove(projectPath)
        } else {
            map[projectPath] = overrideSpec.trim()
        }
        prefs.edit().putString(KEY_CRS_OVERRIDES, ProjectCrsOverrideCodec.serialize(map)).apply()
    }

    fun getMapBaseLayerId(): String =
        prefs.getString(KEY_MAP_BASE_LAYER, "OSM") ?: "OSM"

    fun setMapBaseLayerId(id: String) {
        prefs.edit().putString(KEY_MAP_BASE_LAYER, id).apply()
    }

    fun getMarkerColorModeId(): String =
        prefs.getString(KEY_MARKER_COLOR_MODE, "BY_STATUS") ?: "BY_STATUS"

    fun setMarkerColorModeId(id: String) {
        prefs.edit().putString(KEY_MARKER_COLOR_MODE, id).apply()
    }

    fun isMapClusteringEnabled(): Boolean = prefs.getBoolean(KEY_MAP_CLUSTERING, true)

    fun setMapClusteringEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_MAP_CLUSTERING, enabled).apply()
    }

    fun isMapLabelsEnabled(): Boolean = prefs.getBoolean(KEY_MAP_LABELS, true)

    fun setMapLabelsEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_MAP_LABELS, enabled).apply()
    }

    companion object {
        private const val PREFS_NAME = "vision_field_prefs"
        private const val KEY_THEME_MODE = "theme_mode"
        private const val KEY_GLOVE_MODE = "glove_mode"
        private const val KEY_AUTO_SAVE = "auto_save_enabled"
        private const val KEY_WORKSPACE_LAYOUT = "workspace_layout"
        private const val KEY_MASK_ENABLED = "mask_enabled"
        private const val KEY_MASK_OPACITY = "mask_opacity"
        private const val KEY_RECENT_PROJECTS = "recent_projects"
        private const val KEY_LAST_BROWSE_PATH = "last_browse_path"
        private const val KEY_CRS_OVERRIDES = "project_crs_overrides"
        private const val KEY_MAP_BASE_LAYER = "map_base_layer"
        private const val KEY_MARKER_COLOR_MODE = "marker_color_mode"
        private const val KEY_MAP_CLUSTERING = "map_clustering"
        private const val KEY_MAP_LABELS = "map_labels"
    }
}
