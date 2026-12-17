package demo;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class LegacyTest {
    @Test
    void old() {
        assertTrue(true);
    }
    @Test
    void oldNoAssert() {
        service.run();
    }
}
