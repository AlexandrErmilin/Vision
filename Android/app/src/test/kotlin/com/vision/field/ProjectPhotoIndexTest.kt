package com.vision.field.data.project

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.VisionObjectClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ProjectPhotoIndexTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun resolvesPhotosByColumnAndFallbackAndAllFiveMaskPaths() {
        val proj = tempFolder.newFolder("proj")
        File(proj, "t").mkdirs()
        File(proj, "b").mkdirs()
        File(proj, "photos/t").mkdirs()
        File(proj, "photos/b").mkdirs()
        File(proj, "photos/mask/t").mkdirs()
        File(proj, "photos/mask/b").mkdirs()

        val lasT1 = File(proj, "t/t_0001.las").apply { writeBytes(byteArrayOf(1, 2, 3)) }
        val p1 = File(proj, "photos/t/t_0001_1.jpg").apply { writeBytes(byteArrayOf(4)) }
        val p2 = File(proj, "photos/t/t_0001_2.jpg").apply { writeBytes(byteArrayOf(5)) }
        val p3 = File(proj, "photos/t/t_0002.jpg").apply { writeBytes(byteArrayOf(6)) }
        val p4 = File(proj, "photos/t/t_0003.jpg").apply { writeBytes(byteArrayOf(7)) }
        val p5 = File(proj, "photos/b/b_0001.jpg").apply { writeBytes(byteArrayOf(8)) }
        val p6 = File(proj, "photos/b/b_0002.jpg").apply { writeBytes(byteArrayOf(9)) }

        // Все 5 возможных путей масок по правилам настольного Vision
        val m1 = File(proj, "photos/mask/t/t_0001_1_mask.png").apply { writeBytes(byteArrayOf(10)) } // 1) mask/<cls>/<stem>_mask.png
        val m2 = File(proj, "photos/mask/t/t_0002.png").apply { writeBytes(byteArrayOf(11)) }        // 2) mask/<cls>/<stem>.png
        val m3 = File(proj, "photos/mask/t_0003_mask.jpg").apply { writeBytes(byteArrayOf(12)) }     // 3) mask/<stem>_mask.jpg
        val m4 = File(proj, "photos/mask/b_0001.jpeg").apply { writeBytes(byteArrayOf(13)) }         // 4) mask/<stem>.jpeg
        val m5 = File(proj, "photos/b/b_0002_mask.png").apply { writeBytes(byteArrayOf(14)) }      // 5) <photoDir>/<stem>_mask.png

        val index = ProjectPhotoIndex(proj)

        val rowT1WithCol = ProjectObjectRow(
            rowId = 1,
            values = mapOf(
                "FileName" to "t_0001.las",
                "LifeForm" to "Дерево",
                "photos" to "photos/t/t_0001_2.jpg; photos/t/t_0001_1.jpg",
            ),
        )
        assertEquals(lasT1.canonicalPath, index.getLasPathForRow(rowT1WithCol)?.canonicalPath)
        assertEquals(VisionObjectClass.TREE, index.getClassOfRow(rowT1WithCol))
        // Абсолютный приоритет порядка из столбца photos
        val resolvedT1 = index.getPhotosForRow(rowT1WithCol)
        assertEquals(listOf("t_0001_2.jpg", "t_0001_1.jpg"), resolvedT1.map { it.name })

        // Поиск фото по индексу, если столбец photos пуст
        val rowT2NoCol = ProjectObjectRow(rowId = 2, values = mapOf("FileName" to "t_0002.las"))
        assertEquals(listOf("t_0002.jpg"), index.getPhotosForRow(rowT2NoCol).map { it.name })

        // Проверяем все 5 вариантов масок и отсутствие ложного совпадения
        assertEquals(m1.canonicalPath, index.findMaskForPhoto(p1)?.canonicalPath)
        assertNull(index.findMaskForPhoto(p2))
        assertEquals(m2.canonicalPath, index.findMaskForPhoto(p3)?.canonicalPath)
        assertEquals(m3.canonicalPath, index.findMaskForPhoto(p4)?.canonicalPath)
        assertEquals(m4.canonicalPath, index.findMaskForPhoto(p5)?.canonicalPath)
        assertEquals(m5.canonicalPath, index.findMaskForPhoto(p6)?.canonicalPath)
        assertNotNull(index.cameraMetaFile ?: Unit) // compile sanity check
    }
}
