package com.vision.field.core.storage

import java.io.File

/**
 * Чистый сопоставитель путей файловой системы и идентификаторов документов SAF (`DocumentsContract`).
 */
object SafPathMapper {

    /**
     * Разбирает treeDocumentId формата `"1234-5678:Proj/Sub"` в пару `(volumeId, relPath)`.
     * Относительная часть очищается от ведущих и хвостовых слэшей.
     */
    fun parseTreeDocId(treeDocId: String): Pair<String, String> {
        val colonIdx = treeDocId.indexOf(':')
        if (colonIdx < 0) {
            return treeDocId.trim('/') to ""
        }
        val volumeId = treeDocId.substring(0, colonIdx)
        val rel = treeDocId.substring(colonIdx + 1)
            .replace('\\', '/')
            .trim('/')
        return volumeId to rel
    }

    /**
     * Строит корневую папку дерева на диске по корню тома и относительной части [relPath].
     */
    fun treeRootFor(volumeRoot: File, relPath: String): File {
        val cleanRel = relPath.replace('\\', '/').trim('/')
        return if (cleanRel.isEmpty()) volumeRoot else File(volumeRoot, cleanRel)
    }

    /**
     * Преобразует путь [file] внутри [treeRoot] в documentId для данного дерева [treeDocId].
     * Если [file] находится вне [treeRoot], возвращает null.
     */
    fun documentIdFor(treeDocId: String, treeRoot: File, file: File): String? {
        val rootPath = canonicalNormalized(treeRoot).trimEnd('/')
        val filePath = canonicalNormalized(file).trimEnd('/')

        if (filePath == rootPath) {
            return treeDocId
        }
        val prefix = "$rootPath/"
        if (!filePath.startsWith(prefix)) {
            return null
        }
        val rel = filePath.substring(prefix.length).trim('/')
        if (rel.isEmpty()) {
            return treeDocId
        }
        return if (treeDocId.endsWith(":")) {
            "$treeDocId$rel"
        } else {
            "${treeDocId.trimEnd('/')}/$rel"
        }
    }

    internal fun isUnderOrEqual(root: File, candidate: File): Boolean {
        val rootPath = canonicalNormalized(root).trimEnd('/')
        val candPath = canonicalNormalized(candidate).trimEnd('/')
        return candPath == rootPath || candPath.startsWith("$rootPath/")
    }

    internal fun canonicalNormalized(file: File): String {
        val raw = runCatching { file.canonicalPath }.getOrElse { file.absolutePath }
        return raw.replace('\\', '/')
    }
}
