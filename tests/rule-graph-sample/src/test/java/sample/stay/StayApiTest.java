package sample.stay;

import org.junit.jupiter.api.Test;

import java.util.Map;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;

class StayApiTest {

    /** Stays green when the nights rule is gone and another rule answers 422. */
    @Test
    void nightsOverLimit() {
        given().contentType("application/json").body(Map.of("nights", 31, "tier", "BASIC", "guestId", 1))
                .when().post("/api/bookings")
                .then().statusCode(422);
    }

    /** Fails when the VIP rule is gone, whatever else answers 422. */
    @Test
    void vipNeedsPoints() {
        given().contentType("application/json").body(Map.of("nights", 2, "tier", "VIP", "guestId", 1))
                .when().post("/api/bookings")
                .then().statusCode(422).body("error", equalTo("VIP needs 500 points"));
    }

    @Test
    void cancelUnknownBooking() {
        given().queryParam("reason", "plans changed")
                .when().delete("/api/bookings/{id}", 99)
                .then().statusCode(404);
    }
}
