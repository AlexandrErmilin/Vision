package com.vision.field.core.storage

import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.RandomAccessFile

/**
 * Надёжные атомарные операции записи файлов на базе java.io.File (совместимы с Android 7.0+ / API 24).
 */
object AtomicFileWriter {

    fun createSiblingTempFile(target: File, uid: String): File {
        val parent = target.parentFile
        if (parent != null && !parent.exists()) {
            parent.mkdirs()
        }
        val dotIdx = target.name.lastIndexOf('.')
        val stem = if (dotIdx > 0) target.name.substring(0, dotIdx) else target.name
        val ext = if (dotIdx > 0) target.name.substring(dotIdx) else ""
        return File(parent, ".$stem.tmp_$uid$ext")
    }

    fun backupFileFor(target: File, bakSuffix: String): File {
        val dotIdx = target.name.lastIndexOf('.')
        val stem = if (dotIdx > 0) target.name.substring(0, dotIdx) else target.name
        val suffix = if (bakSuffix.startsWith(".")) bakSuffix else ".$bakSuffix"
        return File(target.parentFile, "$stem$suffix")
    }

    /**
     * Проверяет, что существующие целевые файлы открываются на чтение/запись и не заблокированы.
     */
    fun checkPathsWritable(targets: List<File?>): String? {
        for (target in targets) {
            if (target == null) continue
            if (target.exists() && target.isFile) {
                try {
                    RandomAccessFile(target, "rw").use { }
                } catch (_: Exception) {
                    return "Файл '${target.name}' заблокирован другой программой или недоступен для записи."
                }
            } else {
                val parent = target.parentFile
                if (parent != null && !parent.exists() && !parent.mkdirs()) {
                    return "Не удалось создать папку для сохранения '${target.name}'."
                }
            }
        }
        return null
    }

    fun copyFileExact(src: File, dst: File) {
        src.parentFile?.let { if (!it.exists()) it.mkdirs() }
        dst.parentFile?.let { if (!it.exists()) it.mkdirs() }
        FileInputStream(src).use { input ->
            FileOutputStream(dst).use { output ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    output.write(buf, 0, read)
                }
                output.fd.sync()
            }
        }
    }

    /**
     * Создаёт резервную копию существующего файла (.csv.bak / .xlsx.bak / .gpkg.bak)
     * и атомарно заменяет его временным файлом.
     */
    fun atomicReplaceWithBackup(srcTmp: File, dst: File, bakSuffix: String) {
        if (!srcTmp.exists()) {
            throw IOException("Временный файл для сохранения не найден: ${srcTmp.name}")
        }
        val bakFile = backupFileFor(dst, bakSuffix)
        if (dst.exists()) {
            copyFileExact(dst, bakFile)
        }
        if (srcTmp.renameTo(dst)) {
            return
        }
        // На Windows или некоторых картах памяти renameTo поверх существующего dst требует предварительного удаления
        if (dst.exists() && !dst.delete()) {
            throw IOException("Не удалось заменить файл '${dst.name}' на диске")
        }
        if (!srcTmp.renameTo(dst)) {
            // Последняя попытка через прямое копирование + восстановление из .bak при сбое
            try {
                copyFileExact(srcTmp, dst)
                srcTmp.delete()
            } catch (ex: Exception) {
                if (bakFile.exists() && !dst.exists()) {
                    runCatching { copyFileExact(bakFile, dst) }
                }
                throw IOException("Ошибка подмены файла '${dst.name}': ${ex.message}", ex)
            }
        }
    }

    /**
     * Перемещает файл в dst (создавая родительскую папку), с резервным копированием и удалением
     * при переносе между разными томами (SD-карта, внутренний накопитель, USB).
     */
    fun moveFileSafe(src: File, dst: File) {
        if (!src.exists()) {
            throw IOException("Исходный файл для перемещения не найден: ${src.name}")
        }
        val srcCanon = runCatching { src.canonicalPath }.getOrElse { src.absolutePath }
        val dstCanon = runCatching { dst.canonicalPath }.getOrElse { dst.absolutePath }
        if (srcCanon == dstCanon) return

        dst.parentFile?.let { if (!it.exists() && !it.mkdirs()) throw IOException("Не удалось создать папку: ${it.absolutePath}") }
        if (dst.exists() && !dst.delete()) {
            throw IOException("Не удалось перезаписать файл назначения: ${dst.name}")
        }
        if (src.renameTo(dst)) return

        copyFileExact(src, dst)
        if (!src.delete()) {
            runCatching { dst.delete() }
            throw IOException("Не удалось удалить исходный файл после копирования: ${src.name}")
        }
    }
}
