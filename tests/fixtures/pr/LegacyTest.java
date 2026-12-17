package demo;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class LegacyTest {
    @Test
    void old() {
        assertTrue(true);
        assertEquals(2, 1 + 1);
    }
    @Test
    void oldNoAssert() {
        service.run();
    }
}
