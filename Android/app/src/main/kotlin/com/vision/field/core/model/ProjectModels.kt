package com.vision.field.core.model

import com.vision.field.core.util.RussianTextUtils
import java.io.File

/**
 * Бинарная геометрия GeoPackage (GP + WKB), сохраняемая без искажений при редактировании таблиц.
 */
data class GpkgGeometry(
    val rawBlob: ByteArray,
    val srsId: Int,
    val x: Double?,
    val y: Double?,
    val z: Double? = null,
    val minX: Double? = x,
    val maxX: Double? = x,
    val minY: Double? = y,
    val maxY: Double? = y,
    val isEmpty: Boolean = false,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is GpkgGeometry) return false
        return rawBlob.contentEquals(other.rawBlob) &&
            srsId == other.srsId &&
            x == other.x &&
            y == other.y &&
            z == other.z &&
            minX == other.minX &&
            maxX == other.maxX &&
            minY == other.minY &&
            maxY == other.maxY &&
            isEmpty == other.isEmpty
    }

    override fun hashCode(): Int {
        var result = rawBlob.contentHashCode()
        result = 31 * result + srsId
        result = 31 * result + (x?.hashCode() ?: 0)
        result = 31 * result + (y?.hashCode() ?: 0)
        result = 31 * result + (z?.hashCode() ?: 0)
        result = 31 * result + isEmpty.hashCode()
        return result
    }
}

/**
 * Описание пространственной системы координат (из gpkg_spatial_ref_sys).
 */
data class CrsInfo(
    val srsId: Int,
    val srsName: String,
    val organization: String,
    val orgCoordsysId: Int,
    val definitionWkt: String,
)

/**
 * Единая строка таблицы проекта Vision: хранит как 16 стандартных столбцов,
 * так и любые дополнительные столбцы проекта, привязку к fid GeoPackage и исходную геометрию.
 */
data class ProjectObjectRow(
    val rowId: Long,
    val gpkgFid: Long? = null,
    val values: Map<String, String> = emptyMap(),
    val geometry: GpkgGeometry? = null,
) {
    val fileName: String get() = values["FileName"].orEmpty().trim()
    val lifeForm: String get() = values["LifeForm"].orEmpty().trim()
    val species: String get() = values["Species"].orEmpty().trim()
    val diamCm: Double get() = RussianTextUtils.parseSafeDouble(values["Diam_cm"])
    val heightM: Double get() = RussianTextUtils.parseSafeDouble(values["Height_m"])
    val crownAreaM2: Double get() = RussianTextUtils.parseSafeDouble(values["Crown_Area_m2"])
    val status: String get() = values["Status"].orEmpty().trim().ifEmpty { "Хорошее" }
    val habitus: String get() = values["Habitus"].orEmpty()
    val crownDefects: String get() = values["Crown_Defects"].orEmpty()
    val stemDefects: String get() = values["Stem_Defects"].orEmpty()
    val comment: String get() = values["Comment"].orEmpty()
    val x: Double get() = RussianTextUtils.parseSafeDouble(values["X"])
    val y: Double get() = RussianTextUtils.parseSafeDouble(values["Y"])
    val lat: Double get() = RussianTextUtils.parseSafeDouble(values["Lat"])
    val lon: Double get() = RussianTextUtils.parseSafeDouble(values["Lon"])
    val photos: String get() = values["photos"].orEmpty()

    val objectClass: VisionObjectClass
        get() = VisionObjectClass.detectFromFileName(fileName) ?: VisionObjectClass.TREE

    fun getField(column: String): String = values[column].orEmpty()

    fun withField(column: String, value: String): ProjectObjectRow {
        val next = LinkedHashMap<String, String>(values.size + 2)
        next.putAll(values)
        next[column] = value
        return copy(values = next)
    }

    fun withFields(updates: Map<String, String>): ProjectObjectRow {
        if (updates.isEmpty()) return this
        val next = LinkedHashMap<String, String>(values.size + updates.size)
        next.putAll(values)
        updates.forEach { (k, v) -> next[k] = v }
        return copy(values = next)
    }
}

/**
 * Полное состояние загруженных таблиц проекта Vision в памяти.
 */
data class ProjectTableData(
    val projectDir: File,
    val columns: List<String>,
    val rows: List<ProjectObjectRow>,
    val csvPath: File? = null,
    val xlsxPath: File? = null,
    val gpkgPath: File? = null,
    val gpkgTableName: String = "Tree",
    val gpkgGeomColumn: String = "geom",
    val gpkgFidColumn: String = "fid",
    val crsInfo: CrsInfo? = null,
    val sourceFormatLabel: String = "",
    val deletedGpkgFids: List<Long> = emptyList(),
) {
    val extraColumns: List<String>
        get() = columns.filterNot { it in ProjectTableSchema.DEFAULT_COLUMNS }

    fun updateRow(rowId: Long, updates: Map<String, String>): ProjectTableData {
        val nextRows = rows.map { r ->
            if (r.rowId == rowId) r.withFields(updates) else r
        }
        return copy(rows = nextRows)
    }
}

/**
 * Результат атомарного сохранения проекта в CSV / XLSX / GeoPackage.
 */
data class SaveResult(
    val success: Boolean,
    val savedFormats: List<String>,
    val message: String,
    val updatedTableData: ProjectTableData? = null,
)
