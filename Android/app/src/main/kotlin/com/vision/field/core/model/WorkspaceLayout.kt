package com.vision.field.core.model

import java.util.Locale

/**
 * Разделы рабочего пространства открытого проекта.
 */
enum class WorkspaceSection(
    val titleRu: String,
    val shortRu: String,
) {
    OVERVIEW("Обзор проекта", "Обзор"),
    MAP("Карта", "Карта"),
    PHOTOS("Фото и маски", "Фото"),
    TABLE("Таблица объектов", "Таблица"),
    CARD("Карточка объекта", "Карточка"),
    CHECKS("Проверка и корзина", "Проверка"),
}

/**
 * Позиция окна при разделении экрана.
 */
enum class PaneSlot {
    PRIMARY,
    SECONDARY,
}

/**
 * Состояние однооконной и двухоконной раскладки рабочего пространства.
 */
data class WorkspaceLayoutState(
    val primary: WorkspaceSection = WorkspaceSection.TABLE,
    val secondary: WorkspaceSection? = null,
    val splitRatio: Float = 0.5f,
    val focused: PaneSlot = PaneSlot.PRIMARY,
    val maximized: PaneSlot? = null,
    val fullscreen: Boolean = false,
    val returnSection: WorkspaceSection? = null,
) {

    fun activeSlot(): PaneSlot = if (secondary == null) PaneSlot.PRIMARY else focused

    fun activeSection(): WorkspaceSection = when {
        secondary == null -> primary
        maximized == PaneSlot.PRIMARY -> primary
        maximized == PaneSlot.SECONDARY -> secondary
        focused == PaneSlot.SECONDARY -> secondary
        else -> primary
    }

    fun slotOf(section: WorkspaceSection): PaneSlot? = when {
        primary == section -> PaneSlot.PRIMARY
        secondary == section -> PaneSlot.SECONDARY
        else -> null
    }

    fun visibleSections(): List<WorkspaceSection> = when {
        secondary == null -> listOf(primary)
        fullscreen -> listOf(activeSection())
        maximized == PaneSlot.PRIMARY -> listOf(primary)
        maximized == PaneSlot.SECONDARY -> listOf(secondary)
        else -> listOf(primary, secondary)
    }

    fun isTwoPaneVisible(): Boolean = secondary != null && maximized == null && !fullscreen

    /**
     * Открывает [section] в активном окне. Если этот раздел уже открыт в соседнем окне —
     * окна меняются местами без дублирования.
     */
    fun showInFocused(section: WorkspaceSection): WorkspaceLayoutState {
        if (secondary == null) {
            return copy(primary = section, focused = PaneSlot.PRIMARY, maximized = null, returnSection = null)
        }
        val slot = activeSlot()
        val other = if (slot == PaneSlot.PRIMARY) secondary else primary
        if (other == section) {
            return swap().copy(maximized = null, returnSection = null)
        }
        return if (slot == PaneSlot.PRIMARY) {
            copy(primary = section, maximized = null, returnSection = null)
        } else {
            copy(secondary = section, maximized = null, returnSection = null)
        }
    }

    /**
     * Открывает два окна, помещая [section] во второе окно (или подбирая пару, если [section] уже в первом).
     */
    fun openSplit(section: WorkspaceSection): WorkspaceLayoutState {
        if (section == primary) {
            val second = if (primary == WorkspaceSection.TABLE) {
                WorkspaceSection.PHOTOS
            } else {
                WorkspaceSection.TABLE
            }
            return copy(
                secondary = second,
                focused = PaneSlot.SECONDARY,
                maximized = null,
                fullscreen = false,
                returnSection = null,
            )
        }
        return copy(
            secondary = section,
            focused = PaneSlot.SECONDARY,
            maximized = null,
            fullscreen = false,
            returnSection = null,
        )
    }

    fun applyPreset(first: WorkspaceSection, second: WorkspaceSection): WorkspaceLayoutState {
        if (first == second) {
            return copy(
                primary = first,
                secondary = null,
                focused = PaneSlot.PRIMARY,
                maximized = null,
                fullscreen = false,
                returnSection = null,
            )
        }
        return copy(
            primary = first,
            secondary = second,
            focused = PaneSlot.PRIMARY,
            maximized = null,
            fullscreen = false,
            returnSection = null,
        )
    }

    fun closeSecondary(): WorkspaceLayoutState =
        copy(
            secondary = null,
            focused = PaneSlot.PRIMARY,
            maximized = null,
            returnSection = null,
        )

    fun closeSlot(slot: PaneSlot): WorkspaceLayoutState {
        if (secondary == null) {
            return copy(maximized = null)
        }
        return if (slot == PaneSlot.PRIMARY) {
            copy(
                primary = secondary,
                secondary = null,
                focused = PaneSlot.PRIMARY,
                maximized = null,
                returnSection = null,
            )
        } else {
            closeSecondary()
        }
    }

    fun swap(): WorkspaceLayoutState {
        val sec = secondary ?: return this
        return copy(
            primary = sec,
            secondary = primary,
            focused = if (focused == PaneSlot.PRIMARY) PaneSlot.SECONDARY else PaneSlot.PRIMARY,
        )
    }

    fun withRatio(ratio: Float): WorkspaceLayoutState {
        val safe = if (ratio.isFinite()) ratio.coerceIn(MIN_SPLIT_RATIO, MAX_SPLIT_RATIO) else splitRatio
        return copy(splitRatio = safe)
    }

    fun focus(slot: PaneSlot): WorkspaceLayoutState {
        val safeSlot = if (secondary == null) PaneSlot.PRIMARY else slot
        return copy(focused = safeSlot)
    }

    fun toggleMaximize(slot: PaneSlot): WorkspaceLayoutState {
        if (secondary == null) return this
        return if (maximized == slot) {
            copy(maximized = null)
        } else {
            copy(maximized = slot, focused = slot)
        }
    }

    fun toggleFullscreen(): WorkspaceLayoutState = copy(fullscreen = !fullscreen)

    /**
     * Переход к просмотру [section] для выбранной строки (из кнопок «Фото» / «Править»).
     */
    fun showForRow(section: WorkspaceSection): WorkspaceLayoutState {
        if (section in visibleSections()) return this

        if (isTwoPaneVisible()) {
            // Заменяем то окно, где нет таблицы, чтобы пользователь продолжал видеть список объектов
            return if (secondary == WorkspaceSection.TABLE && primary != WorkspaceSection.TABLE) {
                copy(primary = section, focused = PaneSlot.PRIMARY, returnSection = null)
            } else {
                copy(secondary = section, focused = PaneSlot.SECONDARY, returnSection = null)
            }
        }

        val current = activeSection()
        val prevReturn = returnSection ?: current
        return when {
            secondary == null -> copy(
                primary = section,
                focused = PaneSlot.PRIMARY,
                returnSection = if (prevReturn != section) prevReturn else null,
            )
            activeSlot() == PaneSlot.SECONDARY -> copy(
                secondary = section,
                returnSection = if (prevReturn != section) prevReturn else null,
            )
            else -> copy(
                primary = section,
                returnSection = if (prevReturn != section) prevReturn else null,
            )
        }
    }

    companion object {
        const val MIN_SPLIT_RATIO = 0.25f
        const val MAX_SPLIT_RATIO = 0.75f
    }
}

/**
 * Кодек сохранения текущей раскладки (PRIMARY|SECONDARY_OR_-|0.50).
 */
object WorkspaceLayoutCodec {

    fun serialize(state: WorkspaceLayoutState): String {
        val sec = state.secondary?.name ?: "-"
        val ratio = String.format(Locale.US, "%.2f", state.splitRatio.coerceIn(WorkspaceLayoutState.MIN_SPLIT_RATIO, WorkspaceLayoutState.MAX_SPLIT_RATIO))
        return "${state.primary.name}|$sec|$ratio"
    }

    fun deserialize(raw: String?): WorkspaceLayoutState? {
        if (raw.isNullOrBlank()) return null
        val parts = raw.trim().split('|')
        if (parts.size != 3) return null
        val primary = WorkspaceSection.entries.firstOrNull { it.name == parts[0] } ?: return null
        val rawSec = parts[1]
        val secondary = if (rawSec == "-") {
            null
        } else {
            WorkspaceSection.entries.firstOrNull { it.name == rawSec } ?: return null
        }
        val cleanSecondary = if (secondary == primary) null else secondary
        val ratio = parts[2].toFloatOrNull()
            ?.takeIf { it.isFinite() }
            ?.coerceIn(WorkspaceLayoutState.MIN_SPLIT_RATIO, WorkspaceLayoutState.MAX_SPLIT_RATIO)
            ?: return null

        return WorkspaceLayoutState(
            primary = primary,
            secondary = cleanSecondary,
            splitRatio = ratio,
        )
    }
}
