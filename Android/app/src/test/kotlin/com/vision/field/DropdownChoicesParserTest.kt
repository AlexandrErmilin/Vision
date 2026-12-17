package com.vision.field.data.project

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class DropdownChoicesParserTest {

    @Test
    fun parsesRealAssetsDropdownChoicesFile() {
        val candidates = listOf(
            File("app/src/main/assets/dropdown_choices.json"),
            File("src/main/assets/dropdown_choices.json"),
            File("c:/Vision/Android/app/src/main/assets/dropdown_choices.json"),
        )
        val file = candidates.firstOrNull { it.isFile }
            ?: error("Файл assets/dropdown_choices.json не найден для теста")

        val parsed = DropdownChoicesParser.parse(file.readText(Charsets.UTF_8))
        assertEquals(198, parsed.species.size)
        assertEquals(11, parsed.status.size)
        assertTrue(parsed.lifeForms.isNotEmpty())
        assertTrue(parsed.habitus.isNotEmpty())
        assertTrue(parsed.crownDefects.isNotEmpty())
        assertTrue(parsed.stemDefects.isNotEmpty())
        assertTrue("Хорошее" in parsed.status)
    }
}
