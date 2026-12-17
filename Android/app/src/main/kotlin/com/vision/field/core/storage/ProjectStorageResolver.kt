package com.vision.field.core.storage

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import java.io.File
import java.util.UUID

sealed class ProjectWriteAccess {
    abstract val labelRu: String

    data class Ready(val storage: ProjectStorage) : ProjectWriteAccess() {
        override val labelRu: String get() = storage.modeLabelRu
    }

    data class NeedsSdCardGrant(val volumeRoot: File?) : ProjectWriteAccess() {
        override val labelRu: String = "Нет разрешения на запись на SD-карту"
    }
}

/**
 * Определяет способ записи в папку проекта:
 * - прямая запись во внутреннюю память или на Android 11+ (MANAGE_EXTERNAL_STORAGE);
 * - запись через SAF (DocumentsContract) на съёмную SD-карту на Android 7–10.
 */
object ProjectStorageResolver {

    private const val EXTERNAL_STORAGE_AUTHORITY = "com.android.externalstorage.documents"

    private val sessionGrantedTrees = mutableListOf<Uri>()

    @Synchronized
    fun hasSessionTree(uri: Uri): Boolean = sessionGrantedTrees.contains(uri)

    @Synchronized
    private fun addSessionTree(uri: Uri) {
        if (!sessionGrantedTrees.contains(uri)) {
            sessionGrantedTrees.add(uri)
        }
    }

    fun resolve(context: Context, projectDir: File): ProjectWriteAccess {
        val appContext = context.applicationContext
        val stagingRoot = File(appContext.cacheDir, "staging")

        // 1. Android 11+ с полным доступом ко всем файлам
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R && Environment.isExternalStorageManager()) {
            return ProjectWriteAccess.Ready(DirectProjectStorage(stagingRoot))
        }

        // 2. Проект внутри основной внутренней памяти
        @Suppress("DEPRECATION")
        val primaryRoot = Environment.getExternalStorageDirectory()
        if (primaryRoot != null && SafPathMapper.isUnderOrEqual(primaryRoot, projectDir)) {
            return ProjectWriteAccess.Ready(DirectProjectStorage(stagingRoot))
        }

        // 3. Поиск активного SAF-дерева (постоянного или выданного в текущем сеансе)
        val candidateUris = LinkedHashSet<Uri>()
        appContext.contentResolver.persistedUriPermissions
            .filter { it.isWritePermission && it.uri.authority == EXTERNAL_STORAGE_AUTHORITY }
            .forEach { candidateUris.add(it.uri) }
        synchronized(this) {
            sessionGrantedTrees
                .filter { it.authority == EXTERNAL_STORAGE_AUTHORITY }
                .forEach { candidateUris.add(it) }
        }

        val roots = StorageVolumeLocator.listStorageRoots(appContext)
        for (treeUri in candidateUris) {
            val treeRoot = resolveTreeRoot(treeUri, primaryRoot, roots) ?: continue
            if (SafPathMapper.isUnderOrEqual(treeRoot, projectDir)) {
                return ProjectWriteAccess.Ready(
                    SafProjectStorage(
                        context = appContext,
                        treeUri = treeUri,
                        treeRoot = treeRoot,
                        stagingRoot = stagingRoot,
                    )
                )
            }
        }

        // 4. Пробная прямая запись (если устройство/прошивка разрешает прямую запись)
        val probeOk = runCatching {
            val uid = UUID.randomUUID().toString().replace("-", "").take(6)
            val probe = File(projectDir, ".vision_probe_$uid.tmp")
            val created = probe.createNewFile()
            if (created) probe.delete()
            created
        }.getOrDefault(false)
        if (probeOk) {
            return ProjectWriteAccess.Ready(DirectProjectStorage(stagingRoot))
        }

        // 5. Требуется системное разрешение пользователя для съёмной SD-карты
        val matchedVolumeRoot = roots
            .firstOrNull { root -> SafPathMapper.isUnderOrEqual(File(root.path), projectDir) }
            ?.let { File(it.path) }
            ?: inferVolumeRootFromPath(projectDir)

        return ProjectWriteAccess.NeedsSdCardGrant(matchedVolumeRoot)
    }

    fun buildSdCardGrantIntent(context: Context, projectDir: File): Intent {
        val appContext = context.applicationContext
        val sm = appContext.getSystemService(Context.STORAGE_SERVICE) as? StorageManager

        // Android 7.0–9: однокасательный запрос доступа к тому
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q && sm != null) {
            @Suppress("DEPRECATION")
            val accessIntent = runCatching {
                sm.getStorageVolume(projectDir)?.createAccessIntent(null)
            }.getOrNull()
            if (accessIntent != null) {
                return accessIntent
            }
        }

        val treeIntent = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
            addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or
                    Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PREFIX_URI_PERMISSION
            )
            putExtra("android.content.extra.SHOW_ADVANCED", true)
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val volId = inferVolumeId(appContext, projectDir)
            if (!volId.isNullOrBlank()) {
                val initialUri = DocumentsContract.buildDocumentUri(EXTERNAL_STORAGE_AUTHORITY, "$volId:")
                treeIntent.putExtra(DocumentsContract.EXTRA_INITIAL_URI, initialUri)
            }
        }
        return treeIntent
    }

    fun onGrantResult(context: Context, uri: Uri, projectDir: File): ProjectWriteAccess {
        val appContext = context.applicationContext
        runCatching {
            appContext.contentResolver.takePersistableUriPermission(
                uri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
            )
        }
        addSessionTree(uri)
        return resolve(appContext, projectDir)
    }

    private fun resolveTreeRoot(
        treeUri: Uri,
        primaryRoot: File?,
        roots: List<com.vision.field.core.model.StorageRootInfo>,
    ): File? {
        val treeDocId = runCatching { DocumentsContract.getTreeDocumentId(treeUri) }.getOrNull() ?: return null
        val (volId, relPath) = SafPathMapper.parseTreeDocId(treeDocId)
        val volumeRoot = when {
            volId.equals("primary", ignoreCase = true) -> primaryRoot
            File("/storage/$volId").isDirectory -> File("/storage/$volId")
            else -> roots.firstOrNull { File(it.path).name.equals(volId, ignoreCase = true) }
                ?.let { File(it.path) }
        } ?: return null

        return SafPathMapper.treeRootFor(volumeRoot, relPath)
    }

    private fun inferVolumeId(context: Context, projectDir: File): String? {
        val roots = StorageVolumeLocator.listStorageRoots(context)
        val matchingRoot = roots.firstOrNull { root ->
            SafPathMapper.isUnderOrEqual(File(root.path), projectDir)
        }
        if (matchingRoot != null) {
            return if (!matchingRoot.isRemovable) "primary" else File(matchingRoot.path).name
        }
        return inferVolumeRootFromPath(projectDir)?.name
    }

    private fun inferVolumeRootFromPath(projectDir: File): File? {
        val norm = SafPathMapper.canonicalNormalized(projectDir)
        if (!norm.startsWith("/storage/")) return null
        val rest = norm.removePrefix("/storage/")
        val seg = rest.substringBefore('/').trim()
        if (seg.isEmpty() || seg.equals("emulated", ignoreCase = true)) return null
        val cand = File("/storage/$seg")
        return if (cand.isDirectory) cand else null
    }
}
