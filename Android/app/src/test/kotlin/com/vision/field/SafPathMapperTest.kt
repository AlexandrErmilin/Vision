package com.vision.field.core.storage

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class SafPathMapperTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun parsesTreeDocIdCorrectly() {
        assertEquals("1234-5678" to "", SafPathMapper.parseTreeDocId("1234-5678:"))
        assertEquals("1234-5678" to "Projects/X", SafPathMapper.parseTreeDocId("1234-5678:/Projects/X/"))
        assertEquals("primary" to "Vision", SafPathMapper.parseTreeDocId("primary:Vision"))
    }

    @Test
    fun mapsFilesUnderVolumeRootAndSubfolderAndRejectsOutside() {
        val sdRoot = tempFolder.newFolder("1234-5678")
        val treeRootDocId = "1234-5678:"

        assertEquals(
            "1234-5678:",
            SafPathMapper.documentIdFor(treeRootDocId, sdRoot, sdRoot),
        )
        assertEquals(
            "1234-5678:Proj/t/t_0001.las",
            SafPathMapper.documentIdFor(treeRootDocId, sdRoot, File(sdRoot, "Proj/t/t_0001.las")),
        )

        val projSubdir = SafPathMapper.treeRootFor(sdRoot, "Projects/X")
        projSubdir.mkdirs()
        val treeSubDocId = "1234-5678:Projects/X"
        assertEquals(
            "1234-5678:Projects/X",
            SafPathMapper.documentIdFor(treeSubDocId, projSubdir, projSubdir),
        )
        assertEquals(
            "1234-5678:Projects/X/photos/t/t_0001.jpg",
            SafPathMapper.documentIdFor(treeSubDocId, projSubdir, File(projSubdir, "photos/t/t_0001.jpg")),
        )

        // Файл вне дерева должен возвращать null
        val outside = tempFolder.newFolder("OtherVolume")
        assertNull(SafPathMapper.documentIdFor(treeRootDocId, sdRoot, File(outside, "a.csv")))
        assertNull(SafPathMapper.documentIdFor(treeSubDocId, projSubdir, File(sdRoot, "Proj/other.csv")))
    }
}
