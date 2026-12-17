package com.vision.field.core.model

/**
 * Единая схема стандартных столбцов проектов Vision (100% соответствие desktop DEFAULT_COLUMNS).
 */
object ProjectTableSchema {

    val DEFAULT_COLUMNS: List<String> = listOf(
        "FileName",
        "LifeForm",
        "Species",
        "Diam_cm",
        "Height_m",
        "Crown_Area_m2",
        "Status",
        "Habitus",
        "Crown_Defects",
        "Stem_Defects",
        "Comment",
        "X",
        "Y",
        "Lat",
        "Lon",
        "photos",
    )

    val NUMERIC_STANDARD_COLUMNS: Set<String> = setOf(
        "Diam_cm",
        "Height_m",
        "Crown_Area_m2",
        "X",
        "Y",
        "Lat",
        "Lon",
    )

    val COLUMN_HEADERS_RU: Map<String, String> = mapOf(
        "FileName" to "Имя файла",
        "LifeForm" to "Жизненная форма",
        "Species" to "Порода",
        "Diam_cm" to "Диаметр (см)",
        "Height_m" to "Высота (м)",
        "Crown_Area_m2" to "Крона (м²)",
        "Status" to "Состояние",
        "Habitus" to "Габитус",
        "Crown_Defects" to "Дефекты кроны",
        "Stem_Defects" to "Дефекты ствола",
        "Comment" to "Примечание",
        "X" to "X",
        "Y" to "Y",
        "Lat" to "Широта",
        "Lon" to "Долгота",
        "photos" to "Фотографии",
    )

    val STATUS_VALUES_RU: List<String> = listOf(
        "Хорошее",
        "Удовлетворительное",
        "Неудовлетворительное",
        "Аварийное",
        "Сухостой",
    )

    fun headerRuFor(columnName: String): String {
        return COLUMN_HEADERS_RU[columnName] ?: columnName
    }
}

/**
 * Промежуточный результат чтения плоской таблицы (CSV / XLSX).
 */
data class RawTableResult(
    val columns: List<String>,
    val rows: List<Map<String, String>>,
)
