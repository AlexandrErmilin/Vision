package com.vision.field.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.min

@Immutable
data class VisionTouchMetrics(
    val gloveMode: Boolean,
    val minButtonHeight: Dp,
    val cardPadding: Dp,
    val itemSpacing: Dp,
    val iconSize: Dp,
    val borderWidth: Dp,
)

@Immutable
data class VisionExtraColors(
    val successContainer: Color,
    val onSuccessContainer: Color,
    val warningContainer: Color,
    val onWarningContainer: Color,
    val cardBorder: Color,
    val badgeBg: Color,
    val badgeText: Color,
)

val LocalVisionTouchMetrics = staticCompositionLocalOf {
    VisionTouchMetrics(
        gloveMode = false,
        minButtonHeight = 48.dp,
        cardPadding = 16.dp,
        itemSpacing = 12.dp,
        iconSize = 22.dp,
        borderWidth = 1.dp,
    )
}

val LocalVisionExtraColors = staticCompositionLocalOf {
    VisionExtraColors(
        successContainer = Color(0xFFD8F3DC),
        onSuccessContainer = Color(0xFF081C15),
        warningContainer = Color(0xFFFFF3CD),
        onWarningContainer = Color(0xFF533F03),
        cardBorder = Color(0xFF212529),
        badgeBg = Color(0xFFE9ECEF),
        badgeText = Color(0xFF1B1F23),
    )
}

private val SunlightColorScheme = lightColorScheme(
    primary = Color(0xFF0A58CA),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFDCEBFF),
    onPrimaryContainer = Color(0xFF041E49),
    secondary = Color(0xFF146C43),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFD1F2E0),
    onSecondaryContainer = Color(0xFF052E1B),
    tertiary = Color(0xFF984C0C),
    onTertiary = Color(0xFFFFFFFF),
    background = Color(0xFFFFFFFF),
    onBackground = Color(0xFF0B0D10),
    surface = Color(0xFFF6F8FA),
    onSurface = Color(0xFF0B0D10),
    surfaceVariant = Color(0xFFE9ECEF),
    onSurfaceVariant = Color(0xFF1F2328),
    outline = Color(0xFF212529),
    error = Color(0xFFB00020),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6),
    onErrorContainer = Color(0xFF410002),
)

private val LightColorScheme = lightColorScheme(
    primary = Color(0xFF1971C2),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFE7F5FF),
    onPrimaryContainer = Color(0xFF0B3660),
    secondary = Color(0xFF2B7A4B),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFD8F3DC),
    onSecondaryContainer = Color(0xFF113821),
    tertiary = Color(0xFFD97706),
    onTertiary = Color(0xFFFFFFFF),
    background = Color(0xFFF8F9FA),
    onBackground = Color(0xFF212529),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF212529),
    surfaceVariant = Color(0xFFE9ECEF),
    onSurfaceVariant = Color(0xFF495057),
    outline = Color(0xFFADB5BD),
    error = Color(0xFFC92A2A),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFE3E3),
    onErrorContainer = Color(0xFF5C0C0C),
)

private val DarkColorScheme = darkColorScheme(
    primary = Color(0xFF6EA8FE),
    onPrimary = Color(0xFF062047),
    primaryContainer = Color(0xFF1C3863),
    onPrimaryContainer = Color(0xFFDCEBFF),
    secondary = Color(0xFF52B788),
    onSecondary = Color(0xFF08291A),
    secondaryContainer = Color(0xFF1B4332),
    onSecondaryContainer = Color(0xFFD8F3DC),
    tertiary = Color(0xFFFFD166),
    onTertiary = Color(0xFF332200),
    background = Color(0xFF131418),
    onBackground = Color(0xFFEDF2F4),
    surface = Color(0xFF1E1F29),
    onSurface = Color(0xFFEDF2F4),
    surfaceVariant = Color(0xFF2B2D42),
    onSurfaceVariant = Color(0xFFBDC6D4),
    outline = Color(0xFF4A4E69),
    error = Color(0xFFFF6B6B),
    onError = Color(0xFF3B0808),
    errorContainer = Color(0xFF5C1515),
    onErrorContainer = Color(0xFFFFDADA),
)

private val VisionTypography = Typography(
    titleLarge = TextStyle(fontSize = 21.sp, fontWeight = FontWeight.Bold, lineHeight = 27.sp),
    titleMedium = TextStyle(fontSize = 17.sp, fontWeight = FontWeight.SemiBold, lineHeight = 23.sp),
    bodyLarge = TextStyle(fontSize = 16.sp, fontWeight = FontWeight.Normal, lineHeight = 22.sp),
    bodyMedium = TextStyle(fontSize = 14.sp, fontWeight = FontWeight.Normal, lineHeight = 20.sp),
    labelLarge = TextStyle(fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp),
)

private val CompactVisionTypography = Typography(
    titleLarge = TextStyle(fontSize = 18.sp, fontWeight = FontWeight.Bold, lineHeight = 24.sp),
    titleMedium = TextStyle(fontSize = 15.sp, fontWeight = FontWeight.SemiBold, lineHeight = 20.sp),
    bodyLarge = TextStyle(fontSize = 14.sp, fontWeight = FontWeight.Normal, lineHeight = 19.sp),
    bodyMedium = TextStyle(fontSize = 13.sp, fontWeight = FontWeight.Normal, lineHeight = 18.sp),
    labelLarge = TextStyle(fontSize = 13.sp, fontWeight = FontWeight.SemiBold, lineHeight = 18.sp),
)

@Composable
fun VisionFieldTheme(
    themeMode: AppThemeMode,
    gloveMode: Boolean,
    content: @Composable () -> Unit,
) {
    val colorScheme = when (themeMode) {
        AppThemeMode.SUNLIGHT -> SunlightColorScheme
        AppThemeMode.LIGHT -> LightColorScheme
        AppThemeMode.DARK -> DarkColorScheme
    }

    val extraColors = when (themeMode) {
        AppThemeMode.SUNLIGHT -> VisionExtraColors(
            successContainer = Color(0xFFC8F0D8),
            onSuccessContainer = Color(0xFF042614),
            warningContainer = Color(0xFFFFEAA7),
            onWarningContainer = Color(0xFF3D2800),
            cardBorder = Color(0xFF212529),
            badgeBg = Color(0xFFE9ECEF),
            badgeText = Color(0xFF0B0D10),
        )
        AppThemeMode.LIGHT -> VisionExtraColors(
            successContainer = Color(0xFFD8F3DC),
            onSuccessContainer = Color(0xFF113821),
            warningContainer = Color(0xFFFFF3BF),
            onWarningContainer = Color(0xFF5C3D00),
            cardBorder = Color(0xFFCED4DA),
            badgeBg = Color(0xFFF1F3F5),
            badgeText = Color(0xFF212529),
        )
        AppThemeMode.DARK -> VisionExtraColors(
            successContainer = Color(0xFF1B4332),
            onSuccessContainer = Color(0xFFB7E4C7),
            warningContainer = Color(0xFF4B370A),
            onWarningContainer = Color(0xFFFFD166),
            cardBorder = Color(0xFF3D405B),
            badgeBg = Color(0xFF2B2D42),
            badgeText = Color(0xFFEDF2F4),
        )
    }

    val config = LocalConfiguration.current
    val isCompactScreen = min(config.screenWidthDp, config.screenHeightDp) < 620

    val touchMetrics = when {
        gloveMode -> VisionTouchMetrics(
            gloveMode = true,
            minButtonHeight = 56.dp,
            cardPadding = 16.dp,
            itemSpacing = 12.dp,
            iconSize = 26.dp,
            borderWidth = if (themeMode == AppThemeMode.SUNLIGHT) 2.dp else 1.dp,
        )
        isCompactScreen -> VisionTouchMetrics(
            gloveMode = false,
            minButtonHeight = 40.dp,
            cardPadding = 10.dp,
            itemSpacing = 8.dp,
            iconSize = 20.dp,
            borderWidth = if (themeMode == AppThemeMode.SUNLIGHT) 2.dp else 1.dp,
        )
        else -> VisionTouchMetrics(
            gloveMode = false,
            minButtonHeight = 48.dp,
            cardPadding = 14.dp,
            itemSpacing = 10.dp,
            iconSize = 22.dp,
            borderWidth = if (themeMode == AppThemeMode.SUNLIGHT) 2.dp else 1.dp,
        )
    }

    val typography = if (isCompactScreen && !gloveMode) CompactVisionTypography else VisionTypography

    CompositionLocalProvider(
        LocalVisionTouchMetrics provides touchMetrics,
        LocalVisionExtraColors provides extraColors,
    ) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = typography,
            content = content,
        )
    }
}
