package api;
import io.restassured.RestAssured;
import org.junit.jupiter.api.*;
import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.*;
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class UserApiIT {
    static String userId;                                   // W10 warn
    @Test @Order(1)                                         // W10 warn
    void create() {
        userId = given().body("{\"name\":\"kim\"}")
            .when().post("/users")
            .then().statusCode(201)
            .body("id", notNullValue())                     // E2 warn
            .extract().path("id");
    }
    @Test
    void loose() {
        given().when().get("/users/{id}", userId)
            .then()
            .statusCode(lessThan(500));                      // E3 block (multi-line chain)
    }
    @Test
    void noAssert() {
        given().when().delete("/users/{id}", userId).then();   // E4 block
    }
    @Test
    void logOnly() {
        given().when().get("/users").then().log().all();     // E4 block + S20 warn
    }
    @Test
    void swallow() {
        try {
            given().when().get("/users").then().statusCode(200);   // E1 warn
        } catch (AssertionError e) {                         // E7 block
        }
    }
    @Test
    void secrets() {
        given().header("Authorization", "Bearer abcdefghijklmnopqrstuvwxyz0123")   // S19 block
            .baseUri("https://api.prod.example.com")          // S21 warn
            .auth().basic("tester", "password123")
            .when().get("/me").then().statusCode(200).body("name", equalTo("tester"));
        Thread.sleep(3000);                                   // W13 warn
    }
    @Test
    void clean() {
        given().spec(spec).pathParam("id", created.id())
            .when().get("/users/{id}")
            .then().statusCode(200)
            .contentType("application/json")
            .body("name", equalTo("kim"));
    }
    @Test
    void callsWithoutThen() {
        given().spec(spec).when().get("/users");
    }
}
