package sample.gen;

import io.acme.testlib.Scope;  // external library, not available here

/**
 * Generated test outside the build, using an external test library that wraps REST Assured.
 * jdeps never sees it (no class file); the source tool finds it by its shape.
 */
class GeneratedOrderTest {

    void getOrder(Scope scope) {
        scope.rest().given()
            .when().get("/orders/A-1")
            .then().statusCode(200);
    }
}
