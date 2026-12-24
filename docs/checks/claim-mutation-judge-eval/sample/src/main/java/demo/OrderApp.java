package demo;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** HTTP front of the order service: /api/orders and /api/orders/{id}[/cancel]. */
public class OrderApp {

    private static final Pattern ONE = Pattern.compile("/api/orders/(\\d+)(/cancel)?");

    private final OrderService service = new OrderService(new OrderStore());

    public static void main(String[] args) throws IOException {
        int port = Integer.parseInt(args[0]);
        HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), port), 0);
        OrderApp app = new OrderApp();
        server.createContext("/", app::handle);
        server.start();
        System.out.println("listening on " + port);
    }

    private void handle(HttpExchange exchange) throws IOException {
        try {
            route(exchange);
        } catch (OrderService.RuleViolation e) {
            send(exchange, 422, "{\"error\":\"unprocessable\"}");
        } catch (OrderService.NotFound e) {
            send(exchange, 404, "{\"error\":\"not found\"}");
        }
    }

    private void route(HttpExchange exchange) throws IOException {
        String method = exchange.getRequestMethod();
        String path = exchange.getRequestURI().getPath();
        String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
        Matcher one = ONE.matcher(path);
        if (method.equals("POST") && path.equals("/api/orders")) {
            Order created = service.create(text(body, "item", ""), number(body, "quantity"),
                text(body, "grade", "BASIC"), number(body, "points"));
            send(exchange, 201, created.toJson());
        } else if (!one.matches()) {
            send(exchange, 404, "{\"error\":\"not found\"}");
        } else if (method.equals("POST") && one.group(2) != null) {
            send(exchange, 200, service.cancel(id(one)).toJson());
        } else if (method.equals("GET") && one.group(2) == null) {
            send(exchange, 200, service.get(id(one)).toJson());
        } else if (method.equals("PUT") && one.group(2) == null) {
            send(exchange, 200, service.changeNote(id(one), text(body, "note", "")).toJson());
        } else if (method.equals("DELETE") && one.group(2) == null) {
            service.delete(id(one));
            send(exchange, 204, "");
        } else {
            send(exchange, 405, "{\"error\":\"method not allowed\"}");
        }
    }

    private static int id(Matcher path) {
        return Integer.parseInt(path.group(1));
    }

    private static String text(String json, String field, String fallback) {
        Matcher found = Pattern.compile("\"" + field + "\"\\s*:\\s*\"([^\"]*)\"").matcher(json);
        return found.find() ? found.group(1) : fallback;
    }

    private static int number(String json, String field) {
        Matcher found = Pattern.compile("\"" + field + "\"\\s*:\\s*(-?\\d+)").matcher(json);
        return found.find() ? Integer.parseInt(found.group(1)) : 0;
    }

    private static void send(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length == 0 ? -1 : bytes.length);
        if (bytes.length > 0) {
            exchange.getResponseBody().write(bytes);
        }
        exchange.close();
    }
}
