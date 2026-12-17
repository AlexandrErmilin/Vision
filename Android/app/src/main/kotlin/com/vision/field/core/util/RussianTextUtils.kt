package com.vision.field.core.util

import java.math.BigDecimal
import java.util.Locale

/**
 * Утилиты обработки русского текста и числовых полей в соответствии с настольным Vision.
 */
object RussianTextUtils {

    private val PURE_NUMBER_REGEX = Regex("^-?\\d+(?:\\.\\d+)?$")

    fun normalizeYo(text: String?): String {
        return (text ?: "").replace('ё', 'е').replace('Ё', 'Е')
    }

    fun ruAlphaSortKey(text: String?): String {
        return normalizeYo(text).trim().lowercase(Locale.ROOT)
    }

    fun cleanCellText(raw: String?): String {
        if (raw == null) return ""
        val trimmed = raw.trim()
        return if (trimmed.equals("nan", ignoreCase = true) ||
            trimmed.equals("none", ignoreCase = true) ||
            trimmed.equals("null", ignoreCase = true)
        ) {
            ""
        } else {
            raw
        }
    }

    fun parseSafeDouble(raw: String?, default: Double = 0.0): Double {
        if (raw.isNullOrBlank()) return default
        val normalized = raw.trim().replace(',', '.')
        if (normalized.equals("nan", ignoreCase = true) ||
            normalized.equals("none", ignoreCase = true) ||
            normalized.equals("inf", ignoreCase = true) ||
            normalized.equals("-inf", ignoreCase = true)
        ) {
            return default
        }
        val parsed = normalized.toDoubleOrNull() ?: return default
        return if (parsed.isFinite()) parsed else default
    }

    fun parseFiniteDoubleOrNull(raw: String?): Double? {
        if (raw.isNullOrBlank()) return null
        val normalized = raw.trim().replace(',', '.')
        val parsed = normalized.toDoubleOrNull() ?: return null
        return if (parsed.isFinite()) parsed else null
    }

    fun looksLikePureDecimal(raw: String?): Boolean {
        val s = raw?.trim() ?: return false
        if (s.isEmpty()) return false
        return PURE_NUMBER_REGEX.matches(s)
    }

    /**
     * Форматирует конечное число с плавающей точкой без лишней экспоненты и с отбрасыванием "-0.0".
     */
    fun formatCanonicalDouble(value: Double): String {
        val safe = if (!value.isFinite() || value == 0.0) 0.0 else value
        val bd = BigDecimal.valueOf(safe).stripTrailingZeros()
        val s = bd.toPlainString()
        // Как в Python str(float), сохраняем .0 для целых, если нужно, либо аккуратно возвращаем BigDecimal
        return if (s == "-0") "0" else s
    }
}
