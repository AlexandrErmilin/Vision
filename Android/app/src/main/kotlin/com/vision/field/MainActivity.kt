package com.vision.field

import android.Manifest
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vision.field.core.storage.StorageAccessMode
import com.vision.field.core.storage.StoragePermissionManager
import com.vision.field.ui.crs.CrsPickerDialog
import com.vision.field.ui.home.FolderBrowserScreen
import com.vision.field.ui.home.HomeScreen
import com.vision.field.ui.home.HomeViewModel
import com.vision.field.ui.theme.VisionFieldTheme
import com.vision.field.ui.workspace.ProjectShellScreen

class MainActivity : ComponentActivity() {

    private val viewModel: HomeViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        setContent {
            val state by viewModel.uiState.collectAsStateWithLifecycle()

            val runtimePermissionsLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.RequestMultiplePermissions(),
            ) {
                viewModel.refreshEnvironment()
            }

            val takePictureLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.TakePicture(),
            ) { success ->
                viewModel.onCameraCaptureResult(success)
            }

            val sdGrantLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.StartActivityForResult(),
            ) { result ->
                viewModel.onSdCardGrantResult(result.data?.data)
            }

            val locationPermissionsLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.RequestMultiplePermissions(),
            ) { results ->
                val granted = results.values.any { it }
                viewModel.onLocationPermissionResult(granted)
            }

            val overlayFileLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.OpenDocument(),
            ) { uri ->
                if (uri != null) {
                    viewModel.addExternalLocalOverlay(uri)
                }
            }

            // Полноэкранный режим для просмотра фото/карты
            LaunchedEffect(state.layout.fullscreen, state.openedProject != null) {
                val controller = WindowCompat.getInsetsController(window, window.decorView)
                controller.systemBarsBehavior =
                    WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                if (state.openedProject != null && state.layout.fullscreen) {
                    controller.hide(WindowInsetsCompat.Type.systemBars())
                } else {
                    controller.show(WindowInsetsCompat.Type.systemBars())
                }
            }

            // При возврате из системного экрана обновляем разрешения и запускаем датчики навигации
            LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
                viewModel.refreshEnvironment()
                viewModel.startOrientationSensorsIfAllowed()
            }
            LifecycleEventEffect(Lifecycle.Event.ON_PAUSE) {
                viewModel.stopOrientationSensors()
            }

            val requestPermission = {
                if (state.storageAccessMode == StorageAccessMode.MANAGE_ALL_FILES) {
                    startActivity(StoragePermissionManager.buildManageAllFilesIntent(this@MainActivity))
                } else {
                    val perms = StoragePermissionManager.requiredRuntimePermissions()
                    if (perms.isNotEmpty()) {
                        runtimePermissionsLauncher.launch(perms)
                    }
                }
            }

            LaunchedEffect(Unit) {
                viewModel.refreshEnvironment()
            }

            VisionFieldTheme(
                themeMode = state.themeMode,
                gloveMode = state.gloveMode,
            ) {
                when {
                    state.openedProject != null -> {
                        val project = state.openedProject!!
                        ProjectShellScreen(
                            state = state,
                            project = project,
                            viewModel = viewModel,
                            onCapturePhoto = { rowId ->
                                val uri = viewModel.prepareCameraCapture(rowId)
                                if (uri != null) {
                                    runCatching {
                                        takePictureLauncher.launch(uri)
                                    }.onFailure { ex ->
                                        viewModel.onCameraCaptureResult(false)
                                        viewModel.reportError(
                                            "Не удалось открыть приложение камеры: ${ex.message ?: "приложение не найдено"}"
                                        )
                                    }
                                }
                            },
                            onLaunchSdCardGrant = {
                                val intent = viewModel.buildSdCardGrantIntent()
                                if (intent != null) {
                                    runCatching {
                                        sdGrantLauncher.launch(intent)
                                    }.onFailure { ex ->
                                        viewModel.reportError(
                                            "Не удалось открыть окно выдачи доступа к SD-карте: ${ex.message ?: "системная ошибка"}"
                                        )
                                    }
                                }
                            },
                            onRequestLocationPermission = {
                                locationPermissionsLauncher.launch(
                                    arrayOf(
                                        Manifest.permission.ACCESS_FINE_LOCATION,
                                        Manifest.permission.ACCESS_COARSE_LOCATION,
                                    )
                                )
                            },
                            onPickOverlayFile = {
                                runCatching {
                                    overlayFileLauncher.launch(arrayOf("*/*"))
                                }.onFailure { ex ->
                                    viewModel.reportError(
                                        "Не удалось открыть выбор файла подложки: ${ex.message ?: "ошибка"}"
                                    )
                                }
                            },
                        )
                        if (state.isCrsDialogOpen) {
                            CrsPickerDialog(
                                tableData = state.tableData,
                                currentOverrideSpec = state.projectCrsOverrideSpec,
                                onApplyOverride = viewModel::applyProjectCrsOverride,
                                onDismiss = viewModel::closeCrsPicker,
                            )
                        }
                    }
                    state.isBrowserOpen -> {
                        FolderBrowserScreen(
                            state = state,
                            onSelectRoot = viewModel::navigateToDirectory,
                            onNavigateUp = viewModel::navigateUp,
                            onOpenSubfolder = viewModel::navigateToDirectory,
                            onConfirmCurrentFolder = viewModel::openProjectFromPath,
                            onCloseBrowser = viewModel::closeFolderBrowser,
                        )
                    }
                    else -> {
                        HomeScreen(
                            state = state,
                            onRequestStoragePermission = requestPermission,
                            onOpenFolderBrowser = { viewModel.openFolderBrowser() },
                            onOpenRecent = viewModel::openRecentProject,
                            onRemoveRecent = viewModel::removeRecentProject,
                            onCycleTheme = viewModel::cycleThemeMode,
                            onToggleGloveMode = viewModel::toggleGloveMode,
                            onDismissError = viewModel::dismissError,
                        )
                    }
                }
            }
        }
    }
}
