package com.vision.field.core.model

import java.io.File
import java.util.Locale

/**
 * Все 8 разделов объектов проекта Vision (полное соответствие CLASS_CONFIG настольной версии).
 */
enum class VisionObjectClass(
    val code: String,
    val folderName: String,
    val displayNameRu: String,
    val pluralNameRu: String,
    val colorArgb: Long,
) {
    TREE("t", "t", "Дерево", "Деревья", 0xFF52B788),
    BUSH("b", "b", "Кустарник", "Кустарники", 0xFF2EC4B6),
    ANTHROPOGEN("a", "a", "Антропоген", "Антропоген", 0xFFF4A261),
    LAWN("g", "g", "Газон", "Газоны", 0xFFA7C957),
    FLOWERBED("f", "f", "Цветник", "Цветники", 0xFFE5989B),
    MASSIF("m", "m", "Растительный массив", "Массивы", 0xFF4EA8DE),
    HEDGE("h", "h", "Живая изгородь", "Изгороди", 0xFF74C69D),
    VERTICAL("v", "v", "Вертикальное озеленение", "Верт. озеленение", 0xFFB5838D);

    companion object {
        private val FILE_PREFIX_REGEX = Regex("^([a-zA-Z]+)[_-]?\\d*")

        fun fromCode(code: String?): VisionObjectClass? {
            val normalized = code?.trim()?.lowercase(Locale.ROOT) ?: return null
            return entries.firstOrNull { it.code == normalized }
        }

        /**
         * Определяет раздел по имени файла или пути (например t_0001.las -> TREE).
         */
        fun detectFromFileName(
            fileNameOrPath: String?,
            default: VisionObjectClass? = TREE,
        ): VisionObjectClass? {
            val raw = fileNameOrPath?.trim().orEmpty()
            if (raw.isEmpty()) return default

            val file = File(raw.replace('\\', '/'))
            val stem = file.nameWithoutExtension.lowercase(Locale.ROOT)
            val match = FILE_PREFIX_REGEX.find(stem)
            if (match != null) {
                val pfx = match.groupValues[1].lowercase(Locale.ROOT)
                fromCode(pfx)?.let { return it }
                if (pfx.startsWith("tree")) return TREE
                if (pfx.startsWith("bush")) return BUSH
                if (pfx.startsWith("anthro") || pfx.startsWith("antrop")) return ANTHROPOGEN
            }

            var parent = file.parentFile
            while (parent != null) {
                val partLower = parent.name.lowercase(Locale.ROOT)
                fromCode(partLower)?.let { return it }
                if (partLower.startsWith("tree")) return TREE
                if (partLower.startsWith("bush")) return BUSH
                if (partLower.startsWith("anthro") || partLower.startsWith("antrop")) return ANTHROPOGEN
                parent = parent.parentFile
            }
            return default
        }

        /**
         * Определяет раздел по строковому значению LifeForm (полное соответствие detect_class_from_string).
         */
        fun detectFromLifeForm(lifeForm: String?): VisionObjectClass? {
            val s = lifeForm?.trim()?.lowercase(Locale.ROOT).orEmpty()
            if (s.isEmpty()) return null
            fromCode(s)?.let { return it }
            return when {
                "дерев" in s || "tree" in s -> TREE
                "кустар" in s || "bush" in s -> BUSH
                "антропоген" in s || "антроп" in s || "anthro" in s -> ANTHROPOGEN
                "газон" in s || "grass" in s -> LAWN
                "цветник" in s || "flower" in s -> FLOWERBED
                "массив" in s || "massif" in s -> MASSIF
                "изгород" in s || "hedge" in s -> HEDGE
                "вертикал" in s || "vertical" in s -> VERTICAL
                else -> null
            }
        }
    }
}
