package com.vision.field.core.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WorkspaceLayoutTest {

    @Test
    fun showInFocusedSwapsWhenSectionIsInOtherPane() {
        val initial = WorkspaceLayoutState(
            primary = WorkspaceSection.TABLE,
            secondary = WorkspaceSection.PHOTOS,
            focused = PaneSlot.PRIMARY,
        )
        val after = initial.showInFocused(WorkspaceSection.PHOTOS)
        assertEquals(WorkspaceSection.PHOTOS, after.primary)
        assertEquals(WorkspaceSection.TABLE, after.secondary)
        assertEquals(PaneSlot.SECONDARY, after.focused)

        val replacePrimary = after.showInFocused(WorkspaceSection.CARD)
        assertEquals(WorkspaceSection.PHOTOS, replacePrimary.primary)
        assertEquals(WorkspaceSection.CARD, replacePrimary.secondary)
    }

    @Test
    fun openSplitPicksComplementaryPaneWhenSameAsPrimary() {
        val fromTable = WorkspaceLayoutState(primary = WorkspaceSection.TABLE).openSplit(WorkspaceSection.TABLE)
        assertEquals(WorkspaceSection.TABLE, fromTable.primary)
        assertEquals(WorkspaceSection.PHOTOS, fromTable.secondary)

        val fromMap = WorkspaceLayoutState(primary = WorkspaceSection.MAP).openSplit(WorkspaceSection.MAP)
        assertEquals(WorkspaceSection.MAP, fromMap.primary)
        assertEquals(WorkspaceSection.TABLE, fromMap.secondary)

        val mapAndPhoto = WorkspaceLayoutState(primary = WorkspaceSection.MAP).openSplit(WorkspaceSection.PHOTOS)
        assertEquals(WorkspaceSection.MAP, mapAndPhoto.primary)
        assertEquals(WorkspaceSection.PHOTOS, mapAndPhoto.secondary)
    }

    @Test
    fun closeSlotPromotesSecondaryWhenPrimaryClosedAndClampsRatio() {
        val state = WorkspaceLayoutState(
            primary = WorkspaceSection.TABLE,
            secondary = WorkspaceSection.MAP,
            splitRatio = 0.5f,
        )
        assertEquals(0.25f, state.withRatio(0.05f).splitRatio, 1e-6f)
        assertEquals(0.75f, state.withRatio(0.95f).splitRatio, 1e-6f)
        assertEquals(0.5f, state.withRatio(Float.NaN).splitRatio, 1e-6f)

        val closedPrimary = state.closeSlot(PaneSlot.PRIMARY)
        assertEquals(WorkspaceSection.MAP, closedPrimary.primary)
        assertNull(closedPrimary.secondary)
        assertEquals(PaneSlot.PRIMARY, closedPrimary.focused)

        val closedSecondary = state.closeSlot(PaneSlot.SECONDARY)
        assertEquals(WorkspaceSection.TABLE, closedSecondary.primary)
        assertNull(closedSecondary.secondary)
    }

    @Test
    fun showForRowTargetsNonTablePaneOrSavesReturnSection() {
        // Два окна: Таблица + Карта -> показать фото должно заменить Карту
        val twoPane = WorkspaceLayoutState(
            primary = WorkspaceSection.TABLE,
            secondary = WorkspaceSection.MAP,
            focused = PaneSlot.PRIMARY,
        )
        val afterPhoto = twoPane.showForRow(WorkspaceSection.PHOTOS)
        assertEquals(WorkspaceSection.TABLE, afterPhoto.primary)
        assertEquals(WorkspaceSection.PHOTOS, afterPhoto.secondary)
        assertNull(afterPhoto.returnSection)

        // Два окна с перевёрнутым порядком: Карта + Таблица -> показать карточку должно заменить Карту (PRIMARY)
        val reversed = WorkspaceLayoutState(
            primary = WorkspaceSection.MAP,
            secondary = WorkspaceSection.TABLE,
            focused = PaneSlot.SECONDARY,
        )
        val afterCard = reversed.showForRow(WorkspaceSection.CARD)
        assertEquals(WorkspaceSection.CARD, afterCard.primary)
        assertEquals(WorkspaceSection.TABLE, afterCard.secondary)

        // Одно окно (Таблица) -> переходит на Карточку и запоминает returnSection = TABLE
        val single = WorkspaceLayoutState(primary = WorkspaceSection.TABLE)
        val singleCard = single.showForRow(WorkspaceSection.CARD)
        assertEquals(WorkspaceSection.CARD, singleCard.primary)
        assertEquals(WorkspaceSection.TABLE, singleCard.returnSection)
    }

    @Test
    fun codecRoundTripAndRejectsCorruptStrings() {
        val state = WorkspaceLayoutState(
            primary = WorkspaceSection.MAP,
            secondary = WorkspaceSection.TABLE,
            splitRatio = 0.37f,
            maximized = PaneSlot.PRIMARY,
            fullscreen = true,
            returnSection = WorkspaceSection.OVERVIEW,
        )
        val encoded = WorkspaceLayoutCodec.serialize(state)
        assertEquals("MAP|TABLE|0.37", encoded)

        val decoded = WorkspaceLayoutCodec.deserialize(encoded)!!
        assertEquals(WorkspaceSection.MAP, decoded.primary)
        assertEquals(WorkspaceSection.TABLE, decoded.secondary)
        assertEquals(0.37f, decoded.splitRatio, 1e-3f)
        assertNull(decoded.maximized)
        assertTrue(!decoded.fullscreen)
        assertNull(decoded.returnSection)

        assertNull(WorkspaceLayoutCodec.deserialize(null))
        assertNull(WorkspaceLayoutCodec.deserialize(""))
        assertNull(WorkspaceLayoutCodec.deserialize("BROKEN|TABLE|0.50"))
        assertNull(WorkspaceLayoutCodec.deserialize("TABLE|PHOTOS|not_a_float"))
        assertNull(WorkspaceLayoutCodec.deserialize("TABLE|PHOTOS"))
    }
}
