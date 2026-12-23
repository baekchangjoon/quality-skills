package demo;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

/** Plain JUnit unit test. Does not use REST Assured. */
class PriceCalculatorTest {

    @Test
    void addsTax() {
        assertEquals(110, new PriceCalculator().withTax(100));
    }
}
