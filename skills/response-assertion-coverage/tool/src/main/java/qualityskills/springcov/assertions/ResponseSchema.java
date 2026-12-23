package qualityskills.springcov.assertions;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.NodeList;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.ReturnStmt;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.Type;
import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.constructor.SafeConstructor;
import qualityskills.springcov.core.*;

import java.nio.file.*;
import java.util.*;

/** Response body fields of each endpoint: from controller return types (default) or an OpenAPI document. */
public final class ResponseSchema {

    public static final class Body {
        public final List<String> fields = new ArrayList<>();   // "a", "a.b", "items[].name", "" for a scalar body
        public String type;          // DTO simple name, or "-" for no body
        public String source;        // controller | openapi
        public String unknown;       // reason when the body type could not be read
    }

    static final Set<String> LEAF = Set.of("String", "Integer", "int", "Long", "long", "Short", "short", "Byte", "byte",
            "Double", "double", "Float", "float", "Boolean", "boolean", "Character", "char", "BigDecimal", "BigInteger",
            "UUID", "LocalDate", "LocalDateTime", "LocalTime", "Instant", "OffsetDateTime", "ZonedDateTime", "Date",
            "Duration", "Period", "YearMonth", "Year", "URI", "URL", "Number", "Timestamp", "CharSequence", "byte[]",
            "JsonNode", "ObjectNode", "Object", "Currency", "Locale", "MonthDay", "OffsetTime", "ZoneId");
    static final Set<String> NO_BODY = Set.of("void", "Void");
    static final Set<String> DYNAMIC = Set.of("Map", "HashMap", "LinkedHashMap", "TreeMap", "SortedMap", "MultiValueMap",
            "Properties", "ModelMap");

    final Sources main;
    final CallGraph graph;

    public ResponseSchema(Sources main, CallGraph graph) {
        this.main = main;
        this.graph = graph;
    }

    public Body fromController(Endpoints.Endpoint e) {
        Body b = new Body();
        b.source = "controller";
        Type rt = e.returnType;
        Map.Entry<Type, Integer> un = Endpoints.unwrap(rt);
        Type inner = un.getKey();
        String name = Sources.simple(inner);
        boolean raw = rt instanceof ClassOrInterfaceType c && Set.of("ResponseEntity", "Mono", "HttpEntity").contains(c.getNameAsString())
                && c.getTypeArguments().map(NodeList::isEmpty).orElse(true);
        if (raw || name.equals("?") || inner.isWildcardType() || name.equals("ServerResponse") || DYNAMIC.contains(name)) {
            List<String> keys = mapKeys(e.handler);
            if (!keys.isEmpty() && un.getValue() == 0) {
                b.type = "Map";
                b.fields.addAll(keys);
                return b;
            }
        }
        if (raw || name.equals("?") || inner.isWildcardType() || name.equals("ServerResponse")) {
            Map.Entry<Type, Integer> guess = inferFromReturns(e.handler);
            if (guess == null) {
                b.unknown = "return type " + rt + " does not name the body";
                b.type = "?";
                return b;
            }
            inner = guess.getKey();
            un = Map.entry(guess.getKey(), un.getValue() + guess.getValue());
            name = Sources.simple(inner);
        }
        String prefix = "[]".repeat(un.getValue());
        if (NO_BODY.contains(name)) {
            b.type = "-";
            return b;
        }
        b.type = name + prefix;
        if (LEAF.contains(name) || main.type(name, e.handler) instanceof EnumDeclaration) {
            b.fields.add(prefix);
            return b;
        }
        if (DYNAMIC.contains(name)) {
            b.fields.add(prefix);
            b.unknown = "Map body: keys are not known statically";
            return b;
        }
        if (name.equals("Page") || name.equals("Slice") || name.equals("PagedModel")) {
            Type el = inner instanceof ClassOrInterfaceType c && c.getTypeArguments().isPresent() && !c.getTypeArguments().get().isEmpty()
                    ? c.getTypeArguments().get().get(0) : null;
            for (String f : List.of("totalElements", "totalPages", "size", "number")) b.fields.add(join(prefix, f));
            if (el != null) expand(Sources.simple(Endpoints.unwrap(el).getKey()), join(prefix, "content[]"), e.handler, b.fields, new HashSet<>(), 0);
            return b;
        }
        TypeDeclaration<?> t = main.type(name, e.handler);
        if (t == null) {
            b.unknown = "body type " + name + " is not in the main sources";
            b.fields.add(prefix);
            return b;
        }
        expand(name, prefix, e.handler, b.fields, new HashSet<>(), 0);
        if (b.fields.isEmpty()) b.fields.add(prefix);
        return b;
    }

    /** Keys of Map.of("k", v, ...) / Map.entry("k", v) / map.put("k", v) bodies in the handler's success returns. */
    List<String> mapKeys(MethodDeclaration h) {
        List<String> keys = new ArrayList<>();
        if (h == null) return keys;
        for (ReturnStmt rs : h.findAll(ReturnStmt.class)) {
            if (rs.getExpression().isEmpty()) continue;
            Expression e = rs.getExpression().get();
            boolean error = false;
            for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
                String n = mc.getNameAsString();
                if (Set.of("badRequest", "notFound", "unprocessableEntity", "internalServerError").contains(n)) error = true;
                if (n.equals("status") && !mc.getArguments().isEmpty()) {
                    Integer c = Http.code(mc.getArgument(0));
                    if (c != null && c >= 400) error = true;
                }
            }
            if (error) continue;
            for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
                String n = mc.getNameAsString();
                boolean mapOf = n.equals("of") && mc.getScope().map(x -> x.toString().endsWith("Map")).orElse(false);
                if (mapOf) {
                    for (int i = 0; i < mc.getArguments().size(); i += 2) {
                        String k = main.constant(mc.getArgument(i), mc);
                        if (k != null && !keys.contains(k)) keys.add(k);
                    }
                } else if (n.equals("entry") && mc.getArguments().size() == 2) {
                    String k = main.constant(mc.getArgument(0), mc);
                    if (k != null && !keys.contains(k)) keys.add(k);
                }
            }
            // return body; where body is a local map filled with put("k", v)
            for (NameExpr ne : e.findAll(NameExpr.class)) {
                for (MethodCallExpr mc : h.findAll(MethodCallExpr.class)) {
                    if (mc.getNameAsString().equals("put") && mc.getArguments().size() == 2
                            && mc.getScope().map(x -> x.toString().equals(ne.getNameAsString())).orElse(false)) {
                        String k = main.constant(mc.getArgument(0), mc);
                        if (k != null && !keys.contains(k)) keys.add(k);
                    }
                }
            }
        }
        return keys;
    }

    static String join(String prefix, String f) {
        if (prefix.isEmpty()) return f;
        if (f.isEmpty()) return prefix;
        return prefix.endsWith("]") && !prefix.endsWith(".") && f.startsWith("[") ? prefix + f : prefix + "." + f;
    }

    /** Return type inferred from return statements of a handler (ResponseEntity.ok(x), body(x), new T(...)). */
    Map.Entry<Type, Integer> inferFromReturns(MethodDeclaration h) {
        if (h == null) return null;
        for (ReturnStmt rs : h.findAll(ReturnStmt.class)) {
            if (rs.getExpression().isEmpty()) continue;
            Expression e = rs.getExpression().get();
            Expression body = null;
            boolean error = false;
            for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
                String n = mc.getNameAsString();
                if (Set.of("badRequest", "notFound", "unprocessableEntity", "internalServerError", "noContent").contains(n)) error = true;
                if (n.equals("status") && !mc.getArguments().isEmpty()) {
                    Integer c = Http.code(mc.getArgument(0));
                    if (c != null && c >= 300) error = true;
                }
                if ((n.equals("ok") || n.equals("body") || n.equals("of") || n.equals("just") || n.equals("bodyValue")) && mc.getArguments().size() == 1) body = mc.getArgument(0);
            }
            if (error) continue;
            if (body == null) body = e;
            Map.Entry<Type, Integer> t = typeOfExpr(body, h);
            if (t != null) return t;
        }
        return null;
    }

    Map.Entry<Type, Integer> typeOfExpr(Expression e, Node at) {
        while (e instanceof EnclosedExpr en) e = en.getInner();
        if (e instanceof ObjectCreationExpr oc) return Map.entry(oc.getType(), 0);
        if (e instanceof NameExpr ne) {
            for (VariableDeclarator v : at.findAll(VariableDeclarator.class)) {
                if (v.getNameAsString().equals(ne.getNameAsString()) && !v.getType().isVarType()) return Endpoints.unwrap(v.getType());
                if (v.getNameAsString().equals(ne.getNameAsString()) && v.getInitializer().isPresent()) return typeOfExpr(v.getInitializer().get(), at);
            }
            if (at instanceof MethodDeclaration md) {
                for (Parameter p : md.getParameters()) if (p.getNameAsString().equals(ne.getNameAsString())) return Endpoints.unwrap(p.getType());
            }
        }
        if (e instanceof MethodCallExpr mc) {
            String n = mc.getNameAsString();
            if ((n.equals("map") || n.equals("flatMap")) && mc.getArguments().size() == 1) {
                Expression f = mc.getArgument(0);
                if (f instanceof MethodReferenceExpr mr) {
                    if (mr.getIdentifier().equals("new")) return Map.entry(new ClassOrInterfaceType(null, mr.getScope().toString()), 0);
                    for (CallableDeclaration<?> c : graph.targets(mr.getIdentifier(), -1, mr.getScope(), mr)) {
                        if (c instanceof MethodDeclaration md) return Endpoints.unwrap(md.getType());
                    }
                }
                if (f instanceof LambdaExpr le && le.getExpressionBody().isPresent()) return typeOfExpr(le.getExpressionBody().get(), at);
            }
            if (n.equals("toList") || n.equals("collect")) {
                Map.Entry<Type, Integer> inner = mc.getScope().map(s -> typeOfExpr(s, at)).orElse(null);
                if (inner != null) return Map.entry(inner.getKey(), inner.getValue() + 1);
            }
            if (n.equals("stream") || n.equals("orElseThrow") || n.equals("get") && mc.getArguments().isEmpty()) {
                Map.Entry<Type, Integer> inner = mc.getScope().map(s -> typeOfExpr(s, at)).orElse(null);
                if (inner != null) return Map.entry(inner.getKey(), Math.max(0, inner.getValue() - (n.equals("stream") ? 0 : 0)));
            }
            for (CallableDeclaration<?> c : graph.targets(n, mc.getArguments().size(), mc.getScope().orElse(null), mc)) {
                if (c instanceof MethodDeclaration md && !md.getType().isVoidType()) return Endpoints.unwrap(md.getType());
            }
        }
        return null;
    }

    void expand(String typeName, String prefix, Node ctx, List<String> out, Set<String> visiting, int depth) {
        TypeDeclaration<?> t = main.type(typeName, ctx);
        if (t == null || depth > 4 || !visiting.add(typeName)) {
            if (!prefix.isEmpty() && !out.contains(prefix)) out.add(prefix);
            return;
        }
        Set<String> ignoredProps = new HashSet<>();
        AnnotationExpr jip = Sources.ann(t, "JsonIgnoreProperties");
        for (Expression x : Sources.elements(Sources.attr(jip, "value"))) {
            String c = main.constant(x, x);
            if (c != null) ignoredProps.add(c);
        }
        Map<String, Type> props = new LinkedHashMap<>();
        Map<String, Boolean> unwrapped = new HashMap<>();
        List<TypeDeclaration<?>> chain = new ArrayList<>();
        for (TypeDeclaration<?> cur = t; cur != null && chain.size() < 6; cur = main.superType(cur)) chain.add(0, cur);
        for (TypeDeclaration<?> cur : chain) {
            if (cur instanceof RecordDeclaration rd) {
                for (Parameter p : rd.getParameters()) {
                    if (Sources.has(p, "JsonIgnore")) continue;
                    String n = jsonName(p.getNameAsString(), p.getAnnotations());
                    props.put(n, p.getType());
                    if (Sources.has(p, "JsonUnwrapped")) unwrapped.put(n, true);
                }
            }
            for (FieldDeclaration fd : cur.getFields()) {
                if (fd.isStatic() || fd.isTransient() || Sources.has(fd, "JsonIgnore", "JsonBackReference", "Transient")) continue;
                if (!fd.isPublic() && !hasGetter(cur, fd) && !Sources.has(fd, "JsonProperty") && !isLombokData(cur)) continue;
                for (VariableDeclarator v : fd.getVariables()) {
                    String n = jsonName(v.getNameAsString(), fd.getAnnotations());
                    props.put(n, v.getType());
                    if (Sources.has(fd, "JsonUnwrapped")) unwrapped.put(n, true);
                }
            }
            for (MethodDeclaration m : cur.getMethods()) {
                if (!m.isPublic() || m.isStatic() || !m.getParameters().isEmpty() || m.getType().isVoidType()) continue;
                if (Sources.has(m, "JsonIgnore")) continue;
                String n = m.getNameAsString();
                String prop = null;
                if (n.startsWith("get") && n.length() > 3 && Character.isUpperCase(n.charAt(3))) prop = n.substring(3);
                else if (n.startsWith("is") && n.length() > 2 && Character.isUpperCase(n.charAt(2)) && Sources.simple(m.getType()).equalsIgnoreCase("boolean")) prop = n.substring(2);
                if (prop == null) continue;
                prop = Character.toLowerCase(prop.charAt(0)) + prop.substring(1);
                if (Sources.has(m, "JsonProperty")) prop = jsonName(prop, m.getAnnotations());
                props.putIfAbsent(prop, m.getType());
            }
        }
        for (Map.Entry<String, Type> p : props.entrySet()) {
            if (ignoredProps.contains(p.getKey())) continue;
            Map.Entry<Type, Integer> un = Endpoints.unwrap(p.getValue());
            String sn = Sources.simple(un.getKey());
            String path = unwrapped.getOrDefault(p.getKey(), false) ? prefix : join(prefix, p.getKey()) + "[]".repeat(un.getValue());
            TypeDeclaration<?> nt = main.type(sn, t);
            if (nt != null && !(nt instanceof EnumDeclaration) && !LEAF.contains(sn) && !DYNAMIC.contains(sn)) {
                expand(sn, path, t, out, visiting, depth + 1);
            } else if (!path.isEmpty() && !out.contains(path)) out.add(path);
        }
        visiting.remove(typeName);
    }

    static boolean hasGetter(TypeDeclaration<?> t, FieldDeclaration fd) {
        for (VariableDeclarator v : fd.getVariables()) {
            String n = v.getNameAsString();
            String cap = Character.toUpperCase(n.charAt(0)) + n.substring(1);
            if (!t.getMethodsByName("get" + cap).isEmpty() || !t.getMethodsByName("is" + cap).isEmpty()) return true;
        }
        return false;
    }

    static boolean isLombokData(TypeDeclaration<?> t) {
        return Sources.has(t, "Data", "Getter", "Value", "Builder");
    }

    static String jsonName(String name, NodeList<AnnotationExpr> anns) {
        for (AnnotationExpr a : anns) {
            if (Sources.simple(a.getNameAsString()).equals("JsonProperty")) {
                Expression v = Sources.attr(a, "value");
                if (v instanceof StringLiteralExpr s && !s.asString().isEmpty()) return s.asString();
            }
        }
        return name;
    }

    // ------------------------------------------------------------------ OpenAPI

    /** Endpoints and 2xx response fields from an OpenAPI 3 document (JSON or YAML). */
    public static Map<Endpoints.Endpoint, Body> fromOpenApi(Path file) throws Exception {
        String text = Files.readString(file);
        JsonNode doc;
        ObjectMapper om = new ObjectMapper();
        if (text.trim().startsWith("{")) doc = om.readTree(text);
        else doc = om.valueToTree(new Yaml(new SafeConstructor(new LoaderOptions())).load(text));
        Map<Endpoints.Endpoint, Body> out = new LinkedHashMap<>();
        String base = "";
        JsonNode servers = doc.path("servers");
        if (servers.isArray() && !servers.isEmpty()) {
            String url = servers.get(0).path("url").asText("");
            base = url.replaceFirst("^[a-zA-Z]+://[^/]*", "");
            if (base.equals("/")) base = "";
        }
        JsonNode paths = doc.path("paths");
        Iterator<String> it = paths.fieldNames();
        while (it.hasNext()) {
            String p = it.next();
            JsonNode ops = paths.get(p);
            for (String m : List.of("get", "post", "put", "patch", "delete")) {
                JsonNode op = ops.get(m);
                if (op == null) continue;
                Endpoints.Endpoint e = new Endpoints.Endpoint(m.toUpperCase(Locale.ROOT), base + p, "", null, null, false, null, "openapi");
                Body b = new Body();
                b.source = "openapi";
                b.type = op.path("operationId").asText("-");
                JsonNode responses = op.path("responses");
                Iterator<String> codes = responses.fieldNames();
                boolean any = false;
                while (codes.hasNext()) {
                    String code = codes.next();
                    if (!code.startsWith("2")) continue;
                    JsonNode content = responses.get(code).path("content");
                    Iterator<String> mts = content.fieldNames();
                    while (mts.hasNext()) {
                        String mt = mts.next();
                        if (!mt.contains("json") && !mt.equals("*/*")) continue;
                        flatten(doc, content.get(mt).path("schema"), "", b.fields, new HashSet<>(), 0);
                        any = true;
                    }
                }
                if (!any) b.type = "-";
                out.put(e, b);
            }
        }
        return out;
    }

    static void flatten(JsonNode doc, JsonNode schema, String prefix, List<String> out, Set<String> visiting, int depth) {
        if (schema == null || schema.isMissingNode() || depth > 6) return;
        if (schema.has("$ref")) {
            String ref = schema.get("$ref").asText();
            if (!visiting.add(ref)) {
                if (!out.contains(prefix)) out.add(prefix);
                return;
            }
            JsonNode target = doc;
            for (String part : ref.replaceFirst("^#/", "").split("/")) target = target.path(part.replace("~1", "/").replace("~0", "~"));
            flatten(doc, target, prefix, out, visiting, depth + 1);
            visiting.remove(ref);
            return;
        }
        for (String combo : List.of("allOf", "oneOf", "anyOf")) {
            if (schema.has(combo)) for (JsonNode s : schema.get(combo)) flatten(doc, s, prefix, out, visiting, depth + 1);
        }
        String type = schema.path("type").asText("");
        if (type.equals("array") || schema.has("items")) {
            flatten(doc, schema.path("items"), prefix + "[]", out, visiting, depth + 1);
            return;
        }
        if (schema.has("properties")) {
            Iterator<String> it = schema.get("properties").fieldNames();
            while (it.hasNext()) {
                String k = it.next();
                flatten(doc, schema.get("properties").get(k), join(prefix, k), out, visiting, depth + 1);
            }
            return;
        }
        if (schema.has("allOf") || schema.has("oneOf") || schema.has("anyOf")) return;
        if (!out.contains(prefix)) out.add(prefix);
    }
}
