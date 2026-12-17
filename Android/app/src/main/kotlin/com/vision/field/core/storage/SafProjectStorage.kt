package com.vision.field.core.storage

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.OutputStream
import java.util.UUID

/**
 * Реализация [ProjectStorage] через Storage Access Framework (`DocumentsContract`)
 * для записи на съёмную SD-карту на Android 7.0–10.
 * Чтение существующих файлов остаётся прямым через java.io.File, а вся запись, переименование,
 * перемещение и удаление выполняются через ContentResolver разрешённого дерева.
 */
class SafProjectStorage(
    context: Context,
    val treeUri: Uri,
    val treeRoot: File,
    private val stagingRoot: File,
) : ProjectStorage {

    private val appContext = context.applicationContext
    private val resolver: ContentResolver = appContext.contentResolver
    private val treeDocId: String = DocumentsContract.getTreeDocumentId(treeUri)

    override val modeLabelRu: String = "Запись на SD-карту по разрешению"

    override fun stagingDir(): File {
        if (!stagingRoot.exists()) {
            stagingRoot.mkdirs()
        }
        return stagingRoot
    }

    override fun checkWritable(targets: List<File?>): String? {
        val hasPersisted = resolver.persistedUriPermissions.any { perm ->
            perm.uri == treeUri && perm.isWritePermission
        }
        val hasSession = ProjectStorageResolver.hasSessionTree(treeUri)
        if (!hasPersisted && !hasSession) {
            return "Нет активного разрешения на запись для выбранной SD-карты. Выдайте разрешение повторно."
        }
        for (target in targets) {
            if (target == null) continue
            if (SafPathMapper.documentIdFor(treeDocId, treeRoot, target) == null) {
                return "Файл «${target.name}» расположен вне разрешённой папки SD-карты."
            }
        }
        return null
    }

    override fun ensureDir(dir: File) {
        if (dir.isDirectory) return
        val parent = dir.parentFile
        if (parent != null && !parent.isDirectory) {
            if (SafPathMapper.documentIdFor(treeDocId, treeRoot, parent) == null) {
                throw IOException("Папка «${parent.absolutePath}» находится вне разрешённой области SD-карты.")
            }
            ensureDir(parent)
        }
        val parentDir = parent ?: throw IOException("Не указана родительская папка для: ${dir.name}")
        val parentUri = uriFor(parentDir)
        val created = DocumentsContract.createDocument(
            resolver,
            parentUri,
            DocumentsContract.Document.MIME_TYPE_DIR,
            dir.name,
        )
        if (created == null || !dir.isDirectory) {
            // Иногда имя уже существовало или система добавила индекс — проверим повторно
            if (!dir.isDirectory) {
                throw IOException("Не удалось создать папку на SD-карте: ${dir.name}")
            }
        }
    }

    override fun writeBytes(target: File, bytes: ByteArray) {
        val uid = shortUid()
        val tmpFile = AtomicFileWriter.createSiblingTempFile(target, uid)
        var tmpUri: Uri? = null
        try {
            tmpUri = createFileDoc(tmpFile)
            writeStream(tmpUri) { out -> out.write(bytes) }

            if (target.exists()) {
                DocumentsContract.deleteDocument(resolver, uriFor(target))
            }
            val renamed = DocumentsContract.renameDocument(resolver, tmpUri, target.name)
            if (renamed == null && !target.isFile) {
                throw IOException("Не удалось переименовать временный файл на SD-карте в «${target.name}».")
            }
            if (!target.isFile) {
                throw IOException("Файл на SD-карте не появился после записи: ${target.name}")
            }
        } catch (ex: Exception) {
            cleanupTempDoc(tmpFile, tmpUri)
            if (ex is IOException) throw ex
            throw IOException("Ошибка записи на SD-карту («${target.name}»): ${ex.message}", ex)
        }
    }

    override fun publishFile(localSource: File, target: File, bakSuffix: String?) {
        if (!localSource.exists() || !localSource.isFile) {
            throw IOException("Локальный временный файл не найден: ${localSource.name}")
        }
        val uid = shortUid()
        val tmpFile = AtomicFileWriter.createSiblingTempFile(target, uid)
        var tmpUri: Uri? = null
        try {
            tmpUri = createFileDoc(tmpFile)
            writeStream(tmpUri) { out ->
                FileInputStream(localSource).use { input -> copyStream(input, out) }
            }

            if (target.exists() && bakSuffix != null) {
                val bakFile = AtomicFileWriter.backupFileFor(target, bakSuffix)
                val bakUri = createFileDoc(bakFile)
                writeStream(bakUri) { out ->
                    FileInputStream(target).use { input -> copyStream(input, out) }
                }
            }

            if (target.exists()) {
                DocumentsContract.deleteDocument(resolver, uriFor(target))
            }
            DocumentsContract.renameDocument(resolver, tmpUri, target.name)
            if (!target.isFile) {
                throw IOException("Не удалось обновить файл на SD-карте: ${target.name}")
            }
        } catch (ex: Exception) {
            cleanupTempDoc(tmpFile, tmpUri)
            if (ex is IOException) throw ex
            throw IOException("Ошибка сохранения файла на SD-карту («${target.name}»): ${ex.message}", ex)
        } finally {
            runCatching { localSource.delete() } // локальный временный файл
        }
    }

    override fun copyLocalInto(localSource: File, target: File) {
        if (!localSource.exists() || !localSource.isFile) {
            throw IOException("Исходный файл снимка не найден: ${localSource.name}")
        }
        if (target.exists()) {
            throw IOException("Целевой файл на SD-карте уже существует: ${target.name}")
        }
        val targetUri = createFileDoc(target)
        writeStream(targetUri) { out ->
            FileInputStream(localSource).use { input -> copyStream(input, out) }
        }
        if (!target.isFile) {
            throw IOException("Не удалось записать файл на SD-карту: ${target.name}")
        }
    }

    override fun move(src: File, dst: File) {
        if (!src.exists()) {
            throw IOException("Исходный файл на SD-карте не найден: ${src.name}")
        }
        if (dst.exists()) {
            throw IOException("Целевой файл уже существует: ${dst.absolutePath}")
        }
        val dstParent = dst.parentFile ?: throw IOException("Не указана папка назначения для: ${dst.name}")
        ensureDir(dstParent)

        val srcParent = src.parentFile ?: throw IOException("Не указана исходная папка для: ${src.name}")
        val srcParentCanon = SafPathMapper.canonicalNormalized(srcParent)
        val dstParentCanon = SafPathMapper.canonicalNormalized(dstParent)

        var currentSrcFile = src
        var currentUri = uriFor(src)
        var currentName = src.name

        if (srcParentCanon == dstParentCanon) {
            val renamed = DocumentsContract.renameDocument(resolver, currentUri, dst.name)
            if (renamed == null && !dst.exists()) {
                throw IOException("Не удалось переименовать файл на SD-карте в «${dst.name}».")
            }
            if (!dst.exists()) {
                throw IOException("Файл на SD-карте отсутствует после переименования: ${dst.name}")
            }
            return
        }

        // Если в папке назначения уже есть файл с таким именем, предварительно даём временное имя
        val collisionInDst = File(dstParent, currentName)
        if (collisionInDst.exists()) {
            val tempMoveName = ".mv_${shortUid()}_$currentName"
            val renamedUri = DocumentsContract.renameDocument(resolver, currentUri, tempMoveName)
            if (renamedUri != null) {
                currentUri = renamedUri
                currentName = tempMoveName
                currentSrcFile = File(srcParent, tempMoveName)
            }
        }

        var movedUri: Uri? = runCatching {
            DocumentsContract.moveDocument(resolver, currentUri, uriFor(srcParent), uriFor(dstParent))
        }.getOrNull()

        if (movedUri != null) {
            if (currentName != dst.name) {
                DocumentsContract.renameDocument(resolver, movedUri, dst.name)
            }
        }

        if (!dst.exists()) {
            // Запасной путь через создание копии и удаление исходника
            val fallbackSrc = if (currentSrcFile.exists()) currentSrcFile else src
            val dstUri = createFileDoc(dst)
            writeStream(dstUri) { out ->
                FileInputStream(fallbackSrc).use { input -> copyStream(input, out) }
            }
            val srcUriForDelete = if (fallbackSrc.exists()) uriFor(fallbackSrc) else currentUri
            runCatching { DocumentsContract.deleteDocument(resolver, srcUriForDelete) }
        }

        if (!dst.exists()) {
            throw IOException("Не удалось переместить файл на SD-карту: ${dst.name}")
        }
    }

    override fun delete(file: File): Boolean {
        if (!file.exists()) return true
        return runCatching {
            DocumentsContract.deleteDocument(resolver, uriFor(file))
        }.getOrDefault(false)
    }

    private fun uriFor(file: File): Uri {
        val docId = SafPathMapper.documentIdFor(treeDocId, treeRoot, file)
            ?: throw IOException("Файл вне разрешённой папки SD-карты: ${file.absolutePath}")
        return DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
    }

    private fun createFileDoc(target: File): Uri {
        val parent = target.parentFile ?: throw IOException("Не указана папка для файла: ${target.name}")
        ensureDir(parent)
        if (target.exists()) {
            DocumentsContract.deleteDocument(resolver, uriFor(target))
        }
        val parentUri = uriFor(parent)
        var created = DocumentsContract.createDocument(
            resolver,
            parentUri,
            "application/octet-stream",
            target.name,
        ) ?: throw IOException("Не удалось создать документ на SD-карте: ${target.name}")

        if (!target.exists()) {
            val actualName = queryDisplayName(created)
            if (actualName != null && actualName != target.name) {
                val renamed = DocumentsContract.renameDocument(resolver, created, target.name)
                if (renamed != null) created = renamed
            }
        }
        if (!target.isFile) {
            throw IOException("Система не подтвердила создание файла на SD-карте: ${target.name}")
        }
        return created
    }

    private fun queryDisplayName(uri: Uri): String? {
        return runCatching {
            resolver.query(
                uri,
                arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME),
                null,
                null,
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst() && !cursor.isNull(0)) cursor.getString(0) else null
            }
        }.getOrNull()
    }

    private fun writeStream(uri: Uri, writer: (OutputStream) -> Unit) {
        val pfd = resolver.openFileDescriptor(uri, "rwt")
            ?: throw IOException("Не удалось открыть поток записи SAF для документа.")
        pfd.use { descriptor ->
            FileOutputStream(descriptor.fileDescriptor).use { out ->
                writer(out)
                out.flush()
                runCatching { out.fd.sync() }
            }
        }
    }

    private fun cleanupTempDoc(tmpFile: File, tmpUri: Uri?) {
        runCatching {
            if (tmpFile.exists()) {
                DocumentsContract.deleteDocument(resolver, uriFor(tmpFile))
            } else if (tmpUri != null) {
                DocumentsContract.deleteDocument(resolver, tmpUri)
            }
        }
    }

    private fun copyStream(input: FileInputStream, output: OutputStream) {
        val buf = ByteArray(64 * 1024)
        while (true) {
            val read = input.read(buf)
            if (read <= 0) break
            output.write(buf, 0, read)
        }
    }

    private fun shortUid(): String = UUID.randomUUID().toString().replace("-", "").take(8)
}
