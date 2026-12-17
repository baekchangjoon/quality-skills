package sample.support;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;

import io.restassured.response.Response;
import io.restassured.response.ValidatableResponse;
import io.restassured.specification.RequestSpecification;

/** Base class: the only file that imports REST Assured. */
public abstract class ApiBase {

    protected RequestSpecification api() {
        return given().baseUri("http://localhost:8080");
    }

    /** Assertion helper: checks the body of the response it is given. */
    protected void assertOrder(Response response, String id) {
        response.then().body("id", equalTo(id));
    }

    /** Assertion helper: checks an error body. */
    protected static void expectError(ValidatableResponse response, String code) {
        response.body("code", equalTo(code));
    }

    /** Assertion helper through another helper. */
    protected void assertPaidOrder(Response response, String id) {
        assertOrder(response, id);
        response.then().body("status", equalTo("PAID"));
    }

    /** Assertion helper that only delegates (found by the fixed point). */
    protected void assertFirstOrder(Response response) {
        assertOrder(response, "A-1");
    }

    /** Not a helper: it checks its own request, not one it is given. */
    protected String newToken() {
        return api().post("/tokens").then().statusCode(201).extract().path("token");
    }
}
