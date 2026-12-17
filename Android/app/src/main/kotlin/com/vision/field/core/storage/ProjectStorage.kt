package com.vision.field.core.storage

import java.io.File
import java.io.IOException

/**
 * Единый интерфейс записи и перемещения файлов проекта.
 * Позволяет работать как напрямую через java.io.File (внутренняя память, Android 11+),
 * так и через Storage Access Framework (съёмная SD-карта на Android 7–10).
 */
interface ProjectStorage {
    val modeLabelRu: String

    /**
     * Локальная временная папка (на внутренней памяти или в системном tmp),
     * где формируются промежуточные CSV / XLSX / GeoPackage перед публикацией.
     */
    fun stagingDir(): File

    /**
     * Проверяет доступность целевых файлов для записи. Возвращает null, если всё готово,
     * либо понятное сообщение об ошибке на русском языке.
     */
    fun checkWritable(targets: List<File?>): String?

    /**
     * Гарантирует существование каталога (создаёт всю цепочку родительских папок).
     */
    fun ensureDir(dir: File)

    /**
     * Создаёт или атомарно перезаписывает целевой файл переданным массивом байтов.
     */
    fun writeBytes(target: File, bytes: ByteArray)

    /**
     * Заменяет целевой файл содержимым локального временного файла (из stagingDir).
     * Если [bakSuffix] задан, предварительно создаётся резервная копия (например, `.csv.bak`).
     * После публикации [localSource] удаляется.
     */
    fun publishFile(localSource: File, target: File, bakSuffix: String?)

    /**
     * Импортирует новый локальный файл (например, снимок с камеры) в проект.
     * Целевой файл не должен существовать. [localSource] остаётся на усмотрение вызывающего кода или удаляется им.
     */
    fun copyLocalInto(localSource: File, target: File)

    /**
     * Перемещает файл внутри проекта. Если [dst] уже существует, выбрасывает [IOException].
     */
    fun move(src: File, dst: File)

    /**
     * Удаляет файл или каталог рекурсивно.
     */
    fun delete(file: File): Boolean
}

/**
 * Прямая реализация записи на накопитель через java.io.File и [AtomicFileWriter].
 */
open class DirectProjectStorage(
    private val stagingRoot: File,
) : ProjectStorage {

    override val modeLabelRu: String = "Прямая запись на накопитель"

    override fun stagingDir(): File {
        if (!stagingRoot.exists()) {
            stagingRoot.mkdirs()
        }
        return stagingRoot
    }

    override fun checkWritable(targets: List<File?>): String? =
        AtomicFileWriter.checkPathsWritable(targets)

    override fun ensureDir(dir: File) {
        if (dir.isDirectory) return
        if (!dir.mkdirs() && !dir.isDirectory) {
            throw IOException("Не удалось создать папку: ${dir.absolutePath}")
        }
    }

    override fun writeBytes(target: File, bytes: ByteArray) {
        val parent = target.parentFile
        if (parent != null) ensureDir(parent)
        val uid = java.util.UUID.randomUUID().toString().replace("-", "").take(8)
        val tmp = AtomicFileWriter.createSiblingTempFile(target, uid)
        try {
            tmp.writeBytes(bytes)
            if (tmp.renameTo(target)) return
            if (target.exists() && !target.delete()) {
                throw IOException("Не удалось заменить файл '${target.name}'")
            }
            if (!tmp.renameTo(target)) {
                AtomicFileWriter.copyFileExact(tmp, target)
                tmp.delete() // локальный временный файл
            }
        } catch (ex: Exception) {
            runCatching { tmp.delete() } // локальный временный файл
            if (ex is IOException) throw ex
            throw IOException("Ошибка записи файла '${target.name}': ${ex.message}", ex)
        }
    }

    override fun publishFile(localSource: File, target: File, bakSuffix: String?) {
        if (!localSource.exists() || !localSource.isFile) {
            throw IOException("Локальный временный файл не найден: ${localSource.name}")
        }
        val uid = java.util.UUID.randomUUID().toString().replace("-", "").take(8)
        val tmp = AtomicFileWriter.createSiblingTempFile(target, uid)
        try {
            AtomicFileWriter.copyFileExact(localSource, tmp)
            if (bakSuffix != null) {
                AtomicFileWriter.atomicReplaceWithBackup(tmp, target, bakSuffix)
            } else {
                if (!tmp.renameTo(target)) {
                    if (target.exists() && !target.delete()) {
                        throw IOException("Не удалось заменить файл '${target.name}'")
                    }
                    if (!tmp.renameTo(target)) {
                        AtomicFileWriter.copyFileExact(tmp, target)
                        tmp.delete() // локальный временный файл
                    }
                }
            }
        } catch (ex: Exception) {
            runCatching { tmp.delete() } // локальный временный файл
            if (ex is IOException) throw ex
            throw IOException("Ошибка публикации файла '${target.name}': ${ex.message}", ex)
        } finally {
            runCatching { localSource.delete() } // локальный временный файл
        }
    }

    override fun copyLocalInto(localSource: File, target: File) {
        if (!localSource.exists() || !localSource.isFile) {
            throw IOException("Исходный локальный файл не найден: ${localSource.name}")
        }
        if (target.exists()) {
            throw IOException("Целевой файл уже существует: ${target.name}")
        }
        target.parentFile?.let { ensureDir(it) }
        AtomicFileWriter.copyFileExact(localSource, target)
    }

    override fun move(src: File, dst: File) {
        if (dst.exists()) {
            throw IOException("Целевой файл уже существует: ${dst.absolutePath}")
        }
        AtomicFileWriter.moveFileSafe(src, dst)
    }

    override fun delete(file: File): Boolean {
        if (!file.exists()) return true
        return file.deleteRecursively()
    }

    companion object {
        fun default(): DirectProjectStorage =
            DirectProjectStorage(File(System.getProperty("java.io.tmpdir") ?: ".", "vision_staging"))
    }
}
