package api;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;

import io.restassured.specification.RequestSpecification;

/** Shared helpers. Has no test methods. */
final class ApiSupport {

    static RequestSpecification web() {
        return given().baseUri("http://localhost:8080").redirects().follow(false);
    }

    static RequestSpecification form(String name, String value) {
        return web().formParam(name, value);
    }

    static RequestSpecification json(String body) {
        return web().contentType("application/json").body(body);
    }

    static int createOwner(String lastName) {
        return json("{\"lastName\":\"" + lastName + "\"}").post("/api/owners").then().statusCode(201).extract().path("id");
    }

    static void assertCity(int id, String expected) {
        web().get("/api/owners/{id}", id)
            .then()
            .body("city", equalTo(expected));
    }
}
