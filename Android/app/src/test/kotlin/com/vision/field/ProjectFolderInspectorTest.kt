package com.vision.field.core.storage

import com.vision.field.core.model.VisionObjectClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ProjectFolderInspectorTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun inspectsFullVisionProjectIgnoringTempAndBackupFiles() {
        val proj = tempFolder.newFolder("Park_Site_01")
        File(proj, "Park_Tree_WGS.csv").writeText("FileName,Species\nt_0001.las,Берёза\n")
        File(proj, "Park_Tree_WGS.csv.bak").writeText("backup")
        File(proj, "Park_Tree_WGS.xlsx").writeText("stub_xlsx")
        File(proj, "~\$Park_Tree_WGS.xlsx").writeText("lock")
        File(proj, "Park_Tree_WGS.gpkg").writeText("stub_gpkg")
        File(proj, "camera_meta.json").writeText("{}")
        File(proj, "dropdown_choices.json").writeText("{}")
        File(proj, "basemaps").mkdirs()

        // Облака точек (.las/.laz + .bak — сами файлы НЕ открываются)
        val dirT = File(proj, "t").apply { mkdirs() }
        File(dirT, "t_0001.las").writeBytes(byteArrayOf(1, 2, 3))
        File(dirT, "t_0001.las.bak").writeBytes(byteArrayOf(1, 2))
        val dirB = File(proj, "b").apply { mkdirs() }
        File(dirB, "b_0001.laz").writeBytes(byteArrayOf(4, 5))

        // Фотографии и готовые маски
        val photosT = File(proj, "photos/t").apply { mkdirs() }
        File(photosT, "t_0001_1.jpg").writeBytes(byteArrayOf(1))
        File(photosT, "t_0001_2.jpg").writeBytes(byteArrayOf(2))
        File(photosT, "t_0001_1_mask.png").writeBytes(byteArrayOf(3)) // суффикс _mask не считается как фото

        val maskT = File(proj, "photos/mask/t").apply { mkdirs() }
        File(maskT, "t_0001_1_mask.png").writeBytes(byteArrayOf(7))
        File(maskT, "t_0001_2_mask.png").writeBytes(byteArrayOf(8))

        val summary = ProjectFolderInspector.inspect(proj)

        assertTrue(summary.isVisionProject)
        assertEquals(listOf("Park_Tree_WGS.csv"), summary.csvFileNames)
        assertEquals(listOf("Park_Tree_WGS.xlsx"), summary.xlsxFileNames)
        assertEquals(listOf("Park_Tree_WGS.gpkg"), summary.gpkgFileNames)
        assertEquals("Park_Tree_WGS.csv", summary.preferredTableFileName)
        assertTrue(summary.hasPhotosDir)
        assertEquals(2, summary.photoCount)
        assertTrue(summary.hasMaskDir)
        assertEquals(3, summary.maskCount)
        assertEquals(1, summary.cloudCountsByClass[VisionObjectClass.TREE])
        assertEquals(1, summary.cloudCountsByClass[VisionObjectClass.BUSH])
        assertEquals(2, summary.totalCloudCount)
        assertTrue(summary.hasCameraMeta)
        assertTrue(summary.hasDropdownChoices)
        assertTrue(summary.hasBasemapsDir)
    }

    @Test
    fun ordersVisionSubfoldersBeforeOrdinaryFolders() {
        val root = tempFolder.newFolder("FieldRoot")
        File(root, "Z_EmptyFolder").mkdirs()
        val aProj = File(root, "B_EmptyDocs").apply { mkdirs() }
        File(aProj, "notes.txt").writeText("readme")
        val vProj = File(root, "A_ForestPlot").apply { mkdirs() }
        File(vProj, "Forest_Tree_WGS.csv").writeText("FileName\n")

        val list = ProjectFolderInspector.listSubfolders(root)
        assertEquals(3, list.size)
        assertEquals("A_ForestPlot", list[0].name)
        assertTrue(list[0].isVisionProject)
        assertFalse(list[1].isVisionProject)
        assertFalse(list[2].isVisionProject)
    }
}
