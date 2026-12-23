package qualityskills.springcov.core;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.Type;

import java.util.*;

/** HTTP endpoints declared in main sources: Spring MVC / WebFlux annotations and simple router functions. */
public final class Endpoints {

    public static final class Endpoint {
        public final String method;          // GET, POST, ... or ANY
        public final String path;            // controller path as declared, no context path
        public final String module;
        public final MethodDeclaration handler;
        public final TypeDeclaration<?> controller;
        public final boolean html;           // @Controller method that renders a view
        public final Type returnType;
        public final String style;           // annotation | router

        public Endpoint(String method, String path, String module, MethodDeclaration handler, TypeDeclaration<?> controller,
                 boolean html, Type returnType, String style) {
            this.method = method;
            this.path = normPath(path);
            this.module = module;
            this.handler = handler;
            this.controller = controller;
            this.html = html;
            this.returnType = returnType;
            this.style = style;
        }

        public String id() {
            return (module.isEmpty() ? "" : module + ":") + method + " " + path;
        }

        public boolean isWrite() {
            return method.equals("POST") || method.equals("PUT") || method.equals("PATCH") || method.equals("DELETE");
        }

        @Override
        public String toString() {
            return id();
        }
    }

    public final List<Endpoint> all = new ArrayList<>();
    public final IdentityHashMap<MethodDeclaration, List<Endpoint>> byHandler = new IdentityHashMap<>();

    static final Map<String, String> MAPPINGS = Map.of(
            "GetMapping", "GET", "PostMapping", "POST", "PutMapping", "PUT", "DeleteMapping", "DELETE",
            "PatchMapping", "PATCH", "RequestMapping", "ANY");
    static final Set<String> VIEW_LESS_RETURN = Set.of("ResponseEntity", "HttpEntity", "Mono", "Flux", "ServerResponse",
            "ProblemDetail", "CompletableFuture", "DeferredResult", "Callable", "SseEmitter", "StreamingResponseBody");

    public static Endpoints extract(Sources main) {
        Endpoints eps = new Endpoints();
        for (Sources.Unit u : main.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                boolean rest = Sources.has(t, "RestController");
                boolean mvc = Sources.has(t, "Controller");
                if (!rest && !mvc) continue;
                boolean classBody = rest || Sources.has(t, "ResponseBody");
                List<String> prefixes = paths(main, Sources.ann(t, "RequestMapping"), t);
                if (prefixes.isEmpty()) prefixes = List.of("");
                // interface methods that carry the mappings (generated API interfaces)
                Map<String, MethodDeclaration> ifaceMappings = new HashMap<>();
                List<String> ifacePrefixes = new ArrayList<>();
                for (String sn : Sources.superNames(t)) {
                    TypeDeclaration<?> it = main.type(sn, t);
                    if (it == null) continue;
                    ifacePrefixes.addAll(paths(main, Sources.ann(it, "RequestMapping"), it));
                    for (MethodDeclaration im : it.getMethods()) {
                        if (mappingAnn(im) != null) ifaceMappings.put(im.getNameAsString() + "/" + im.getParameters().size(), im);
                    }
                }
                for (MethodDeclaration m : t.getMethods()) {
                    MethodDeclaration source = m;
                    List<String> pre = prefixes;
                    AnnotationExpr ma = mappingAnn(m);
                    if (ma == null) {
                        MethodDeclaration im = ifaceMappings.get(m.getNameAsString() + "/" + m.getParameters().size());
                        if (im == null) continue;
                        source = im;
                        ma = mappingAnn(im);
                        if (!ifacePrefixes.isEmpty() && prefixes.equals(List.of(""))) pre = ifacePrefixes;
                    }
                    String verb = MAPPINGS.get(Sources.simple(ma.getNameAsString()));
                    List<String> verbs = new ArrayList<>();
                    if (verb.equals("ANY")) {
                        for (Expression v : Sources.elements(Sources.attr(ma, "method"))) {
                            String s = v.toString();
                            verbs.add(s.substring(s.lastIndexOf('.') + 1));
                        }
                        if (verbs.isEmpty()) verbs.add("ANY");
                    } else verbs.add(verb);
                    List<String> sub = paths(main, ma, source);
                    if (sub.isEmpty()) sub = List.of("");
                    boolean body = classBody || Sources.has(m, "ResponseBody") || Sources.has(source, "ResponseBody")
                            || VIEW_LESS_RETURN.contains(Sources.simple(m.getType()));
                    boolean html = !body && (Sources.simple(m.getType()).equals("String")
                            || Sources.simple(m.getType()).equals("ModelAndView")
                            || Sources.simple(m.getType()).equals("View") || m.getType().isVoidType());
                    for (String p : pre) for (String s : sub) for (String v : verbs) {
                        eps.add(new Endpoint(v, join(p, s), u.module, m, t, html, m.getType(), "annotation"));
                    }
                }
            }
            routerFunctions(main, u, eps);
        }
        return eps;
    }

    private void add(Endpoint e) {
        all.add(e);
        byHandler.computeIfAbsent(e.handler, k -> new ArrayList<>()).add(e);
    }

    public static boolean mappingAnnPublic(MethodDeclaration m) {
        return mappingAnn(m) != null;
    }

    static AnnotationExpr mappingAnn(MethodDeclaration m) {
        for (AnnotationExpr a : m.getAnnotations()) {
            if (MAPPINGS.containsKey(Sources.simple(a.getNameAsString()))) return a;
        }
        return null;
    }

    static List<String> paths(Sources s, AnnotationExpr a, Node ctx) {
        List<String> out = new ArrayList<>();
        if (a == null) return out;
        Expression e = Sources.attr(a, "value");
        if (e == null) e = Sources.attr(a, "path");
        for (Expression x : Sources.elements(e)) {
            String v = s.constant(x, ctx);
            out.add(v == null ? "{*}" : v);
        }
        return out;
    }

    static String join(String a, String b) {
        String x = (a == null ? "" : a) + "/" + (b == null ? "" : b);
        return normPath(x);
    }

    public static String normPath(String p) {
        if (p == null) return "/";
        String x = p.replaceAll("/+", "/");
        if (!x.startsWith("/")) x = "/" + x;
        if (x.length() > 1 && x.endsWith("/")) x = x.substring(0, x.length() - 1);
        // regex constraints in path variables: {id:\d+} -> {id}
        x = x.replaceAll("\\{([A-Za-z0-9_]+):[^}]*}", "{$1}");
        return x;
    }

    /** RouterFunctions: GET("/x", handler::m), route(GET("/x"), handler::m), .GET("/x", handler::m). */
    static void routerFunctions(Sources main, Sources.Unit u, Endpoints eps) {
        for (MethodCallExpr call : u.cu.findAll(MethodCallExpr.class)) {
            String n = call.getNameAsString();
            String verb = switch (n) {
                case "GET", "POST", "PUT", "DELETE", "PATCH" -> n;
                default -> null;
            };
            if (verb == null || call.getArguments().isEmpty()) continue;
            String path = main.constant(call.getArgument(0), call);
            if (path == null) continue;
            MethodReferenceExpr ref = null;
            if (call.getArguments().size() >= 2 && call.getArgument(call.getArguments().size() - 1) instanceof MethodReferenceExpr r) {
                ref = r;
            } else if (call.getParentNode().orElse(null) instanceof MethodCallExpr parent
                    && parent.getNameAsString().equals("route") && parent.getArguments().size() >= 2
                    && parent.getArgument(1) instanceof MethodReferenceExpr r2) {
                ref = r2;
            }
            if (ref == null) continue;
            String prefix = nestPrefix(main, call);
            MethodDeclaration handler = resolveRef(main, ref, call);
            if (handler == null) continue;
            TypeDeclaration<?> owner = handler.findAncestor(TypeDeclaration.class).orElse(null);
            eps.add(new Endpoint(verb, join(prefix, path), u.module, handler, owner, false, handler.getType(), "router"));
        }
    }

    static String nestPrefix(Sources main, Node n) {
        StringBuilder sb = new StringBuilder();
        Node p = n.getParentNode().orElse(null);
        while (p != null) {
            if (p instanceof MethodCallExpr m && (m.getNameAsString().equals("nest") || m.getNameAsString().equals("path"))
                    && !m.getArguments().isEmpty()) {
                Expression a0 = m.getArgument(0);
                if (a0 instanceof MethodCallExpr pm && pm.getNameAsString().equals("path") && !pm.getArguments().isEmpty()) a0 = pm.getArgument(0);
                String v = main.constant(a0, m);
                if (v != null) sb.insert(0, v);
            }
            p = p.getParentNode().orElse(null);
        }
        return sb.toString();
    }

    static MethodDeclaration resolveRef(Sources main, MethodReferenceExpr ref, Node ctx) {
        String name = ref.getIdentifier();
        String scope = ref.getScope().toString();
        String typeName = null;
        TypeDeclaration<?> enclosing = ctx.findAncestor(TypeDeclaration.class).orElse(null);
        if (main.type(scope, ctx) != null) typeName = scope;
        else {
            // parameter or field named like the scope
            Optional<MethodDeclaration> encl = ctx.findAncestor(MethodDeclaration.class);
            if (encl.isPresent()) {
                for (Parameter p : encl.get().getParameters()) if (p.getNameAsString().equals(scope)) typeName = Sources.simple(p.getType());
            }
            if (typeName == null && enclosing != null) {
                for (FieldDeclaration f : enclosing.getFields()) for (VariableDeclarator v : f.getVariables())
                    if (v.getNameAsString().equals(scope)) typeName = Sources.simple(v.getType());
            }
        }
        if (typeName == null) return null;
        TypeDeclaration<?> t = main.type(typeName, ctx);
        if (t == null) return null;
        for (MethodDeclaration m : t.getMethodsByName(name)) return m;
        return null;
    }

    // ------------------------------------------------------------------ response type helpers

    public static final Set<String> WRAPPERS = Set.of("ResponseEntity", "HttpEntity", "Mono", "Optional", "CompletableFuture",
            "DeferredResult", "Callable", "CompletionStage", "EntityModel", "Single", "Maybe");
    public static final Set<String> COLLECTIONS = Set.of("List", "Set", "Collection", "Iterable", "Flux", "ArrayList",
            "LinkedList", "HashSet", "SortedSet", "TreeSet", "Stream", "CollectionModel", "Observable", "Flowable");

    /** Unwraps ResponseEntity/Mono/Optional and marks collections: returns (simple type name, depth of []) */
    public static Map.Entry<Type, Integer> unwrap(Type t) {
        int arr = 0;
        Type cur = t;
        for (int guard = 0; guard < 8; guard++) {
            if (cur.isArrayType()) {
                arr++;
                cur = cur.asArrayType().getComponentType();
                continue;
            }
            if (cur instanceof ClassOrInterfaceType c) {
                String n = c.getNameAsString();
                List<Type> args = c.getTypeArguments().map(ArrayList<Type>::new).orElse(new ArrayList<>());
                if (WRAPPERS.contains(n) && args.size() == 1) {
                    cur = args.get(0);
                    continue;
                }
                if (COLLECTIONS.contains(n) && args.size() == 1) {
                    arr++;
                    cur = args.get(0);
                    continue;
                }
            }
            break;
        }
        return Map.entry(cur, arr);
    }
}
