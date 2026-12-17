package com.vision.field.data.photo

import com.vision.field.core.model.ProjectObjectRow
import com.vision.field.core.model.ProjectTableData
import com.vision.field.core.model.SaveResult
import com.vision.field.core.storage.DirectProjectStorage
import com.vision.field.core.storage.ProjectStorage
import com.vision.field.data.project.ProjectPhotoIndex
import com.vision.field.data.project.ProjectRepository
import java.io.File
import java.util.Locale

data class CameraCommitResult(
    val success: Boolean,
    val message: String,
    val savedPhotoFile: File? = null,
    val updatedTableData: ProjectTableData? = null,
)

/**
 * Помощник полевой фотосъёмки по правилам именования настольного Vision:
 * - первый снимок объекта -> photos/<class>/<stem>.jpg
 * - второй и последующие  -> photos/<class>/<stem>_<N>.jpg
 * С автоматическим обновлением столбца photos и сохранением CSV / XLSX / GeoPackage.
 */
object CameraPhotoHelper {

    fun computeNextPhotoFile(
        projectDir: File,
        row: ProjectObjectRow,
        index: ProjectPhotoIndex = ProjectPhotoIndex(projectDir),
        extension: String = "jpg",
    ): File {
        val cls = index.getClassOfRow(row)
        val rawStem = File(row.fileName.replace('\\', '/')).nameWithoutExtension
        val stem = rawStem.ifBlank { "${cls.code}_${String.format(Locale.US, "%04d", row.rowId)}" }
        val ext = extension.trimStart('.').lowercase(Locale.ROOT).ifBlank { "jpg" }

        val targetDir = File(projectDir, "photos/${cls.folderName}")
        val existingPhotos = index.getPhotosForRow(row)
        val primary = File(targetDir, "$stem.$ext")

        if (existingPhotos.isEmpty() && !primary.exists()) {
            return primary
        }

        var seq = 1
        while (seq < 10_000) {
            val candidate = File(targetDir, "${stem}_$seq.$ext")
            if (!candidate.exists()) {
                return candidate
            }
            seq++
        }
        return File(targetDir, "${stem}_${System.currentTimeMillis()}.$ext")
    }

    fun commitCapturedPhoto(
        data: ProjectTableData,
        rowId: Long,
        tempCaptureFile: File,
        repository: ProjectRepository,
        storage: ProjectStorage = DirectProjectStorage.default(),
    ): CameraCommitResult {
        val row = data.rows.firstOrNull { it.rowId == rowId }
            ?: return CameraCommitResult(success = false, message = "Объект для привязки снимка не найден.")

        if (!tempCaptureFile.exists() || !tempCaptureFile.isFile || tempCaptureFile.length() <= 0L) {
            runCatching { tempCaptureFile.delete() } // локальный временный файл
            return CameraCommitResult(success = false, message = "Файл снимка пуст или не создан камерой.")
        }

        val dir = data.projectDir
        val index = ProjectPhotoIndex(dir)
        val existingBefore = index.getPhotosForRow(row)
        val targetFile = computeNextPhotoFile(dir, row, index, extension = "jpg")

        storage.checkWritable(listOf(targetFile))?.let { err ->
            return CameraCommitResult(success = false, message = err)
        }

        try {
            storage.copyLocalInto(tempCaptureFile, targetFile)
            runCatching { tempCaptureFile.delete() } // локальный временный файл
        } catch (ex: Exception) {
            return CameraCommitResult(
                success = false,
                message = "Не удалось сохранить снимок в папку проекта: ${ex.message ?: "сбой записи"}",
            )
        }

        val allPhotos = (existingBefore + targetFile).distinctBy { ProjectPhotoIndex.canonicalPath(it) }
        val relPhotosValue = allPhotos.joinToString("; ") { p ->
            ProjectPhotoIndex.toRelativePosixPath(dir, p)
        }
        val nextTable = data.updateRow(rowId, mapOf("photos" to relPhotosValue))
        val saveRes: SaveResult = repository.saveProject(nextTable, storage)
        if (!saveRes.success) {
            return CameraCommitResult(
                success = false,
                message = "Снимок сохранён (${targetFile.name}), но ошибка обновления таблиц: ${saveRes.message}",
                savedPhotoFile = targetFile,
                updatedTableData = nextTable,
            )
        }

        return CameraCommitResult(
            success = true,
            message = "Снимок ${targetFile.name} добавлен к объекту ${row.fileName}.",
            savedPhotoFile = targetFile,
            updatedTableData = saveRes.updatedTableData ?: nextTable,
        )
    }
}
