# Правила R8 / ProGuard для Vision Полевой
-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod
-keep class com.vision.field.core.model.** { *; }
-keep class org.locationtech.proj4j.** { *; }
-dontwarn org.locationtech.proj4j.**
