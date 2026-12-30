package sample.stay;

import org.junit.jupiter.api.Test;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.*;

class BookingApiTest {

    /** Looks at the id only: the points rule must not count as checked. */
    @Test
    void createReturnsAnId() {
        given().contentType("application/json").body("{\"nights\": 2}")
                .when().post("/api/bookings")
                .then().statusCode(200).body("id", equalTo(1));
    }

    @Test
    void aWeekIsALongStay() {
        given().contentType("application/json").body("{\"nights\": 7}")
                .when().post("/api/bookings")
                .then().statusCode(200).body("longStay", equalTo(true));
    }

    @Test
    void statusCanBeChanged() {
        given().contentType("application/json").body("{\"status\": \"HOLD\"}")
                .when().patch("/api/bookings/1")
                .then().statusCode(200).body("status", equalTo("HOLD"));
    }

    @Test
    void minNightsNarrowsTheList() {
        given().queryParam("minNights", 3)
                .when().get("/api/bookings")
                .then().statusCode(200).body("nights", everyItem(greaterThanOrEqualTo(3)));
    }

    /** One of the two is left out, but the test only asks that a number is there. */
    @Test
    void importAnswersWithACount() {
        given().contentType("application/json").body("[{\"nights\": 2}, {\"nights\": 0}]")
                .when().post("/api/bookings/import")
                .then().statusCode(200).body("created", notNullValue());
    }

    @Test
    void julyIsPeakSeason() {
        given().queryParam("month", 7)
                .when().get("/api/bookings/season")
                .then().statusCode(200).body(equalTo("peak"));
    }
}
