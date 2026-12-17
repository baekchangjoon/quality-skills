package demo;
import org.junit.jupiter.api.Disabled;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
class OrderServiceTest {
    @Test
    void tautology() {
        assertTrue(true);                      // E2 block
        assertEquals(total, total);            // E2 block
    }
    @Test
    void swallowed() {
        try {
            service.place(null);
        } catch (Exception e) {
        }                                      // E5 block (multi-line)
    }
    @Test
    void broad() {
        assertThrows(Exception.class, () -> service.place(null));   // E6 block
    }
    @Test
    void suppressed() {
        // unslop:ignore E6 legacy client only declares Exception
        assertThrows(Exception.class, () -> legacy.call());
    }
    @Test
    void suppressedWithoutReason() {
        assertThrows(RuntimeException.class, () -> legacy.call()); // unslop:ignore E6
    }
    @Disabled
    @Test
    void disabled() { }
    @Disabled("flaky on CI, JIRA-123")
    @Test
    void disabledWithReason() { assertEquals(3, service.count()); }
    @Test
    void comments() {
        // assertTrue(true);  <- in a comment, must not match
        /* catch (Exception e) {} */
        String text = "assertTrue(true)";   // inside a string: still code, matches nothing because no call
        verify(repo).save(any(), any());        // W10 warn
        Thread.sleep(100);                      // W13 warn
        System.out.println(text);               // I23 warn
    }
    @Test
    void clean() {
        Order order = service.place(new Request(2, 500));
        assertEquals(1000, order.total());
        assertThrows(IllegalArgumentException.class, () -> service.place(null));
    }
    @Test
    void newNoAssert() {
        service.place(new Request(1, 1));
    }
}
