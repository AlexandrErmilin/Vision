package com.vision.field.core.storage

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings
import androidx.core.content.ContextCompat

/**
 * Режим запроса разрешений на прямой доступ к файлам папок проекта
 * в зависимости от версии Android (API 24–29 и API 30–35).
 */
enum class StorageAccessMode {
    LEGACY_RUNTIME_PERMISSIONS,
    MANAGE_ALL_FILES,
}

object StoragePermissionManager {

    /**
     * Выбирает стратегию доступа к хранилищу для заданного уровня API.
     */
    fun selectAccessMode(sdkInt: Int = Build.VERSION.SDK_INT): StorageAccessMode {
        return if (sdkInt >= Build.VERSION_CODES.R) {
            StorageAccessMode.MANAGE_ALL_FILES
        } else {
            StorageAccessMode.LEGACY_RUNTIME_PERMISSIONS
        }
    }

    /**
     * Возвращает список runtime-разрешений, которые нужно запросить на Android 7–10.
     */
    fun requiredRuntimePermissions(sdkInt: Int = Build.VERSION.SDK_INT): Array<String> {
        return if (sdkInt >= Build.VERSION_CODES.R) {
            emptyArray()
        } else {
            arrayOf(
                Manifest.permission.READ_EXTERNAL_STORAGE,
                Manifest.permission.WRITE_EXTERNAL_STORAGE,
            )
        }
    }

    /**
     * Проверяет, выдан ли приложению полный доступ к файлам проекта на накопителе.
     */
    fun hasAllFilesAccess(context: Context): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Environment.isExternalStorageManager()
        } else {
            requiredRuntimePermissions(Build.VERSION.SDK_INT).all { perm ->
                ContextCompat.checkSelfPermission(context, perm) == PackageManager.PERMISSION_GRANTED
            }
        }
    }

    /**
     * Формирует Intent для открытия системного экрана разрешения
     * «Доступ ко всем файлам» (Android 11+) с запасным переходом в настройки приложения.
     */
    fun buildManageAllFilesIntent(context: Context): Intent {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val pkgIntent = Intent(
                Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                Uri.parse("package:${context.packageName}"),
            )
            if (pkgIntent.resolveActivity(context.packageManager) != null) {
                return pkgIntent
            }
            val generalIntent = Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)
            if (generalIntent.resolveActivity(context.packageManager) != null) {
                return generalIntent
            }
        }
        return buildFallbackAppDetailsIntent(context)
    }

    fun buildFallbackAppDetailsIntent(context: Context): Intent {
        return Intent(
            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
            Uri.parse("package:${context.packageName}"),
        )
    }
}
