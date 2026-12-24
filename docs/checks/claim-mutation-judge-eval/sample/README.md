# order-sample

An order service on the JDK's own HTTP server (no framework, in-memory data) and REST Assured tests that call it over HTTP.

    mvn -q -DskipTests package
    java -cp target/classes demo.OrderApp 8080
    mvn test -Dorder.base-url=http://localhost:8080
