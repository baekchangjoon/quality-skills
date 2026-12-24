package api;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;
import static org.hamcrest.Matchers.notNullValue;

import io.restassured.http.ContentType;
import io.restassured.specification.RequestSpecification;
import org.junit.jupiter.api.Disabled;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** Calls a running order service. Set order.base-url. */
class OrderApiIT {

    private static RequestSpecification api() {
        return given().baseUri(System.getProperty("order.base-url", "http://localhost:8080"))
            .contentType(ContentType.JSON);
    }

    private static String body(String item, int quantity, String grade, int points) {
        return String.format("{\"item\":\"%s\",\"quantity\":%d,\"grade\":\"%s\",\"points\":%d}",
            item, quantity, grade, points);
    }

    private static int createOrder() {
        return api().body(body("pen", 3, "BASIC", 0)).post("/api/orders")
            .then().statusCode(201).extract().path("id");
    }

    @Test
    @DisplayName("a created order can be read back")
    void createdOrderCanBeRead() {
        int id = createOrder();
        api().get("/api/orders/{id}", id)
            .then()
            .statusCode(200)
            .body("item", equalTo("pen"))
            .body("quantity", equalTo(3));
    }

    @Test
    @DisplayName("a created order gets an id")
    void createdOrderGetsAnId() {
        api().body(body("pen", 3, "BASIC", 0)).post("/api/orders")
            .then()
            .statusCode(201)
            .body("id", notNullValue());
    }

    @Test
    @DisplayName("changing the note saves it")
    void changeNoteIsSaved() {
        int id = createOrder();
        api().body("{\"note\":\"leave at the door\"}").put("/api/orders/{id}", id)
            .then()
            .statusCode(200)
            .body("note", equalTo("leave at the door"));
        api().get("/api/orders/{id}", id).then().statusCode(200);
    }

    @Test
    @DisplayName("a cancelled order is marked CANCELLED")
    void cancelMarksCancelled() {
        int id = createOrder();
        api().post("/api/orders/{id}/cancel", id).then().statusCode(200);
        api().get("/api/orders/{id}", id).then().body("status", equalTo("CANCELLED"));
    }

    @Test
    @DisplayName("a deleted order is gone")
    void deletedOrderIsGone() {
        int id = createOrder();
        api().delete("/api/orders/{id}", id).then().statusCode(204);
        api().get("/api/orders/{id}", id).then().statusCode(404);
    }

    @ParameterizedTest
    @ValueSource(ints = {0, -1})
    @DisplayName("a quantity below 1 is rejected")
    void quantityBelowOneIsRejected(int quantity) {
        api().body(body("pen", quantity, "BASIC", 0)).post("/api/orders").then().statusCode(422);
    }

    @Test
    @DisplayName("a VIP order with fewer than 500 points is rejected")
    void vipWithFewPointsIsRejected() {
        api().body(body("pen", 101, "VIP", 499)).post("/api/orders").then().statusCode(422);
    }

    @Test
    @DisplayName("a VIP order of more than 500 items is rejected")
    void vipOverFiveHundredItemsIsRejected() {
        api().body(body("pen", 501, "VIP", 500)).post("/api/orders").then().statusCode(422);
    }

    @Test
    @Disabled("waiting for the refund API")
    @DisplayName("a cancelled order cannot be changed")
    void cancelledOrderCannotBeChanged() {
        int id = createOrder();
        api().post("/api/orders/{id}/cancel", id).then().statusCode(200);
        api().body("{\"note\":\"x\"}").put("/api/orders/{id}", id).then().statusCode(409);
    }
}
