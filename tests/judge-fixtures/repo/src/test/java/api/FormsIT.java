package api;

import java.util.List;

import org.junit.jupiter.api.MethodOrderer;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.junit.jupiter.api.TestMethodOrder;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
class FormsIT {

    @org.junit.jupiter.api.Test
    void qualified() {
        ApiSupport.web().get("/a").then().statusCode(200);
    }

    @Test @Order(1) void sameLine() {
        ApiSupport.web().get("/b").then().statusCode(200);
    }

    @Test
    public <T> List<T> generic() throws Exception {
        ApiSupport.web().get("/c").then().statusCode(200);
        return List.of();
    }

    @Nested
    class Inner {

        @Test
        void nested() {
            ApiSupport.web().get("/d").then().statusCode(200);
        }
    }
}
