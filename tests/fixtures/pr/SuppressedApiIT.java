package api;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;
class SuppressedApiIT {
    @Test
    void suppressedWithoutReason() {
        given().spec(spec).when().get("/orders/1")
            .then().statusCode(200).body("status", equalTo("PAID")); // nosemgrep
    }
    @Test
    void missing() {
        given().spec(spec).when().get("/orders/0")
            .then().statusCode(404).body("code", equalTo("ORDER_NOT_FOUND"));
    }
}
