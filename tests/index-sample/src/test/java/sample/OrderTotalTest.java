package sample;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

/** A plain unit test: never a target. */
class OrderTotalTest {

    @Test
    void amountIsKept() {
        assertEquals(500, new Order("A-1", 500).amount());
    }
}
