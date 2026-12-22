// Test cases for restassured.yml. Run: semgrep --test --metrics=off rules/
// "ruleid: X" means the next line must be reported by rule X; "ok: X" means it must not.
package rules;

import io.restassured.RestAssured;
import io.restassured.filter.log.LogDetail;
import io.restassured.response.Response;
import io.restassured.response.ValidatableResponse;
import org.apache.http.HttpStatus;
import org.hamcrest.Matchers;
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
    void looseQualified() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(org.hamcrest.Matchers.lessThan(500));
    }

    @Test
    void looseQualifiedIs() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(Matchers.is(Matchers.lessThan(500)));
    }

    @Test
    void looseQualifiedIsUnqualifiedInner() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(Matchers.is(lessThan(500)));
    }

    @Test
    void looseGenericTypeArg() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(Matchers.<Integer>lessThan(500));
    }

    @Test
    void looseIsIn() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(isIn(java.util.List.of(200, 201)));
    }

    @Test
    void looseIn() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(in(java.util.List.of(200, 201)));
    }

    @Test
    void looseNestedGenericTypeArg() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/1").then().statusCode(Matchers.<java.util.List<Integer>>isIn(java.util.List.of(200, 201)));
    }

    @Test
    void looseTwoLevelNestedGenericLimit() {
        // todoruleid: ra-loose-status-code
        given().when().get("/users/1").then()
            .statusCode(Matchers.<java.util.Map<String, java.util.List<Integer>>>isIn(java.util.List.of(200, 201)))
            .body("id", equalTo(1));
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
    void logWithArgOnly() {
        // ruleid: ra-then-without-assertion
        given().when().get("/users").then().log().ifValidationFails(LogDetail.ALL);
    }

    @Test
    void assertThatThenLogOnly() {
        // ruleid: ra-then-without-assertion, ra-log-all
        given().when().get("/users").then().assertThat().log().all();
    }

    @Test
    void logWithNestedParensAssertThatOnly() {
        // ruleid: ra-then-without-assertion
        given().when().get("/users").then().log().ifStatusCodeMatches(is(400)).assertThat();
    }

    @Test
    void withAssertion() {
        // ok: ra-then-without-assertion
        given().when().get("/users").then().log().ifValidationFails().statusCode(200).body("size()", equalTo(2));
    }

    @Test
    void passedToWrapper() {
        // ok: ra-then-without-assertion
        expectReceived(window(given().when().get("/users").then()))
            .body("size()", org.hamcrest.Matchers.equalTo(0));
    }

    @Test
    void passedToObjectMethodWrapper() {
        // ok: ra-then-without-assertion
        this.expectReceived(given().when().get("/users").then()).body("size()", equalTo(0));
    }

    @Test
    void passedToConstructor() {
        // ok: ra-then-without-assertion
        new ResponseWrapper(given().when().get("/users").then()).verify();
    }

    @Test
    void passedToAssertHelper() {
        // ok: ra-then-without-assertion
        expectReceived(given().when().get("/users").then());
    }

    @Test
    void passedToUpperCaseAssertHelper() {
        // ok: ra-then-without-assertion
        ExpectResponse(given().when().get("/users").then());
    }

    @Test
    void passedToExactCheckHelper() {
        // ok: ra-then-without-assertion
        check(given().when().get("/users").then());
    }

    @Test
    void assignedAfterAssertThat() {
        // ok: ra-then-without-assertion
        ValidatableResponse vr = given().when().get("/users").then().assertThat();
        vr.body("size()", equalTo(0));
    }

    @Test
    void passedToWrapperAfterLog() {
        // ok: ra-then-without-assertion
        expectReceived(given().when().get("/users").then().log().ifValidationFails())
            .body("size()", equalTo(0));
    }

    @Test
    void thenOnlyInLambda() {
        // ruleid: ra-then-without-assertion
        Runnable r = () -> given().when().get("/users").then();
    }

    @Test
    void passedToPrintln() {
        // ruleid: ra-then-without-assertion
        System.out.println(given().when().get("/users").then());
    }

    @Test
    void passedToListAdd(java.util.List<ValidatableResponse> list) {
        // ruleid: ra-then-without-assertion
        list.add(given().when().get("/users").then());
    }

    @Test
    void passedToIdentityHelperOnly() {
        // ruleid: ra-then-without-assertion
        window(given().when().get("/users").then());
    }

    @Test
    void passedToDiscardedConstructor() {
        // ruleid: ra-then-without-assertion
        new ResponseWrapper(given().when().get("/users").then());
    }

    @Test
    void passedToNestedNonAssertingCalls() {
        // ruleid: ra-then-without-assertion
        System.out.println(window(given().when().get("/users").then()));
    }

    @Test
    void passedToCheckout() {
        // ruleid: ra-then-without-assertion
        Checkout(given().when().get("/users").then());
    }

    @Test
    void passedToCheckpoint() {
        // ruleid: ra-then-without-assertion
        checkpoint(given().when().get("/users").then());
    }

    @Test
    void passedToPrintlnWithNestedParenLog() {
        // ruleid: ra-then-without-assertion
        System.out.println(given().when().get("/users").then().log().ifStatusCodeMatches(is(400)));
    }

    @Test
    void printlnAfterAssertHelper() {
        // ok: ra-then-without-assertion
        System.out.println(expectReceived(given().when().get("/users").then()));
    }

    @Test
    void assignedViaTernary(boolean cond) {
        // ok: ra-then-without-assertion
        ValidatableResponse vr = cond ? given().when().get("/users").then() : null;
        vr.statusCode(200).body("id", equalTo(1));
    }

    @Test
    void assignedAfterLog() {
        // ok: ra-then-without-assertion
        ValidatableResponse vr = given().when().get("/users").then().log().ifValidationFails(LogDetail.ALL);
        vr.statusCode(200).body("id", equalTo(1));
    }

    ValidatableResponse returnedAfterAssertThatLog() {
        // ok: ra-then-without-assertion
        return given().when().get("/users").then().assertThat().log().ifValidationFails();
    }

    @Test
    void printlnAfterAssertion() {
        // ok: ra-then-without-assertion
        System.out.println(given().when().get("/users").then().statusCode(200).body("id", equalTo(1)));
    }

    @Test
    void ok404() {
        given().when().get("/nope").then().statusCode(404).body("code", equalTo("NOT_FOUND"));
    }

    ValidatableResponse window(ValidatableResponse r) { return r; }
    ValidatableResponse expectReceived(ValidatableResponse r) { return r.statusCode(200); }
    ValidatableResponse ExpectResponse(ValidatableResponse r) { return r.statusCode(200); }
    ValidatableResponse check(ValidatableResponse r) { return r.statusCode(200); }
    void Checkout(ValidatableResponse r) {}
    void checkpoint(ValidatableResponse r) {}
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
    void swallowQualified() {
        // ruleid: ra-swallowed-assertion-error
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (java.lang.AssertionError e) {
        }
    }

    @Test
    void swallowJunit4Failed() {
        // ruleid: ra-swallowed-assertion-error
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (junit.framework.AssertionFailedError e) {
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
    void rethrowAfterLog() {
        // ok: ra-swallowed-assertion-error, ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            System.out.println(e);
            throw e;
        }
    }

    @Test
    void wrapAndRethrow() {
        // ok: ra-swallowed-assertion-error, ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            throw new AssertionError("context", e);
        }
    }

    @Test
    void multiCatchNestedBracesAndSlf4j(boolean a, boolean b) {
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        // ruleid: ra-swallowed-assertion-error
        } catch (IllegalStateException | AssertionError e) {
            if (a) {
                if (b) {
                    System.out.println("x {}");
                }
            }
        }
    }

    @Test
    void multiCatchLogContainsThrowWord() {
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        // ruleid: ra-swallowed-assertion-error
        } catch (IllegalStateException | AssertionError e) {
            System.out.println("will not throw");
        }
    }

    @Test
    void multiCatchCommentedOutThrow() {
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        // ruleid: ra-swallowed-assertion-error
        } catch (IllegalStateException | AssertionError e) {
            /* old; throw e; */
            System.out.println(e);
        }
    }

    @Test
    void conditionalRethrow(boolean strict) {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (strict) {
                throw e;
            }
            System.out.println("ignored");
        }
    }

    @Test
    void conditionalRethrowEarlyReturn(boolean ignore) {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (ignore) {
                return;
            }
            throw e;
        }
    }

    @Test
    void conditionalRethrowContinue() {
        for (int n = 0; n < 3; n++) {
            // ruleid: ra-conditional-assertion-rethrow
            try {
                given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
            } catch (AssertionError e) {
                if (n < 2) {
                    continue;
                }
                throw e;
            }
        }
    }

    @Test
    void swallowFirstCatchRethrowSecond() {
        // ruleid: ra-swallowed-assertion-error
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            System.out.println(e);
        } catch (RuntimeException e) {
            throw e;
        }
    }

    @Test
    void nestedTryInnerRethrowOuterSwallow() {
        // ruleid: ra-swallowed-assertion-error
        try {
            try {
                given().when().get("/a").then().statusCode(200).body("size()", equalTo(1));
            } catch (AssertionError e) {
                throw e;
            }
            given().when().get("/b").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            System.out.println(e);
        }
    }

    @Test
    void conditionalRethrowRecordVar(Object record) {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (record != null) {
                return;
            }
            throw e;
        }
    }

    @Test
    void conditionalRethrowClassLiteral() {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (e.getClass() == AssertionError.class) {
                return;
            }
            throw e;
        }
    }

    @Test
    void conditionalRethrowNewInIfCondition() {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (e.getMessage().equals(new String())) {
                return;
            }
            throw e;
        }
    }

    @Test
    void conditionalRethrowExprLambdaInIfCondition(java.util.List<Integer> xs) {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            if (xs.stream().anyMatch(v -> (v > 0))) {
                return;
            }
            throw e;
        }
    }

    @Test
    void conditionalRethrowSwitchArrowReturn(int n) {
        // ruleid: ra-conditional-assertion-rethrow
        try {
            given().when().get("/users").then().statusCode(200).body("size()", equalTo(2));
        } catch (AssertionError e) {
            switch (n) {
                case 1 -> { return; }
                default -> {}
            }
            throw e;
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
    void noContentQualified() {
        // ok: ra-status-only
        given().when().get("/ping").then().statusCode(org.hamcrest.Matchers.is(204));
    }

    @Test
    void notModifiedConstant() {
        // ok: ra-status-only
        given().when().get("/ping").then().statusCode(HttpStatus.SC_NOT_MODIFIED);
    }

    @Test
    void noContentSpringValue() {
        // ok: ra-status-only
        given().when().get("/ping").then().statusCode(HttpStatus.NO_CONTENT.value());
    }

    @Test
    void noContentEqualTo() {
        // ok: ra-status-only
        given().when().get("/ping").then().statusCode(Matchers.equalTo(204));
    }

    @Test
    void statusCode2040NotNoContent() {
        // ruleid: ra-status-only
        given().when().get("/ping").then().statusCode(is(2040));
    }

    @Test
    void statusOnlyAfterLogWithArg() {
        // ruleid: ra-status-only
        given().when().get("/users/1").then().log().ifValidationFails(LogDetail.ALL).statusCode(200);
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
    void existenceQualified() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("id", org.hamcrest.Matchers.notNullValue());
    }

    @Test
    void notEmptyQualified() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("items", Matchers.not(Matchers.empty()));
    }

    @Test
    void notNullValue() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("id", not(nullValue()));
    }

    @Test
    void isNotNullValue() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("id", is(not(nullValue())));
    }

    @Test
    void isNotEmptyQualified() {
        // ruleid: ra-existence-only-body
        given().when().get("/users").then().statusCode(200).body("items", Matchers.is(Matchers.not(Matchers.empty())));
    }

    @Test
    void contains() {
        // ruleid: ra-body-contains-string
        given().when().get("/users").then().statusCode(200).body(containsString("kim"));
    }

    @Test
    void containsQualified() {
        // ruleid: ra-body-contains-string
        given().when().get("/users").then().statusCode(200).body(org.hamcrest.Matchers.containsString("kim"));
    }

    @Test
    void containsIsQualified() {
        // ruleid: ra-body-contains-string
        given().when().get("/users").then().statusCode(200).body(Matchers.is(Matchers.containsString("kim")));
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

    ValidatableResponse createUserHelper() {
        // ok: ra-write-without-follow-up
        return given().when().post("/users").then().statusCode(201);
    }

    @Test
    void deleteWithLogOnly() {
        // ruleid: ra-write-without-follow-up
        given().when().delete("/users/7").then().log().ifValidationFails().statusCode(204);
    }
}

// ok: ra-no-error-case-in-class
class HttpStatusConstantErrorTest {
    @Test
    void okAndNotFoundConstant() {
        given().when().get("/users/999").then().statusCode(HttpStatus.SC_NOT_FOUND).body("code", equalTo("NF"));
    }
}

// ok: ra-no-error-case-in-class
class QualifiedMatcherErrorTest {
    @Test
    void notFoundQualified() {
        given().when().get("/users/999").then().statusCode(org.hamcrest.Matchers.is(404)).body("code", equalTo("NF"));
    }
}

// ok: ra-no-error-case-in-class
class AnyOfAndExtra4xxErrorTest {
    @Test
    void notAcceptable() {
        given().when().get("/users/999").then().statusCode(HttpStatus.NOT_ACCEPTABLE).body("code", equalTo("NA"));
    }
}

// ok: ra-no-error-case-in-class
class AnyOf4xxErrorTest {
    @Test
    void anyOf4xx() {
        // ruleid: ra-loose-status-code
        given().when().get("/users/999").then().statusCode(anyOf(is(400), is(404))).body("code", equalTo("ERR"));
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
    void timeQualified() {
        // ruleid: ra-response-time-assertion
        given().when().get("/users").then().statusCode(200).body("size()", equalTo(2)).time(org.hamcrest.Matchers.lessThan(500L));
    }

    @Test
    void timeLessThanOrEqual() {
        // ruleid: ra-response-time-assertion
        given().when().get("/users").then().statusCode(200).body("size()", equalTo(2)).time(lessThanOrEqualTo(500L));
    }

    @Test
    void timeIsQualified() {
        // ruleid: ra-response-time-assertion
        given().when().get("/users").then().statusCode(200).body("size()", equalTo(2)).time(Matchers.is(Matchers.lessThan(500L)));
    }

    @Test
    void badRequest() {
        given().body("{}").when().post("/users").then().statusCode(400).body("code", equalTo("VALIDATION"));
    }
}
