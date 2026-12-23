package qualityskills.springcov.core;

import com.github.javaparser.ast.expr.*;

import java.util.*;

/** HTTP status names used by Spring, Apache HttpStatus, HttpURLConnection and MockMvc/WebTestClient matchers. */
public final class Http {

    public static final Map<String, Integer> STATUS = new HashMap<>();
    public static final Map<String, Integer> MATCHER = new HashMap<>();
    public static final Set<String> LOOSE_MATCHER = Set.of("is1xxInformational", "is2xxSuccessful", "is3xxRedirection",
            "is4xxClientError", "is5xxServerError", "isError");

    static {
        Object[][] t = {
                {"CONTINUE", 100}, {"OK", 200}, {"CREATED", 201}, {"ACCEPTED", 202}, {"NO_CONTENT", 204},
                {"RESET_CONTENT", 205}, {"PARTIAL_CONTENT", 206}, {"MULTIPLE_CHOICES", 300},
                {"MOVED_PERMANENTLY", 301}, {"FOUND", 302}, {"MOVED_TEMPORARILY", 302}, {"SEE_OTHER", 303},
                {"NOT_MODIFIED", 304}, {"TEMPORARY_REDIRECT", 307}, {"PERMANENT_REDIRECT", 308},
                {"BAD_REQUEST", 400}, {"UNAUTHORIZED", 401}, {"PAYMENT_REQUIRED", 402}, {"FORBIDDEN", 403},
                {"NOT_FOUND", 404}, {"METHOD_NOT_ALLOWED", 405}, {"NOT_ACCEPTABLE", 406}, {"REQUEST_TIMEOUT", 408},
                {"CONFLICT", 409}, {"GONE", 410}, {"LENGTH_REQUIRED", 411}, {"PRECONDITION_FAILED", 412},
                {"PAYLOAD_TOO_LARGE", 413}, {"REQUEST_ENTITY_TOO_LARGE", 413}, {"URI_TOO_LONG", 414},
                {"UNSUPPORTED_MEDIA_TYPE", 415}, {"I_AM_A_TEAPOT", 418}, {"UNPROCESSABLE_ENTITY", 422},
                {"UNPROCESSABLE_CONTENT", 422}, {"LOCKED", 423}, {"FAILED_DEPENDENCY", 424},
                {"PRECONDITION_REQUIRED", 428}, {"TOO_MANY_REQUESTS", 429}, {"INTERNAL_SERVER_ERROR", 500},
                {"NOT_IMPLEMENTED", 501}, {"BAD_GATEWAY", 502}, {"SERVICE_UNAVAILABLE", 503},
                {"GATEWAY_TIMEOUT", 504}};
        for (Object[] r : t) {
            String n = (String) r[0];
            int c = (Integer) r[1];
            STATUS.put(n, c);
            STATUS.put("SC_" + n, c);
            STATUS.put("HTTP_" + n, c);
            StringBuilder m = new StringBuilder("is");
            for (String part : n.split("_")) m.append(part.charAt(0)).append(part.substring(1).toLowerCase(Locale.ROOT));
            MATCHER.put(m.toString(), c);
        }
        STATUS.put("SC_MOVED_TEMPORARILY", 302);
        STATUS.put("HTTP_UNAVAILABLE", 503);
        STATUS.put("HTTP_ENTITY_TOO_LARGE", 413);
        STATUS.put("HTTP_INTERNAL_ERROR", 500);
        STATUS.put("HTTP_BAD_METHOD", 405);
        STATUS.put("HTTP_MOVED_TEMP", 302);
        STATUS.put("HTTP_MOVED_PERM", 301);
        MATCHER.put("isIAmATeapot", 418);
    }

    /** Status code an expression stands for: 422, HttpStatus.X, HttpStatus.X.value(), HttpStatusCode.valueOf(n). */
    public static Integer code(Expression e) {
        if (e == null) return null;
        if (e instanceof IntegerLiteralExpr i) {
            try {
                return Integer.parseInt(i.getValue().replace("_", ""));
            } catch (NumberFormatException ex) {
                return null;
            }
        }
        if (e instanceof EnclosedExpr en) return code(en.getInner());
        if (e instanceof CastExpr c) return code(c.getExpression());
        if (e instanceof FieldAccessExpr f) return STATUS.get(f.getNameAsString());
        if (e instanceof NameExpr n) return STATUS.get(n.getNameAsString());
        if (e instanceof MethodCallExpr m) {
            String n = m.getNameAsString();
            if ((n.equals("value") || n.equals("getStatusCode") || n.equals("code")) && m.getScope().isPresent()) return code(m.getScope().get());
            if ((n.equals("valueOf") || n.equals("resolve")) && m.getArguments().size() == 1) return code(m.getArgument(0));
            if ((n.equals("equalTo") || n.equals("is") || n.equals("isEqualTo")) && m.getArguments().size() == 1) return code(m.getArgument(0));
        }
        return null;
    }
}
