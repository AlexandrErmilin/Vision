package com.vision.field.core.storage

import android.Manifest
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class StoragePermissionManagerTest {

    @Test
    fun selectsLegacyPermissionsForAndroid7To10() {
        for (sdk in 24..29) {
            assertEquals(
                "Expected legacy mode for API $sdk",
                StorageAccessMode.LEGACY_RUNTIME_PERMISSIONS,
                StoragePermissionManager.selectAccessMode(sdk),
            )
            assertArrayEquals(
                arrayOf(
                    Manifest.permission.READ_EXTERNAL_STORAGE,
                    Manifest.permission.WRITE_EXTERNAL_STORAGE,
                ),
                StoragePermissionManager.requiredRuntimePermissions(sdk),
            )
        }
    }

    @Test
    fun selectsManageAllFilesForAndroid11AndHigher() {
        for (sdk in 30..35) {
            assertEquals(
                "Expected MANAGE_ALL_FILES for API $sdk",
                StorageAccessMode.MANAGE_ALL_FILES,
                StoragePermissionManager.selectAccessMode(sdk),
            )
            assertEquals(0, StoragePermissionManager.requiredRuntimePermissions(sdk).size)
        }
    }
}
