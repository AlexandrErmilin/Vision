package com.vision.field.data.photo

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.ProjectTableSchema
import com.vision.field.data.gpkg.JdbcGpkgBridge
import com.vision.field.data.project.ProjectPhotoIndex
import com.vision.field.data.project.ProjectRepository
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class CameraPhotoHelperTest {

    @Rule
    @JvmField
    val tempFolder = TemporaryFolder()

    @Test
    fun generatesSequentialVisionPhotoNamesAndUpdatesTableOnCommit() {
        val proj = tempFolder.newFolder("CameraProj")
        File(proj, "b").mkdirs()
        File(proj, "b/b_0003.las").writeBytes(byteArrayOf(1, 2, 3))

        val row = ProjectObjectRow(
            rowId = 1L,
            values = ProjectTableSchema.DEFAULT_COLUMNS.associateWith { "" } + mapOf(
                "FileName" to "b_0003.las",
                "LifeForm" to "Кустарник",
            ),
        )
        var data = ProjectTableData(
            projectDir = proj,
            columns = ProjectTableSchema.DEFAULT_COLUMNS,
            rows = listOf(row),
        )

        val repo = ProjectRepository(JdbcGpkgBridge())

        // 1-й снимок должен получить имя photos/b/b_0003.jpg
        val expected1 = CameraPhotoHelper.computeNextPhotoFile(proj, row, ProjectPhotoIndex(proj))
        assertEquals("photos/b/b_0003.jpg", ProjectPhotoIndex.toRelativePosixPath(proj, expected1))

        val tmp1 = tempFolder.newFile("cam_1.jpg").apply { writeBytes(byteArrayOf(10, 20, 30)) }
        val res1 = CameraPhotoHelper.commitCapturedPhoto(data, rowId = 1L, tempCaptureFile = tmp1, repository = repo)
        assertTrue(res1.message, res1.success)
        assertFalse(tmp1.exists())
        assertTrue(File(proj, "photos/b/b_0003.jpg").isFile)
        data = res1.updatedTableData!!
        assertEquals("photos/b/b_0003.jpg", data.rows.first().photos)

        // 2-й снимок должен получить имя photos/b/b_0003_1.jpg
        val tmp2 = tempFolder.newFile("cam_2.jpg").apply { writeBytes(byteArrayOf(40, 50, 60)) }
        val res2 = CameraPhotoHelper.commitCapturedPhoto(data, rowId = 1L, tempCaptureFile = tmp2, repository = repo)
        assertTrue(res2.message, res2.success)
        assertTrue(File(proj, "photos/b/b_0003_1.jpg").isFile)
        data = res2.updatedTableData!!
        assertEquals("photos/b/b_0003.jpg; photos/b/b_0003_1.jpg", data.rows.first().photos)

        // 3-й снимок должен получить имя photos/b/b_0003_2.jpg
        val expected3 = CameraPhotoHelper.computeNextPhotoFile(proj, data.rows.first(), ProjectPhotoIndex(proj))
        assertEquals("photos/b/b_0003_2.jpg", ProjectPhotoIndex.toRelativePosixPath(proj, expected3))
    }
}
