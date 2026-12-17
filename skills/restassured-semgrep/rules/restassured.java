// Test cases for restassured.yml. Run: semgrep --test --metrics=off rules/
// "ruleid: X" means the next line must be reported by rule X; "ok: X" means it must not.
package rules;

import io.restassured.RestAssured;
import io.restassured.response.Response;
import org.junit.jupiter.api.Test;
import java.util.concurrent.TimeUnit;
import static io.restassured.RestAssured.given;
import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.*;

// ruleid: ra-no-error-case-in-class
class HappyPathOnlyApiTest {
    @Test
    void list() {
        given().when().get("/users")
            .then().statusCode(200).body("size()", equalTo(2));
    }
}

class LooseStatusTest {
    @Test
    void loose() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1")
            .then()
            .statusCode(lessThan(500));
    }

    @Test
    void anyOfStatus() {
        // ruleid: ra-loose-status-code, ra-write-without-follow-up
        given().when().delete("/users/1").then().statusCode(anyOf(is(200), is(204)));
    }

    @Test
    void exact() {
        // ok: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(is(200)).body("id", equalTo(1));
    }

    @Test
    void notFound() {
        // ok: ra-loose-status-code
        given().when().get("/users/999").then().statusCode(404).body("code", equalTo("USER_NOT_FOUND"));
    }
}

class NoAssertionTest {
    @Test
    void thenOnly() {
        // ruleid: ra-then-without-assertion
        given().when().delete("/users/1").then();
    }

    @Test
    void logOnly() {
        // ruleid: ra-then-without-assertion, ra-log-all
        given().when().get("/users").then().log().all();
    }

    @Test
    void assertThatOnly() {
        // ruleid: ra-then-without-assertion
        given().when().get("/users").then().assertThat();
    }

    @Test
    void withAssertion() {
        // ok: ra-then-without-assertion
        given().when().get("/users").then().log().ifValidationFails().statusCode(200).body("size()", equalTo(2));
    }

    @Test
    void ok404() {
        given().when().get("/nope").then().statusCode(404).body("code", equalTo("NOT_FOUND"));
    }
}

class SwallowTest {
    @Test
    void swallow() {
        // ruleid: ra-swallowed-assertion-error
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
        }
    }

    @Test
    void multiCatch() {
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        // ruleid: ra-swallowed-assertion-error
        } catch (IllegalStateException | AssertionError e) {
            System.out.println(e);
        }
    }

    @Test
    void otherCatch() throws Exception {
        // ok: ra-swallowed-assertion-error
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (IllegalStateException e) {
            throw e;
        }
    }

    @Test
    void unauthorized() {
        given().when().get("/admin").then().statusCode(401).body("code", equalTo("UNAUTHORIZED"));
    }
}

class SecretsTest {
    @Test
    void token() {
        // ruleid: ra-hardcoded-bearer-token
        given().header("Authorization", "Bearer abcdefghijklmnopqrstuvwxyz0123")
            .when().get("/me").then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void oauth() {
        // ruleid: ra-hardcoded-bearer-token
        given().auth().oauth2("abcdefghijklmnopqrstuvwxyz0123")
            .when().get("/me").then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void jwt() {
        // ruleid: ra-hardcoded-bearer-token
        String token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJraW0ifQ.c2lnbmF0dXJlc2lnbmF0dXJl";
        // ruleid: ra-hardcoded-bearer-token
        given().auth().oauth2(token).when().get("/me").then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void fromEnv() {
        // ok: ra-hardcoded-bearer-token
        given().header("Authorization", "Bearer " + System.getenv("API_TOKEN"))
            .when().get("/me").then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void shortHeader() {
        // ok: ra-hardcoded-bearer-token
        given().header("Authorization", "Bearer x")
            .when().get("/me").then().statusCode(401).body("code", equalTo("BAD_TOKEN"));
    }

    @Test
    void basic() {
        // ruleid: ra-hardcoded-credentials
        given().auth().preemptive().basic("tester", "password123")
            .when().get("/me").then().statusCode(200).body("name", equalTo("tester"));
    }
}

class StatusOnlyTest {
    @Test
    void statusOnly() {
        // ruleid: ra-status-only
        given().when().get("/users/1").then().statusCode(200);
    }

    @Test
    void statusOnlyAssertThat() {
        // ruleid: ra-status-only
        given().when().get("/users/1")
            .then().assertThat().statusCode(200);
    }

    @Test
    void noContent() {
        // ok: ra-status-only
        given().when().get("/ping").then().statusCode(204);
    }

    @Test
    void extractedAndChecked() {
        Response response = given().when().get("/users/1");
        // ok: ra-status-only
        response.then().statusCode(200);
        assertThat(response.jsonPath().getString("name")).isEqualTo("kim");
    }

    @Test
    void separateBody() {
        Response response = given().when().get("/users/1");
        // ok: ra-status-only
        response.then().statusCode(200);
        response.then().body("name", equalTo("kim"));
    }

    @Test
    void forbidden() {
        given().when().delete("/admin/users/1").then().statusCode(403).body("code", equalTo("FORBIDDEN"));
    }
}

class WeakBodyTest {
    @Test
    void existence() {
        // ruleid: ra-existence-only-body
        given().body("{\"name\":\"kim\"}").when().post("/users")
            .then().statusCode(201).body("id", notNullValue());
    }

    @Test
    void sizeGreaterThanZero() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("size()", greaterThan(0));
    }

    @Test
    void contains() {
        // ruleid: ra-body-contains-string
        given().when().get("/users").then().statusCode(200).body(containsString("kim"));
    }

    @Test
    void stringContains() {
        Response response = given().when().get("/users");
        // ruleid: ra-body-contains-string
        assertThat(response.asString()).contains("kim");
    }

    @Test
    void exactValue() {
        // ok: ra-existence-only-body
        given().when().get("/users/1").then().statusCode(200).body("name", equalTo("kim"));
    }

    @Test
    void conflict() {
        given().body("{\"name\":\"kim\"}").when().post("/users").then().statusCode(409).body("code", equalTo("DUPLICATE"));
    }
}

class SideEffectTest {
    @Test
    void deleteOnly() {
        // ruleid: ra-write-without-follow-up
        given().when().delete("/users/7").then().statusCode(204);
    }

    @Test
    void deleteThenGet() {
        // ok: ra-write-without-follow-up
        given().when().delete("/users/7").then().statusCode(204);
        given().when().get("/users/7").then().statusCode(404).body("code", equalTo("USER_NOT_FOUND"));
    }
}

class EnvironmentTest {
    @Test
    void hardcodedHost() throws Exception {
        // ruleid: ra-hardcoded-base-uri, ra-relaxed-https
        given().baseUri("https://api.prod.example.com")
            .relaxedHTTPSValidation()
            .when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        // ruleid: ra-thread-sleep
        Thread.sleep(3000);
        // ruleid: ra-thread-sleep
        TimeUnit.SECONDS.sleep(1);
    }

    @Test
    void absoluteUrl() {
        // ruleid: ra-hardcoded-base-uri
        given().when().get("http://10.0.0.5:8080/users").then().statusCode(200).body("size()", equalTo(2));
    }

    @Test
    void fromProperty() {
        // ok: ra-hardcoded-base-uri
        given().baseUri(System.getProperty("api.baseUrl")).when().get("/users").then().statusCode(200).body("size()", equalTo(2));
    }

    @Test
    void time() {
        // ruleid: ra-response-time-assertion
        given().when().get("/users").then().statusCode(200).body("size()", equalTo(2)).time(lessThan(500L));
    }

    @Test
    void badRequest() {
        given().body("{}").when().post("/users").then().statusCode(400).body("code", equalTo("VALIDATION"));
    }
}
