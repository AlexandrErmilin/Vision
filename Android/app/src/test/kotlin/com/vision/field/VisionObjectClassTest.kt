package com.vision.field.core.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VisionObjectClassTest {

    @Test
    fun allEightClassesPresent() {
        assertEquals(8, VisionObjectClass.entries.size)
        assertEquals(
            setOf("t", "b", "a", "g", "f", "m", "h", "v"),
            VisionObjectClass.entries.map { it.code }.toSet(),
        )
    }

    @Test
    fun detectFromFileNameRecognizesStandardAndLegacyNames() {
        assertEquals(VisionObjectClass.TREE, VisionObjectClass.detectFromFileName("t_0001.las"))
        assertEquals(VisionObjectClass.BUSH, VisionObjectClass.detectFromFileName("b_0042.laz"))
        assertEquals(VisionObjectClass.ANTHROPOGEN, VisionObjectClass.detectFromFileName("a_0003.las"))
        assertEquals(VisionObjectClass.LAWN, VisionObjectClass.detectFromFileName("g_0010.las"))
        assertEquals(VisionObjectClass.FLOWERBED, VisionObjectClass.detectFromFileName("f_0011.las"))
        assertEquals(VisionObjectClass.MASSIF, VisionObjectClass.detectFromFileName("m_0012.las"))
        assertEquals(VisionObjectClass.HEDGE, VisionObjectClass.detectFromFileName("h_0013.las"))
        assertEquals(VisionObjectClass.VERTICAL, VisionObjectClass.detectFromFileName("v_0014.las"))
        assertEquals(VisionObjectClass.BUSH, VisionObjectClass.detectFromFileName("bush/object_01.las"))
        assertEquals(VisionObjectClass.TREE, VisionObjectClass.detectFromFileName("trees/item.las"))
    }

    @Test
    fun fromCodeHandlesCaseAndUnknownValues() {
        assertEquals(VisionObjectClass.TREE, VisionObjectClass.fromCode(" T "))
        assertEquals(VisionObjectClass.VERTICAL, VisionObjectClass.fromCode("V"))
        assertNull(VisionObjectClass.fromCode("z"))
        assertNull(VisionObjectClass.fromCode(null))
    }
}
