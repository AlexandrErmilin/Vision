package com.vision.field.ui.theme

/**
 * Поддерживаемые цветовые темы оформления Vision Полевой.
 */
enum class AppThemeMode(
    val titleRu: String,
    val descriptionRu: String,
) {
    SUNLIGHT(
        titleRu = "Улица (Солнце)",
        descriptionRu = "Максимальная контрастность для работы на ярком солнце",
    ),
    LIGHT(
        titleRu = "Светлая",
        descriptionRu = "Дневная спокойная цветовая схема",
    ),
    DARK(
        titleRu = "Тёмная",
        descriptionRu = "Тёмная палитра в едином стиле с настольным Vision",
    );

    fun next(): AppThemeMode {
        val all = entries
        return all[(ordinal + 1) % all.size]
    }

    companion object {
        fun fromStorageKey(key: String?): AppThemeMode {
            return entries.firstOrNull { it.name == key } ?: SUNLIGHT
        }
    }
}
