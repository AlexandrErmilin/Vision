package com.vision.field.core.storage

import com.vision.field.core.model.ProjectFolderSummary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RecentProjectsCodecTest {

    private fun dummySummary(path: String, name: String): ProjectFolderSummary {
        return ProjectFolderSummary(
            folderPath = path,
            folderName = name,
            csvFileNames = listOf("${name}_Tree_WGS.csv"),
            xlsxFileNames = emptyList(),
            gpkgFileNames = listOf("${name}_Tree_WGS.gpkg"),
            preferredTableFileName = "${name}_Tree_WGS.csv",
            hasPhotosDir = true,
            photoCount = 12,
            hasMaskDir = true,
            maskCount = 6,
            cloudCountsByClass = emptyMap(),
            hasCameraMeta = true,
            hasDropdownChoices = false,
            hasBasemapsDir = false,
            isVisionProject = true,
        )
    }

    @Test
    fun upsertsDeduplicatesCapsAndRoundTripsJson() {
        var list = emptyList<com.vision.field.core.model.RecentProjectEntry>()
        for (i in 1..18) {
            list = RecentProjectsCodec.upsert(
                current = list,
                summary = dummySummary("/storage/emulated/0/Proj_$i", "Proj_$i"),
                nowEpochMs = i.toLong() * 1000L,
            )
        }
        assertEquals(RecentProjectsCodec.MAX_RECENT, list.size)
        assertEquals("Proj_18", list.first().folderName)

        // Повторное открытие старого проекта поднимает его вверх без дублирования
        list = RecentProjectsCodec.upsert(
            current = list,
            summary = dummySummary("/storage/emulated/0/Proj_10", "Proj_10"),
            nowEpochMs = 99999L,
        )
        assertEquals(RecentProjectsCodec.MAX_RECENT, list.size)
        assertEquals("Proj_10", list.first().folderName)
        assertEquals(1, list.count { it.folderName == "Proj_10" })

        val raw = RecentProjectsCodec.serialize(list)
        val decoded = RecentProjectsCodec.deserialize(raw)
        assertEquals(list, decoded)

        val afterRemove = RecentProjectsCodec.remove(decoded, "/storage/emulated/0/Proj_10")
        assertTrue(afterRemove.none { it.folderName == "Proj_10" })
    }
}
