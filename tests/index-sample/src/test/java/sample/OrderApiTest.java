package sample;

import static org.hamcrest.Matchers.anyOf;
import static org.hamcrest.Matchers.is;

import org.junit.jupiter.api.Test;
import sample.support.ApiBase;

/** No REST Assured import: the import filter skips this file. */
class OrderApiTest extends ApiBase {

    @Test
    void createOrderAcceptsTwoCodes() {
        api().post("/orders").then().statusCode(anyOf(is(200), is(201)));
    }

    @Test
    void listOrdersChecksOnlyStatus() {
        api().get("/orders").then().statusCode(200);
    }
}
