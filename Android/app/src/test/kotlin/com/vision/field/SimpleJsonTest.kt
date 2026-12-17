package com.vision.field.core.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SimpleJsonTest {

    @Test
    fun roundTripsRussianTextNestedObjectsArraysAndEscapes() {
        val original = JsonValue.JsonObject(
            linkedMapOf(
                "title" to JsonValue.JsonString("Берёза \"повислая\" \n Строка 2 \\ путь"),
                "count" to JsonValue.JsonNumber(42.0, "42"),
                "ratio" to JsonValue.JsonNumber(3.14159, "3.14159"),
                "active" to JsonValue.JsonBool(true),
                "empty" to JsonValue.JsonNull,
                "items" to JsonValue.JsonArray(
                    listOf(
                        JsonValue.JsonObject(mapOf("las_file" to JsonValue.JsonString("t/t_0001.las"))),
                        JsonValue.JsonObject(mapOf("image_name" to JsonValue.JsonString("t_0001.jpg"))),
                    )
                ),
            )
        )

        val serialized = SimpleJson.stringify(original, indent = 2)
        val parsed = SimpleJson.parse("\uFEFF" + serialized).asObjectOrNull()!!

        assertEquals("Берёза \"повислая\" \n Строка 2 \\ путь", parsed["title"]?.asStringOrNull())
        assertEquals(42L, parsed["count"]?.asLongOrNull())
        assertEquals(3.14159, parsed["ratio"]?.asDoubleOrNull()!!, 1e-6)
        assertEquals(true, parsed["active"]?.asBoolOrNull())
        assertNull(parsed["empty"]?.asStringOrNull())

        val items = parsed["items"]?.asArrayOrNull()!!
        assertEquals(2, items.size)
        assertEquals("t/t_0001.las", items[0].asObjectOrNull()?.get("las_file")?.asStringOrNull())
        assertEquals("t_0001.jpg", items[1].asObjectOrNull()?.get("image_name")?.asStringOrNull())
    }
}
