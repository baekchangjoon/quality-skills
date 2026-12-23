package api;

import static org.hamcrest.Matchers.notNullValue;

import org.junit.jupiter.api.Disabled;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class OwnerApiIT {

    @Test
    void updatePersists() {
        int id = ApiSupport.createOwner("Kim");
        ApiSupport.form("city", "Elsewhere")
            .post("/owners/{id}/edit", id)
            .then()
            .statusCode(302);
        ApiSupport.web().get("/owners/{id}", id).then().statusCode(200);
    }

    @Test
    @DisplayName("created owner gets an id")
    void createReturnsId() {
        ApiSupport.json("{\"lastName\":\"Lee\"}").post("/api/owners").then().statusCode(201).body("id", notNullValue());
    }

    @ParameterizedTest(name = "a={0}")
    @ValueSource(strings = {"0", "-1"})
    @DisplayName("invalid amount (is rejected)")
    void invalidAmount(String amount) {
        ApiSupport.json("{\"amount\":" + amount + "}").post("/api/orders").then().statusCode(400);
    }

    @Test
    @Disabled("flaky on CI")
    void skipped() {
        ApiSupport.web().get("/slow").then().statusCode(200);
    }

    // @Test
    void notATest() {
    }

    /*
    @Test
    void commentedOut() {
    }
    */

    String text = "@Test void inString() {}";
}
