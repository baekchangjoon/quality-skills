package sample;

import org.junit.jupiter.api.Test;
import sample.support.ApiBase;

/** Checks bodies through helpers, so ra-status-only should stay quiet once helpers are known. */
class PaymentApiTest extends ApiBase {

    @Test
    void orderIsReturned() {
        var response = api().get("/orders/A-1");
        response.then().statusCode(200);
        assertOrder(response, "A-1");
    }

    @Test
    void paidOrderIsReturned() {
        var response = api().get("/orders/A-2");
        response.then().statusCode(200);
        this.assertPaidOrder(response, "A-2");
    }

    @Test
    void unknownOrderIsRejected() {
        expectError(api().get("/orders/none").then().statusCode(404), "NOT_FOUND");
    }
}
