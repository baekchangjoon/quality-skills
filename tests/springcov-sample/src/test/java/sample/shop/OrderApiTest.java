package sample.shop;

import io.restassured.RestAssured;
import io.restassured.http.ContentType;
import io.restassured.specification.RequestSpecification;
import org.junit.jupiter.api.Test;

import java.util.Map;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.notNullValue;

/** Black-box tests against a running server (sample for the springcov self-test; never executed). */
class OrderApiTest {

    private RequestSpecification json() {
        return given().contentType(ContentType.JSON);
    }

    private Integer createOrder(String sku, int quantity) {
        return json().body(Map.of("sku", sku, "quantity", quantity))
                .when().post("/api/orders")
                .then().statusCode(201)
                .body("id", notNullValue())
                .extract().path("id");
    }

    @Test
    void createAndRead() {
        Integer id = json().body(Map.of("sku", "A-1", "quantity", 2))
                .when().post("/api/orders")
                .then().statusCode(201)
                .body("sku", equalTo("A-1"))
                .extract().path("id");
        given().when().get("/api/orders/{id}", id)
                .then().statusCode(200)
                .body("quantity", equalTo(2))
                .body("status", equalTo("NEW"));
    }

    @Test
    void quantityOverLimitIsRejectedWithItsCode() {
        json().body(Map.of("sku", "A-1", "quantity", 101))
                .when().post("/api/orders")
                .then().statusCode(422)
                .body("code", equalTo("QTY_LIMIT"));
    }

    @Test
    void badCouponIsRejected() {
        json().body(Map.of("sku", "A-1", "quantity", 1, "coupon", "X9"))
                .when().post("/api/orders")
                .then().statusCode(422);
    }

    @Test
    void blankSkuIsInvalid() {
        json().body(Map.of("sku", "", "quantity", 1))
                .when().post("/api/orders")
                .then().statusCode(400)
                .body("errors.field", hasItem("sku"));
    }

    @Test
    void missingOrderIs404() {
        given().when().get("/api/orders/999999").then().statusCode(404);
    }

    @Test
    void cancelNeedsConfirm() {
        Integer id = createOrder("B-2", 1);
        given().when().put("/api/orders/" + id + "/cancel").then().statusCode(400);
    }

    @Test
    void cancelIsVisibleOnRead() {
        Integer id = createOrder("B-3", 1);
        given().queryParam("confirm", true).when().put("/api/orders/{id}/cancel", id).then().statusCode(200);
        given().when().get("/api/orders/{id}", id).then().body("status", equalTo("CANCELLED"));
    }
}
