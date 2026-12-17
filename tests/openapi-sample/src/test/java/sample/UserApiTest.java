package sample;

import io.restassured.builder.RequestSpecBuilder;
import io.restassured.http.ContentType;
import io.restassured.specification.RequestSpecification;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;

import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.equalTo;

/**
 * Black-box tests against a separately running server (api.baseUrl).
 * Note that no test mentions OpenAPI: the contract filter is installed globally.
 */
class UserApiTest {

    private final RequestSpecification api = new RequestSpecBuilder()
        .setBaseUri(System.getProperty("api.baseUrl", "http://localhost:8080"))
        .setContentType(ContentType.JSON)
        .build();

    @Test
    void getUser() {
        // checks only status and name: a wrong id type or a missing email passes these
        // assertions, and only the contract filter catches it
        given().spec(api).when().get("/users/1")
            .then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void unknownUser() {
        given().spec(api).when().get("/users/999")
            .then().statusCode(404).body("code", equalTo("USER_NOT_FOUND"));
    }

    @Test
    void createUser() {
        given().spec(api).body("{\"name\":\"lee\",\"email\":\"lee@example.com\"}")
            .when().post("/users")
            .then().statusCode(201).body("name", equalTo("lee"));
    }

    @Test
    void createUserWithoutEmail() {
        // the request breaks the spec on purpose; request checks are WARN by default
        given().spec(api).body("{\"name\":\"lee\"}")
            .when().post("/users")
            .then().statusCode(400).body("code", equalTo("VALIDATION"));
    }

    @Test
    @Tag("no-contract")
    void debugEndpointNotInSpec() {
        given().spec(api).when().get("/debug/info")
            .then().statusCode(200).body("build", equalTo("selftest"));
    }
}
