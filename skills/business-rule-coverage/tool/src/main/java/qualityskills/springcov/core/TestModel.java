package qualityskills.springcov.core;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.ReturnStmt;

import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * What each test method calls over HTTP and what it asserts about the responses, read from the
 * test source. Clients: REST Assured, MockMvc, WebTestClient, TestRestTemplate/RestTemplate.
 * Helper methods declared in the test sources are inlined (depth 3), so a helper that sends a
 * request or asserts on a response it is given is counted for the calling test.
 */
public final class TestModel {

    public enum Strength {
        NONE, NEGATIVE, LOOSE, PRESENCE, SHAPE, VALUE;

        public boolean atLeast(Strength o) {
            return ordinal() >= o.ordinal();
        }
    }

    public static final class Call {
        public int index;
        public int seq;          // order of calls and assertions within the test
        public String method;
        public String rawPath;
        public String path;      // normalized, unknown parts as {*}
        public int line;
        public String file;
        public String client;
        public String via;       // helper method name when inlined
    }

    public static final class Assertion {
        public int seq;
        public int line;
        public String file;
        public int call = -1;            // index into calls, -1 when not tied to a call
        public String kind;              // status | field | body | whole | db | other
        public String field;             // JSON path for field/whole, normalized ("a.b", "items[].x", "" = root)
        public Strength strength = Strength.NONE;
        public Integer status;           // exact status for kind=status
        public boolean looseStatus;
        public final Set<String> tokens = new LinkedHashSet<>();  // literal values the assertion compares with
        public final Set<String> ignored = new LinkedHashSet<>(); // whole-object comparison: ignored fields
        public String db;                // kind=db: entity or table hint
        public Node node;                // the call that asserts, for checks that need the matcher itself
        public String via;
    }

    public static final class TestCase {
        public String id;        // binary class name # method
        public String cls;
        public String method;
        public String file;
        public int line;
        public final List<Call> calls = new ArrayList<>();
        public final List<Assertion> assertions = new ArrayList<>();
        int seq;

        public List<Assertion> assertionsFor(int call) {
            List<Assertion> out = new ArrayList<>();
            for (Assertion a : assertions) if (a.call == call) out.add(a);
            return out;
        }
    }

    public final List<TestCase> tests = new ArrayList<>();
    public final Sources testSources;
    public final Sources mainSources;   // may be null; used for constants and repository entity types

    static final Set<String> TEST_ANN = Set.of("Test", "ParameterizedTest", "RepeatedTest", "TestTemplate", "TestFactory");
    static final Set<String> VERBS = Set.of("get", "post", "put", "patch", "delete", "head", "options");
    static final Set<String> RA_REQUEST_SIDE = Set.of("given", "when", "with", "spec", "header", "headers", "body",
            "contentType", "accept", "auth", "queryParam", "queryParams", "pathParam", "pathParams", "formParam",
            "formParams", "param", "params", "cookie", "cookies", "log", "filter", "filters", "baseUri", "basePath",
            "port", "multiPart", "urlEncodingEnabled", "relaxedHTTPSValidation", "config", "redirects", "oauth2",
            "preemptive", "basic", "request", "and", "noFilters", "sessionId", "proxy");
    static final Set<String> RA_RESPONSE_SIDE = Set.of("then", "extract", "andReturn", "thenReturn", "statusCode",
            "getStatusCode", "as", "jsonPath", "asString", "prettyPrint", "path", "getBody", "body", "response",
            "statusLine", "getStatusLine", "header", "getHeader", "contentType", "time", "assertThat", "peek");
    static final Set<String> NOT_HTTP_RECEIVER = Set.of("Map", "HashMap", "LinkedHashMap", "TreeMap", "List", "ArrayList",
            "Set", "Properties", "JsonPath", "JsonNode", "ObjectNode", "Optional", "MultiValueMap", "HttpHeaders",
            "Environment", "Headers", "Cookies", "ConcurrentHashMap", "Collection", "Iterator", "String", "Object");
    static final Set<String> REST_TEMPLATE_CALLS = Set.of("getForEntity", "getForObject", "postForEntity", "postForObject",
            "postForLocation", "patchForObject", "exchange", "put", "delete", "headForHeaders", "optionsForAllow");
    static final Set<String> DB_READ = Set.of("findById", "findAll", "findAllById", "findOne", "getById", "getReferenceById",
            "getOne", "count", "existsById", "query", "queryForObject", "queryForList", "queryForMap", "queryForRowSet",
            "queryForStream", "find", "createQuery", "createNativeQuery", "selectOne", "selectList", "fetch", "fetchOne",
            "fetchInto", "selectFrom");
    static final Pattern GETTER = Pattern.compile("^(get|is)([A-Z].*)$");
    static final Set<String> NOT_FIELD_ACCESSORS = Set.of("stream", "size", "length", "toString", "hashCode", "getClass",
            "iterator", "isEmpty", "isPresent", "orElseThrow", "orElse", "get", "toList", "keySet", "values", "entrySet",
            "trim", "toLowerCase", "toUpperCase", "intValue", "longValue", "doubleValue", "join", "block", "blockFirst",
            "blockLast", "collectList", "getFirst", "getLast", "asList");

    /** A value an expression stands for. */
    static final class Binding {
        final String kind;   // response | entity | mvc | status | field | object | text | jsonpath | db
        final int call;
        final String field;
        final String db;

        Binding(String kind, int call, String field, String db) {
            this.kind = kind;
            this.call = call;
            this.field = field == null ? "" : field;
            this.db = db;
        }

        Binding with(String k, String f) {
            return new Binding(k, call, f, db);
        }
    }

    final class Ctx {
        final TestCase tc;
        final Map<String, Binding> vars = new HashMap<>();
        final IdentityHashMap<Node, Binding> exprs;
        final Set<Node> done;
        final Deque<CallableDeclaration<?>> stack;
        final String via;
        final TypeDeclaration<?> owner;
        Binding returned;

        Ctx(TestCase tc, TypeDeclaration<?> owner, String via, Deque<CallableDeclaration<?>> stack) {
            this.tc = tc;
            this.owner = owner;
            this.via = via;
            this.stack = stack;
            this.exprs = new IdentityHashMap<>();
            this.done = Collections.newSetFromMap(new IdentityHashMap<>());
        }
    }

    private TestModel(Sources testSources, Sources mainSources) {
        this.testSources = testSources;
        this.mainSources = mainSources;
    }

    public static TestModel build(Sources testSources, Sources mainSources) {
        TestModel tm = new TestModel(testSources, mainSources);
        Map<String, List<TypeDeclaration<?>>> subclasses = new HashMap<>();
        for (Sources.Unit u : testSources.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                for (String sn : Sources.superNames(t)) subclasses.computeIfAbsent(sn, k -> new ArrayList<>()).add(t);
            }
        }
        for (Sources.Unit u : testSources.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                boolean isAbstract = t instanceof ClassOrInterfaceDeclaration c && (c.isAbstract() || c.isInterface());
                List<TypeDeclaration<?>> runners = new ArrayList<>();
                if (!isAbstract) runners.add(t);
                Deque<String> q = new ArrayDeque<>(List.of(t.getNameAsString()));
                Set<String> seen = new HashSet<>();
                while (!q.isEmpty()) {
                    String n = q.poll();
                    if (!seen.add(n)) continue;
                    for (TypeDeclaration<?> sub : subclasses.getOrDefault(n, List.of())) {
                        if (!(sub instanceof ClassOrInterfaceDeclaration sc && sc.isAbstract())) runners.add(sub);
                        q.add(sub.getNameAsString());
                    }
                }
                for (MethodDeclaration m : t.getMethods()) {
                    if (!isTest(m) || m.getBody().isEmpty()) continue;
                    for (TypeDeclaration<?> runner : runners) {
                        TestCase tc = new TestCase();
                        tc.cls = Sources.binaryName(runner);
                        tc.method = m.getNameAsString();
                        tc.id = tc.cls + "#" + tc.method;
                        tc.file = u.rel;
                        tc.line = Sources.line(m);
                        Ctx ctx = tm.new Ctx(tc, runner, null, new ArrayDeque<>(List.of(m)));
                        tm.analyze(m, ctx);
                        tm.tests.add(tc);
                    }
                }
            }
        }
        return tm;
    }

    static boolean isTest(MethodDeclaration m) {
        for (AnnotationExpr a : m.getAnnotations()) if (TEST_ANN.contains(Sources.simple(a.getNameAsString()))) return true;
        return false;
    }

    // ------------------------------------------------------------------ walking

    void analyze(Node body, Ctx ctx) {
        List<MethodCallExpr> tips = tips(body);
        for (MethodCallExpr tip : tips) processTip(tip, ctx, body);
        // variable copies: Response r2 = r;
    }

    /** Outermost calls of each chain, in source order. */
    static List<MethodCallExpr> tips(Node body) {
        List<MethodCallExpr> out = new ArrayList<>();
        for (MethodCallExpr m : body.findAll(MethodCallExpr.class)) {
            Node p = m.getParentNode().orElse(null);
            if (p instanceof MethodCallExpr pm && pm.getScope().isPresent() && pm.getScope().get() == m) continue;
            if (p instanceof FieldAccessExpr) continue;
            out.add(m);
        }
        out.sort(Comparator.comparing(n -> n.getBegin().get()));
        return out;
    }

    void processTip(MethodCallExpr tip, Ctx ctx, Node body) {
        if (ctx.done.contains(tip)) return;
        ctx.done.add(tip);
        List<MethodCallExpr> chain = chain(tip);
        // nested chains first (arguments), in order; bind lambda parameters of satisfies(...)
        for (MethodCallExpr inner : tips(tip)) {
            if (inner == tip || ctx.done.contains(inner)) continue;
            LambdaExpr lam = inner.findAncestor(LambdaExpr.class).orElse(null);
            if (lam != null && lam.isDescendantOf(tip) && lam.getParentNode().orElse(null) instanceof MethodCallExpr owner
                    && chain.contains(owner)) {
                bindSatisfies(chain, owner, lam, ctx);
            }
            processTip(inner, ctx, body);
        }
        Binding result = analyzeChain(chain, ctx);
        if (result != null) ctx.exprs.put(tip, result);
        // assignments
        Node p = tip.getParentNode().orElse(null);
        while (p instanceof CastExpr || p instanceof EnclosedExpr) p = p.getParentNode().orElse(null);
        if (result != null) {
            if (p instanceof VariableDeclarator v) ctx.vars.put(v.getNameAsString(), result);
            else if (p instanceof AssignExpr a && a.getTarget() instanceof NameExpr n) ctx.vars.put(n.getNameAsString(), result);
            else if (p instanceof AssignExpr a && a.getTarget() instanceof FieldAccessExpr f) ctx.vars.put(f.getNameAsString(), result);
            else if (p instanceof ReturnStmt) ctx.returned = result;
        }
    }

    void bindSatisfies(List<MethodCallExpr> chain, MethodCallExpr owner, LambdaExpr lam, Ctx ctx) {
        if (lam.getParameters().isEmpty()) return;
        MethodCallExpr root = chain.get(0);
        if (!root.getNameAsString().equals("assertThat") || root.getArguments().size() != 1) return;
        Binding subject = bindingOf(root.getArgument(0), ctx);
        if (subject == null) return;
        String n = owner.getNameAsString();
        Binding b = subject;
        if (n.equals("allSatisfy") || n.equals("anySatisfy") || n.equals("noneSatisfy") || n.equals("hasOnlyOneElementSatisfying")) {
            b = subject.with(subject.kind.equals("db") ? "db" : "object", subject.field + "[]");
        }
        ctx.vars.put(lam.getParameter(0).getNameAsString(), b);
    }

    static List<MethodCallExpr> chain(MethodCallExpr tip) {
        LinkedList<MethodCallExpr> out = new LinkedList<>();
        Expression cur = tip;
        while (cur instanceof MethodCallExpr m) {
            out.addFirst(m);
            cur = m.getScope().orElse(null);
            while (cur instanceof EnclosedExpr en) cur = en.getInner();
            while (cur instanceof CastExpr ce) cur = ce.getExpression();
        }
        return out;
    }

    static Expression rootScope(List<MethodCallExpr> chain) {
        Expression s = chain.get(0).getScope().orElse(null);
        while (s instanceof EnclosedExpr en) s = en.getInner();
        while (s instanceof CastExpr c) s = c.getExpression();
        return s;
    }

    Binding bindingOf(Expression e, Ctx ctx) {
        if (e == null) return null;
        while (e instanceof EnclosedExpr en) e = en.getInner();
        while (e instanceof CastExpr c) e = c.getExpression();
        Binding b = ctx.exprs.get(e);
        if (b != null) return b;
        if (e instanceof NameExpr n) return ctx.vars.get(n.getNameAsString());
        if (e instanceof FieldAccessExpr f && f.getScope() instanceof ThisExpr) return ctx.vars.get(f.getNameAsString());
        if (e instanceof MethodCallExpr m && !ctx.done.contains(m)) {
            // a chain inside an expression that was not a tip (for example the scope of a field access)
            List<MethodCallExpr> ch = chain(m);
            ctx.done.add(m);
            Binding r = analyzeChain(ch, ctx);
            if (r != null) ctx.exprs.put(m, r);
            return r;
        }
        return null;
    }

    // ------------------------------------------------------------------ chains

    Binding analyzeChain(List<MethodCallExpr> chain, Ctx ctx) {
        MethodCallExpr first = chain.get(0);
        Expression root = rootScope(chain);
        String firstName = first.getNameAsString();

        // assertion entry points
        if (root == null || isAssertionsClass(root)) {
            if ((firstName.equals("assertThat") || firstName.equals("then") || firstName.equals("assertThatObject")
                    || firstName.equals("assertThatCode")) && first.getArguments().size() == 1 && chain.size() > 1) {
                assertJ(chain, ctx);
                return null;
            }
            if (chain.size() == 1 && junitAssert(first, ctx)) return null;
            if (chain.size() == 1 && firstName.equals("assertThat") && first.getArguments().size() >= 2) {
                hamcrestAssert(first, ctx);
                return null;
            }
            if (firstName.equals("assertAll") || firstName.equals("assertThrows") || firstName.equals("assertDoesNotThrow")) return null;
        }

        Binding cur = root == null ? null : bindingOf(root, ctx);
        int start = 0;
        // helper method declared in the test sources
        if (root == null || root instanceof ThisExpr || (root instanceof NameExpr rn && cur == null)) {
            CallableDeclaration<?> helper = resolveHelper(first, root, ctx);
            if (helper != null) {
                cur = inline(helper, first, ctx);
                start = 1;
            }
        }
        String rootType = root instanceof NameExpr rn2 ? CallGraph.declaredType(rn2.getNameAsString(), first) : null;
        String rootName = root instanceof NameExpr rn3 ? rn3.getNameAsString() : root instanceof FieldAccessExpr rf ? rf.getNameAsString() : "";

        for (int i = start; i < chain.size(); i++) {
            MethodCallExpr link = chain.get(i);
            String n = link.getNameAsString();
            int argc = link.getArguments().size();

            // ---- requests
            if (cur == null || !(cur.kind.equals("response") || cur.kind.equals("mvc") || cur.kind.equals("entity"))
                    || isRequestStart(n)) {
                Call call = requestAt(chain, i, root, rootType, rootName, ctx);
                if (call != null) {
                    String kind = call.client.equals("mockmvc") ? "mvc"
                            : call.client.equals("resttemplate") ? (n.endsWith("ForObject") ? "object" : "entity") : "response";
                    cur = new Binding(kind, call.index, "", null);
                    if (call.client.equals("webtestclient")) cur = new Binding("response", call.index, "", null);
                    continue;
                }
            }
            // ---- database reads in the test
            if (cur == null && DB_READ.contains(n) && looksLikeDb(rootName, rootType)) {
                cur = new Binding("db", -1, "", dbHint(link, rootName, rootType));
                continue;
            }
            if (cur == null) continue;
            cur = responseLink(cur, link, n, argc, ctx);
        }
        return cur;
    }

    static boolean isAssertionsClass(Expression root) {
        String s = root.toString();
        return s.equals("Assertions") || s.equals("Assert") || s.equals("MatcherAssert") || s.equals("BDDAssertions")
                || s.endsWith(".Assertions") || s.endsWith(".Assert") || s.equals("org.junit.Assert");
    }

    static boolean isRequestStart(String n) {
        return n.equals("given") || n.equals("perform") || n.equals("with");
    }

    static boolean looksLikeDb(String name, String type) {
        String s = ((name == null ? "" : name) + " " + (type == null ? "" : type)).toLowerCase(Locale.ROOT);
        return s.contains("repositor") || s.contains("repo ") || s.endsWith("repo") || s.contains("dao")
                || s.contains("mapper") || s.contains("jdbc") || s.contains("entitymanager") || s.contains("dsl")
                || s.equals("em ") || s.startsWith("em ") || s.contains("template") && s.contains("jdbc");
    }

    static final Pattern TABLE = Pattern.compile("(?i)\\b(?:from|update|into|join)\\s+([A-Za-z_][A-Za-z0-9_.]*)");

    String dbHint(MethodCallExpr link, String rootName, String rootType) {
        for (Expression a : link.getArguments()) {
            String sql = a instanceof StringLiteralExpr s ? s.asString() : a instanceof TextBlockLiteralExpr tb ? tb.asString() : null;
            if (sql != null) {
                Matcher m = TABLE.matcher(sql);
                if (m.find()) return "table:" + m.group(1);
            }
            if (a instanceof ClassExpr ce) return "entity:" + Sources.simple(ce.getType());
        }
        String t = rootType != null ? rootType : rootName;
        if (t != null) {
            String e = repositoryEntity(t);
            if (e != null) return "entity:" + e;
            String base = t.replaceAll("(?i)(Repository|Repo|Dao|Mapper)$", "");
            if (!base.isEmpty() && !base.equals(t)) return "entity:" + Character.toUpperCase(base.charAt(0)) + base.substring(1);
        }
        return "db";
    }

    /** Entity type of a Spring Data repository interface declared in main sources (first type argument). */
    public String repositoryEntity(String repoSimple) {
        if (mainSources == null) return null;
        TypeDeclaration<?> t = mainSources.type(repoSimple, null);
        if (!(t instanceof ClassOrInterfaceDeclaration c)) return null;
        for (var ext : c.getExtendedTypes()) {
            if (ext.getNameAsString().endsWith("Repository") && ext.getTypeArguments().isPresent() && !ext.getTypeArguments().get().isEmpty()) {
                return Sources.simple(ext.getTypeArguments().get().get(0));
            }
        }
        return null;
    }

    // ------------------------------------------------------------------ requests

    Call requestAt(List<MethodCallExpr> chain, int i, Expression root, String rootType, String rootName, Ctx ctx) {
        MethodCallExpr link = chain.get(i);
        String n = link.getNameAsString();
        int argc = link.getArguments().size();
        // MockMvc
        if (n.equals("perform") && argc >= 1) {
            MethodCallExpr builder = findBuilder(link.getArgument(0));
            if (builder != null) {
                String verb = builder.getNameAsString();
                String method;
                Expression pathArg;
                if (verb.equals("request") && builder.getArguments().size() >= 2) {
                    method = verbOf(builder.getArgument(0));
                    pathArg = builder.getArgument(1);
                } else if (verb.equals("multipart")) {
                    method = "POST";
                    pathArg = builder.getArgument(builder.getArguments().size() > 1 && !isPathish(builder.getArgument(0)) ? 1 : 0);
                } else {
                    method = verb.toUpperCase(Locale.ROOT);
                    pathArg = builder.getArgument(0);
                }
                return newCall(method, pathArg, builder, "mockmvc", ctx);
            }
            return null;
        }
        // WebTestClient: get().uri("/x")  /  method(HttpMethod.X).uri(...)
        if (n.equals("uri") && argc >= 1 && i > 0) {
            MethodCallExpr prev = chain.get(i - 1);
            String pn = prev.getNameAsString();
            if (VERBS.contains(pn) && prev.getArguments().isEmpty()) return newCall(pn.toUpperCase(Locale.ROOT), link.getArgument(0), link, "webtestclient", ctx);
            if (pn.equals("method") && prev.getArguments().size() == 1) return newCall(verbOf(prev.getArgument(0)), link.getArgument(0), link, "webtestclient", ctx);
        }
        // RestTemplate / TestRestTemplate
        if (REST_TEMPLATE_CALLS.contains(n) && argc >= 1) {
            String t = (rootType == null ? "" : rootType) + " " + rootName;
            boolean template = t.contains("RestTemplate") || t.toLowerCase(Locale.ROOT).contains("resttemplate")
                    || t.toLowerCase(Locale.ROOT).contains("template") && !t.toLowerCase(Locale.ROOT).contains("jdbc");
            if (template && isPathish(link.getArgument(0))) {
                String method = switch (n) {
                    case "getForEntity", "getForObject" -> "GET";
                    case "postForEntity", "postForObject", "postForLocation" -> "POST";
                    case "patchForObject" -> "PATCH";
                    case "put" -> "PUT";
                    case "delete" -> "DELETE";
                    case "headForHeaders" -> "HEAD";
                    case "optionsForAllow" -> "OPTIONS";
                    default -> argc >= 2 ? verbOf(link.getArgument(1)) : "ANY";
                };
                return newCall(method, link.getArgument(0), link, "resttemplate", ctx);
            }
        }
        // REST Assured
        if ((VERBS.contains(n) && argc >= 1) || (n.equals("request") && argc >= 2)) {
            if (rootType != null && NOT_HTTP_RECEIVER.contains(rootType)) return null;
            Expression pathArg = n.equals("request") ? link.getArgument(1) : link.getArgument(0);
            String method = n.equals("request") ? verbOf(link.getArgument(0)) : n.toUpperCase(Locale.ROOT);
            if (!isPathish(pathArg)) return null;
            boolean raShape = false;
            for (int j = 0; j < i; j++) if (RA_REQUEST_SIDE.contains(chain.get(j).getNameAsString())) raShape = true;
            for (int j = i + 1; j < chain.size(); j++) if (RA_RESPONSE_SIDE.contains(chain.get(j).getNameAsString())) raShape = true;
            if (root != null && (root.toString().equals("RestAssured") || root.toString().endsWith(".RestAssured"))) raShape = true;
            Binding rb = root == null ? null : bindingOf(root, ctx);
            if (rb != null) return null; // a call on a response or object: not a request
            String tpl = testSources.template(pathArg, link);
            if (tpl == null && mainSources != null) tpl = mainSources.template(pathArg, link);
            boolean slash = tpl != null && (tpl.startsWith("/") || tpl.startsWith("{*}/") || tpl.matches("^https?://.*"));
            if (raShape || slash) return newCall(method, pathArg, link, "restassured", ctx);
        }
        return null;
    }

    static MethodCallExpr findBuilder(Expression e) {
        for (MethodCallExpr m : e.findAll(MethodCallExpr.class)) {
            String n = m.getNameAsString();
            if ((VERBS.contains(n) || n.equals("multipart")) && !m.getArguments().isEmpty()) return m;
            if (n.equals("request") && m.getArguments().size() >= 2) return m;
        }
        return null;
    }

    static String verbOf(Expression e) {
        String s = e.toString();
        s = s.substring(s.lastIndexOf('.') + 1).replace("\"", "").toUpperCase(Locale.ROOT);
        return VERBS.contains(s.toLowerCase(Locale.ROOT)) ? s : "ANY";
    }

    boolean isPathish(Expression e) {
        if (e instanceof StringLiteralExpr || e instanceof BinaryExpr || e instanceof TextBlockLiteralExpr) return true;
        if (e instanceof NameExpr || e instanceof FieldAccessExpr) {
            String c = testSources.constant(e, e);
            if (c == null && mainSources != null) c = mainSources.constant(e, e);
            if (c != null) return true;
            String t = CallGraph.declaredType(e.toString(), e);
            return t == null || t.equals("String") || t.equals("URI") || t.equals("URL");
        }
        if (e instanceof MethodCallExpr m) {
            String n = m.getNameAsString();
            return n.equals("format") || n.equals("formatted") || n.equals("create") || n.equals("toUriString")
                    || n.equals("url") || n.equals("path") || n.endsWith("Url") || n.endsWith("Path") || n.endsWith("Uri");
        }
        return false;
    }

    /** Path template of an argument; follows String-returning helpers in the test sources (url("/x") -> base + "/x"). */
    String pathTemplate(Expression e, Node at, Map<String, Expression> subst, int depth) {
        if (e == null || depth > 4) return null;
        while (e instanceof EnclosedExpr en) e = en.getInner();
        if (e instanceof NameExpr ne && subst.containsKey(ne.getNameAsString())) {
            return pathTemplate(subst.get(ne.getNameAsString()), at, Map.of(), depth + 1);
        }
        if (e instanceof BinaryExpr b && b.getOperator() == BinaryExpr.Operator.PLUS) {
            String l = pathTemplate(b.getLeft(), at, subst, depth);
            String r = pathTemplate(b.getRight(), at, subst, depth);
            if (l == null && r == null) return null;
            return (l == null ? "{*}" : l) + (r == null ? "{*}" : r);
        }
        if (e instanceof MethodCallExpr m && (m.getScope().isEmpty() || m.getScope().get() instanceof ThisExpr)) {
            TypeDeclaration<?> encl = at.findAncestor(TypeDeclaration.class).orElse(null);
            while (encl != null) {
                for (MethodDeclaration md : encl.getMethodsByName(m.getNameAsString())) {
                    if (md.getParameters().size() != m.getArguments().size() || md.getBody().isEmpty()) continue;
                    List<ReturnStmt> rets = md.findAll(ReturnStmt.class);
                    if (rets.size() != 1 || rets.get(0).getExpression().isEmpty()) continue;
                    Map<String, Expression> sub = new HashMap<>();
                    for (int i = 0; i < md.getParameters().size(); i++) sub.put(md.getParameter(i).getNameAsString(), m.getArgument(i));
                    return pathTemplate(rets.get(0).getExpression().get(), md, sub, depth + 1);
                }
                TypeDeclaration<?> sup = testSources.superType(encl);
                encl = sup != null ? sup : encl.findAncestor(TypeDeclaration.class).orElse(null);
            }
        }
        String tpl = testSources.template(e, at);
        if (tpl == null && mainSources != null) tpl = mainSources.template(e, at);
        return tpl;
    }

    Call newCall(String method, Expression pathArg, Node at, String client, Ctx ctx) {
        Call c = new Call();
        c.index = ctx.tc.calls.size();
        c.method = method;
        String tpl = pathTemplate(pathArg, at, Map.of(), 0);
        c.rawPath = tpl;
        c.path = PathMatch.normalizeCallPath(tpl);
        c.line = Sources.line(at);
        Sources.Unit u = testSources.unitOf(at);
        c.file = u == null ? null : u.rel;
        c.client = client;
        c.via = ctx.via;
        c.seq = ctx.tc.seq++;
        ctx.tc.calls.add(c);
        return c;
    }

    // ------------------------------------------------------------------ response side

    Binding responseLink(Binding cur, MethodCallExpr link, String n, int argc, Ctx ctx) {
        String kind = cur.kind;
        switch (kind) {
            case "response", "entity", "mvc" -> {
                switch (n) {
                    case "then", "assertThat", "and", "extract", "response", "andReturn", "thenReturn", "log", "all",
                         "ifError", "ifValidationFails", "expect", "peek", "prettyPeek", "returnResult", "expectBody" -> {
                        if (n.equals("expectBody") && argc == 1) return cur.with("object", cur.field);
                        return cur;
                    }
                    case "statusCode", "statusLine", "status" -> {
                        if (argc == 0) return cur.with("status", "");
                        statusAssertion(link.getArgument(0), cur.call, link, ctx);
                        return cur;
                    }
                    case "getStatusCode", "getStatusCodeValue", "getStatus", "getStatusLine" -> {
                        return cur.with("status", "");
                    }
                    case "body" -> {
                        if (argc == 0) return cur; // response.body()
                        if (link.getArgument(0) instanceof StringLiteralExpr || isStringy(link.getArgument(0), ctx)) {
                            for (int k = 0; k + 1 < argc; k += 2) {
                                String rawP = constantOrNull(link.getArgument(k));
                                String p = joinPath(cur.field, rawP);
                                fieldAssertion(cur.call, p, rawP, link.getArgument(k + 1), link, ctx);
                            }
                        } else {
                            matcherOnBody(cur.call, cur.field, link.getArgument(0), link, ctx);
                        }
                        return cur;
                    }
                    case "rootPath", "root" -> {
                        return argc == 1 ? cur.with(kind, joinPath("", constantOrNull(link.getArgument(0)))) : cur;
                    }
                    case "noRootPath", "noRoot" -> {
                        return cur.with(kind, "");
                    }
                    case "path", "jsonPath" -> {
                        if (argc == 0) return cur.with("jsonpath", cur.field);
                        if (kind.equals("mvc") && n.equals("jsonPath")) return cur; // handled in andExpect
                        String p = jsonPathToField(constantOrNull(link.getArgument(0)));
                        if (n.equals("jsonPath")) { // WebTestClient expectBody().jsonPath("$.a").isEqualTo(x)
                            return new Binding("wtcpath", cur.call, joinPath(cur.field, p), null);
                        }
                        return cur.with("field", joinPath(cur.field, p));
                    }
                    case "as", "getBody", "getObject", "readEntity" -> {
                        return cur.with("object", cur.field);
                    }
                    case "asString", "asPrettyString", "prettyPrint", "print", "getContentAsString" -> {
                        return cur.with("text", cur.field);
                    }
                    case "getResponse" -> {
                        return cur;
                    }
                    case "header", "headers", "contentType", "cookie", "cookies", "time", "spec", "getHeader",
                         "getHeaders", "expectHeader", "expectCookie" -> {
                        if (argc >= 2 || n.equals("spec") || (n.equals("contentType") && argc == 1)) other(cur.call, link, ctx);
                        return n.startsWith("get") || argc == 1 && !n.equals("contentType") && !n.equals("spec") ? cur.with("other", "") : cur;
                    }
                    case "andExpect", "andExpectAll" -> {
                        for (Expression a : link.getArguments()) mockMvcMatcher(cur.call, a, link, ctx);
                        return cur;
                    }
                    case "expectStatus" -> {
                        return cur.with("wtcstatus", "");
                    }
                    case "expectBodyList" -> {
                        return cur.with("object", cur.field);
                    }
                    case "exchange", "retrieve" -> {
                        return cur;
                    }
                    default -> {
                        return cur;
                    }
                }
            }
            case "wtcstatus" -> {
                Integer code = Http.MATCHER.get(n);
                Assertion a = assertion(cur.call, "status", link, ctx);
                if (code != null) a.status = code;
                else if (n.equals("isEqualTo") && argc == 1) a.status = Http.code(link.getArgument(0));
                else if (n.equals("value") && argc == 1) {
                    MatcherInfo mi = matcher(link.getArgument(0));
                    a.status = Http.code(link.getArgument(0));
                    a.looseStatus = a.status == null;
                } else a.looseStatus = true;
                if (Http.LOOSE_MATCHER.contains(n)) a.looseStatus = true;
                a.strength = a.looseStatus ? Strength.LOOSE : Strength.VALUE;
                return new Binding("response", cur.call, "", null);
            }
            case "wtcpath" -> {
                Strength s = switch (n) {
                    case "isEqualTo", "value" -> Strength.VALUE;
                    case "exists", "isNotEmpty", "hasJsonPath" -> Strength.PRESENCE;
                    case "isEmpty", "doesNotExist", "doesNotHaveJsonPath" -> Strength.VALUE;
                    case "isArray", "isMap", "isBoolean", "isNumber", "isString" -> Strength.SHAPE;
                    default -> Strength.PRESENCE;
                };
                Assertion a = assertion(cur.call, "field", link, ctx);
                a.field = cur.field;
                if (n.equals("value") && argc >= 1) {
                    MatcherInfo mi = matcher(link.getArgument(0));
                    a.strength = mi.strength;
                    a.tokens.addAll(mi.tokens);
                } else {
                    a.strength = s;
                    for (Expression e : link.getArguments()) tokens(e, a.tokens);
                }
                return new Binding("response", cur.call, "", null);
            }
            case "jsonpath" -> {
                if (argc >= 1 && (n.startsWith("get") || n.equals("param"))) {
                    String p = jsonPathToField(constantOrNull(link.getArgument(0)));
                    if (n.equals("getList") || n.equals("getObject") || n.equals("getMap")) return cur.with("object", joinPath(cur.field, p));
                    return cur.with("field", joinPath(cur.field, p));
                }
                if (argc == 0 && n.equals("prettify")) return cur.with("text", cur.field);
                return cur;
            }
            case "object", "field", "db" -> {
                if (argc == 0) {
                    if (n.equals("size") || n.equals("length") || n.equals("count")) return cur.with(kind.equals("db") ? "db" : "size", cur.field);
                    if (n.equals("getFirst") || n.equals("getLast") || n.equals("orElseThrow") || n.equals("get") || n.equals("block")
                            || n.equals("blockFirst") || n.equals("getResponseBody")) {
                        if (n.equals("getFirst") || n.equals("getLast")) return cur.with(kind, cur.field + "[]");
                        return cur;
                    }
                    if (n.equals("returnResult")) return cur;
                    String f = accessor(n);
                    if (f != null) return cur.with(kind.equals("db") ? "db" : "field", joinPath(cur.field, f));
                    return cur;
                }
                if (n.equals("get") && argc == 1) {
                    Expression a0 = link.getArgument(0);
                    if (a0 instanceof IntegerLiteralExpr) return cur.with(kind, cur.field + "[]");
                    String key = constantOrNull(a0);
                    if (key != null) return cur.with(kind.equals("db") ? "db" : "field", joinPath(cur.field, key));
                }
                if ((n.equals("getString") || n.equals("getInt") || n.equals("getLong") || n.equals("getObject")
                        || n.equals("getBoolean") || n.equals("getBigDecimal") || n.equals("getDouble") || n.equals("getTimestamp")
                        || n.equals("getDate")) && argc >= 1) {
                    String key = constantOrNull(link.getArgument(0));
                    if (key != null) return cur.with(kind.equals("db") ? "db" : "field", joinPath(cur.field, key));
                }
                if (n.equals("isEqualTo") || n.equals("value") || n.equals("consumeWith")) { // WebTestClient expectBody(X).isEqualTo(obj)
                    Assertion a = assertion(cur.call, n.equals("isEqualTo") ? "whole" : "other", link, ctx);
                    a.field = cur.field;
                    a.strength = n.equals("isEqualTo") ? Strength.VALUE : Strength.PRESENCE;
                    for (Expression e : link.getArguments()) tokens(e, a.tokens);
                    return cur;
                }
                if (n.equals("hasSize") && argc == 1) {
                    Assertion a = assertion(cur.call, "field", link, ctx);
                    a.field = cur.field;
                    a.strength = Strength.SHAPE;
                    return cur;
                }
                return cur;
            }
            case "status", "text", "size", "other" -> {
                return cur;
            }
            default -> {
                return cur;
            }
        }
    }

    static String accessor(String n) {
        if (NOT_FIELD_ACCESSORS.contains(n)) return null;
        Matcher m = GETTER.matcher(n);
        if (m.matches()) {
            String rest = m.group(2);
            return Character.toLowerCase(rest.charAt(0)) + rest.substring(1);
        }
        if (Character.isLowerCase(n.charAt(0))) return n; // record accessor
        return null;
    }

    boolean isStringy(Expression e, Ctx ctx) {
        return testSources.constant(e, e) != null;
    }

    String constantOrNull(Expression e) {
        String c = testSources.constant(e, e);
        if (c == null && mainSources != null) c = mainSources.constant(e, e);
        return c;
    }

    /** "$.a.b[0].c" or "a.b[0].c" or "a.b.c" -> "a.b[].c" */
    public static String jsonPathToField(String p) {
        if (p == null) return "?";
        String x = p.trim();
        if (x.startsWith("$")) x = x.substring(1);
        if (x.startsWith(".")) x = x.substring(1);
        x = x.replaceAll("\\[['\"]([^'\"]+)['\"]]", ".$1");
        x = x.replaceAll("\\[[^\\]]*]", "[]");
        x = x.replaceAll("(\\.(flatten|unique|sort|reverse|toList|toSet)\\(\\))+$", "");
        x = x.replaceAll("\\*\\.", ".");
        x = x.replaceAll("\\.?(size|length)\\(\\)$", "");
        x = x.replaceAll("\\.\\.", ".");
        return x;
    }

    public static String joinPath(String a, String b) {
        if (b == null) b = "?";
        b = jsonPathToField(b);
        if (a == null || a.isEmpty()) return b;
        if (b.isEmpty()) return a;
        return b.startsWith("[") ? a + b : a + "." + b;
    }

    Assertion assertion(int call, String kind, Node at, Ctx ctx) {
        Assertion a = new Assertion();
        a.call = call;
        a.kind = kind;
        a.line = Sources.line(at);
        a.node = at;
        Sources.Unit u = testSources.unitOf(at);
        a.file = u == null ? null : u.rel;
        a.via = ctx.via;
        a.seq = ctx.tc.seq++;
        ctx.tc.assertions.add(a);
        return a;
    }

    void statusAssertion(Expression arg, int call, Node at, Ctx ctx) {
        Assertion a = assertion(call, "status", at, ctx);
        a.status = Http.code(arg);
        if (a.status == null) {
            MatcherInfo mi = matcher(arg);
            a.looseStatus = true;
            a.strength = Strength.LOOSE;
            if (mi.strength == Strength.VALUE && mi.tokens.size() == 1) {
                try {
                    a.status = Integer.parseInt(mi.tokens.iterator().next());
                    a.looseStatus = false;
                } catch (NumberFormatException ignored) {
                }
            }
        }
        if (!a.looseStatus) a.strength = Strength.VALUE;
    }

    void fieldAssertion(int call, String path, String rawPath, Expression matcherExpr, Node at, Ctx ctx) {
        Assertion a = assertion(call, "field", at, ctx);
        a.field = path;
        MatcherInfo mi = matcher(matcherExpr);
        a.strength = mi.strength;
        a.tokens.addAll(mi.tokens);
        if (rawPath != null && rawPath.matches(".*(size\\(\\)|length\\(\\)|\\.length)$") && a.strength.atLeast(Strength.LOOSE)) {
            a.strength = Strength.SHAPE; // body("size()", ...) counts elements
        }
    }

    void matcherOnBody(int call, String field, Expression matcherExpr, Node at, Ctx ctx) {
        Assertion a = assertion(call, "body", at, ctx);
        a.field = field;
        MatcherInfo mi = matcher(matcherExpr);
        a.strength = mi.strength;
        a.tokens.addAll(mi.tokens);
    }

    void other(int call, Node at, Ctx ctx) {
        Assertion a = assertion(call, "other", at, ctx);
        a.strength = Strength.PRESENCE;
    }

    void mockMvcMatcher(int call, Expression e, Node at, Ctx ctx) {
        if (!(e instanceof MethodCallExpr m)) {
            other(call, at, ctx);
            return;
        }
        List<MethodCallExpr> ch = chain(m);
        String root = ch.get(0).getNameAsString();
        String last = m.getNameAsString();
        if (root.equals("status")) {
            Assertion a = assertion(call, "status", at, ctx);
            Integer code = Http.MATCHER.get(last);
            if (code != null) a.status = code;
            else if ((last.equals("is") || last.equals("isEqualTo")) && m.getArguments().size() == 1) {
                a.status = Http.code(m.getArgument(0));
                if (a.status == null) {
                    MatcherInfo mi = matcher(m.getArgument(0));
                    if (mi.tokens.size() == 1) try {
                        a.status = Integer.parseInt(mi.tokens.iterator().next());
                    } catch (NumberFormatException ignored) {
                    }
                }
            }
            a.looseStatus = a.status == null;
            a.strength = a.looseStatus ? Strength.LOOSE : Strength.VALUE;
            return;
        }
        if (root.equals("jsonPath") && !ch.get(0).getArguments().isEmpty()) {
            MethodCallExpr jp = ch.get(0);
            String rawJp = constantOrNull(jp.getArgument(0));
            String p = jsonPathToField(rawJp);
            Assertion a = assertion(call, "field", at, ctx);
            a.field = p;
            boolean lengthPath = rawJp != null && rawJp.matches(".*(length\\(\\)|size\\(\\)|\\.length)$");
            if (jp.getArguments().size() >= 2) {
                MatcherInfo mi = matcher(jp.getArgument(1));
                a.strength = mi.strength;
                a.tokens.addAll(mi.tokens);
            } else if (ch.size() > 1) {
                switch (last) {
                    case "value" -> {
                        if (m.getArguments().size() == 1 && m.getArgument(0) instanceof MethodCallExpr mm && isMatcherCall(mm)) {
                            MatcherInfo mi = matcher(mm);
                            a.strength = mi.strength;
                            a.tokens.addAll(mi.tokens);
                        } else {
                            a.strength = Strength.VALUE;
                            for (Expression x : m.getArguments()) tokens(x, a.tokens);
                        }
                    }
                    case "exists", "isNotEmpty", "hasJsonPath", "isNotEmptyArray" -> a.strength = Strength.PRESENCE;
                    case "doesNotExist", "isEmpty", "doesNotHaveJsonPath" -> a.strength = Strength.VALUE;
                    case "isArray", "isMap", "isBoolean", "isNumber", "isString" -> a.strength = Strength.SHAPE;
                    case "isTrue", "isFalse" -> a.strength = Strength.VALUE;
                    default -> a.strength = Strength.PRESENCE;
                }
            }
            if (lengthPath && a.strength.atLeast(Strength.LOOSE)) a.strength = Strength.SHAPE;
            return;
        }
        if (root.equals("content")) {
            if (last.equals("json") || last.equals("string") || last.equals("xml") || last.equals("bytes")) {
                Assertion a = assertion(call, "body", at, ctx);
                a.field = "";
                if (!m.getArguments().isEmpty() && m.getArgument(0) instanceof MethodCallExpr mm && isMatcherCall(mm)) {
                    MatcherInfo mi = matcher(mm);
                    a.strength = mi.strength;
                    a.tokens.addAll(mi.tokens);
                } else {
                    a.strength = Strength.VALUE;
                    for (Expression x : m.getArguments()) {
                        String c = constantOrNull(x);
                        if (c != null && last.equals("json")) jsonKeys(c, a);
                        tokens(x, a.tokens);
                    }
                }
            } else other(call, at, ctx);
            return;
        }
        Assertion o = assertion(call, "other", at, ctx);
        o.strength = Strength.PRESENCE;
        if (root.equals("model") || root.equals("view") || root.equals("flash") || root.equals("header") || root.equals("redirectedUrl")) {
            o.strength = Strength.VALUE;
            for (MethodCallExpr x : ch) for (Expression a : x.getArguments()) tokens(a, o.tokens);
        }
    }

    /** content().json("{\"a\":1,\"b\":{\"c\":\"x\"}}") -> field assertions for a, b.c */
    void jsonKeys(String json, Assertion bodyAssertion) {
        try {
            com.fasterxml.jackson.databind.JsonNode node = new com.fasterxml.jackson.databind.ObjectMapper().readTree(json);
            List<String> paths = new ArrayList<>();
            collectJsonPaths(node, "", paths);
            bodyAssertion.ignored.clear();
            bodyAssertion.kind = "json";
            bodyAssertion.tokens.addAll(paths.stream().map(p -> "@" + p).toList());
        } catch (Exception ignored) {
        }
    }

    static void collectJsonPaths(com.fasterxml.jackson.databind.JsonNode n, String prefix, List<String> out) {
        if (n.isObject()) {
            n.fields().forEachRemaining(e -> collectJsonPaths(e.getValue(), prefix.isEmpty() ? e.getKey() : prefix + "." + e.getKey(), out));
        } else if (n.isArray()) {
            for (com.fasterxml.jackson.databind.JsonNode c : n) collectJsonPaths(c, prefix + "[]", out);
            if (n.isEmpty()) out.add(prefix);
        } else out.add(prefix);
    }

    // ------------------------------------------------------------------ matchers

    static final class MatcherInfo {
        Strength strength = Strength.VALUE;
        final Set<String> tokens = new LinkedHashSet<>();
    }

    static final Set<String> VALUE_MATCHERS = Set.of("equalTo", "hasItem", "hasItems", "contains", "containsInAnyOrder",
            "containsString", "startsWith", "endsWith", "equalToIgnoringCase", "equalToCompressingWhiteSpace",
            "equalToIgnoringWhiteSpace", "greaterThan", "greaterThanOrEqualTo", "lessThan", "lessThanOrEqualTo",
            "closeTo", "hasEntry", "hasValue", "nullValue", "matchesPattern", "matchesRegex", "stringContainsInOrder",
            "arrayContaining", "arrayContainingInAnyOrder", "containsStringIgnoringCase", "startsWithIgnoringCase",
            "endsWithIgnoringCase", "comparesEqualTo", "sameInstance", "theInstance", "hasToString", "emptyString",
            "emptyOrNullString", "blankString", "empty", "emptyIterable", "emptyArray", "anEmptyMap", "in", "isIn",
            "samePropertyValuesAs", "hasProperty", "jsonEquals", "hasXPath", "matchesJsonSchema", "matchesJsonSchemaInClasspath");
    static final Set<String> PRESENCE_MATCHERS = Set.of("notNullValue", "anything", "instanceOf", "isA", "any",
            "hasKey", "notNull", "typeCompatibleWith");
    static final Set<String> SHAPE_MATCHERS = Set.of("hasSize", "iterableWithSize", "aMapWithSize", "arrayWithSize",
            "hasLength");
    static final Set<String> LOOSE_MATCHERS = Set.of("anyOf", "oneOf", "isOneOf", "either");
    static final Set<String> WRAP_MATCHERS = Set.of("is", "describedAs", "allOf", "both", "everyItem");

    static boolean isMatcherCall(MethodCallExpr m) {
        String n = m.getNameAsString();
        return VALUE_MATCHERS.contains(n) || PRESENCE_MATCHERS.contains(n) || SHAPE_MATCHERS.contains(n)
                || LOOSE_MATCHERS.contains(n) || WRAP_MATCHERS.contains(n) || n.equals("not");
    }

    MatcherInfo matcher(Expression e) {
        MatcherInfo mi = new MatcherInfo();
        while (e instanceof EnclosedExpr en) e = en.getInner();
        if (!(e instanceof MethodCallExpr m)) {
            // a literal or a variable passed where a matcher or value is expected
            mi.strength = Strength.VALUE;
            tokens(e, mi.tokens);
            return mi;
        }
        String n = m.getNameAsString();
        if (n.equals("is") && m.getArguments().size() == 1) {
            Expression a = m.getArgument(0);
            if (a instanceof MethodCallExpr am && isMatcherCall(am)) return matcher(am);
            mi.strength = Strength.VALUE;
            tokens(a, mi.tokens);
            return mi;
        }
        if (n.equals("allOf") || n.equals("both") || n.equals("describedAs")) {
            Strength best = Strength.NONE;
            for (Expression a : m.getArguments()) {
                if (a instanceof MethodCallExpr am && isMatcherCall(am)) {
                    MatcherInfo x = matcher(am);
                    if (x.strength.ordinal() > best.ordinal()) best = x.strength;
                    mi.tokens.addAll(x.tokens);
                }
            }
            mi.strength = best == Strength.NONE ? Strength.PRESENCE : best;
            return mi;
        }
        if (n.equals("everyItem") && m.getArguments().size() == 1) return matcher(m.getArgument(0));
        if (n.equals("not") && m.getArguments().size() == 1) {
            Expression a = m.getArgument(0);
            if (a instanceof MethodCallExpr am) {
                String an = am.getNameAsString();
                if (an.equals("nullValue") || an.equals("empty") || an.equals("emptyString") || an.equals("emptyOrNullString")
                        || an.equals("blankString") || an.equals("emptyIterable") || an.equals("anEmptyMap")
                        || (an.equals("is") && am.getArguments().size() == 1 && am.getArgument(0) instanceof MethodCallExpr inner
                        && inner.getNameAsString().equals("nullValue"))) {
                    mi.strength = Strength.PRESENCE;
                    return mi;
                }
            }
            mi.strength = Strength.NEGATIVE;
            return mi;
        }
        if (LOOSE_MATCHERS.contains(n)) {
            mi.strength = Strength.LOOSE;
            for (Expression a : m.getArguments()) tokens(a, mi.tokens);
            return mi;
        }
        if (PRESENCE_MATCHERS.contains(n)) {
            mi.strength = Strength.PRESENCE;
            return mi;
        }
        if (SHAPE_MATCHERS.contains(n)) {
            mi.strength = Strength.SHAPE;
            return mi;
        }
        if (VALUE_MATCHERS.contains(n)) {
            mi.strength = Strength.VALUE;
            for (Expression a : m.getArguments()) tokens(a, mi.tokens);
            return mi;
        }
        // unknown method: a custom matcher or a value from a helper; counted as a value check
        mi.strength = Strength.VALUE;
        for (Expression a : m.getArguments()) tokens(a, mi.tokens);
        return mi;
    }

    /** Literal values in an expression: strings, numbers, UPPER_CASE constants (enum names), resolved constants. */
    void tokens(Expression e, Set<String> out) {
        if (e == null) return;
        for (Node n : e.findAll(Node.class)) {
            if (n instanceof StringLiteralExpr s) out.add(s.asString());
            else if (n instanceof TextBlockLiteralExpr t) out.add(t.asString());
            else if (n instanceof IntegerLiteralExpr i) out.add(i.getValue());
            else if (n instanceof LongLiteralExpr l) out.add(l.getValue().replaceAll("[lL]$", ""));
            else if (n instanceof DoubleLiteralExpr d) out.add(d.getValue());
            else if (n instanceof BooleanLiteralExpr b) out.add(String.valueOf(b.getValue()));
            else if (n instanceof FieldAccessExpr f) {
                String c = constantOrNull(f);
                if (c != null) out.add(c);
                String name = f.getNameAsString();
                if (name.matches("[A-Z][A-Z0-9_]+")) out.add(name);
            } else if (n instanceof NameExpr ne) {
                if (n.getParentNode().orElse(null) instanceof FieldAccessExpr) continue;
                String c = constantOrNull(ne);
                if (c != null) out.add(c);
                else if (ne.getNameAsString().matches("[A-Z][A-Z0-9_]+")) out.add(ne.getNameAsString());
            }
        }
    }

    // ------------------------------------------------------------------ assertion libraries

    static final Set<String> ASSERTJ_VALUE = Set.of("isEqualTo", "isEqualToIgnoringCase", "isEqualByComparingTo",
            "isEqualToComparingFieldByField", "isEqualToComparingFieldByFieldRecursively", "containsExactly",
            "containsExactlyInAnyOrder", "containsExactlyElementsOf", "containsExactlyInAnyOrderElementsOf",
            "contains", "containsOnly", "containsAll", "containsAnyOf", "containsSequence", "containsSubsequence",
            "containsEntry", "containsEntries", "containsAllEntriesOf", "containsValue", "startsWith", "endsWith",
            "matches", "isTrue", "isFalse", "isGreaterThan", "isGreaterThanOrEqualTo", "isLessThan",
            "isLessThanOrEqualTo", "isBetween", "isStrictlyBetween", "isCloseTo", "isZero", "isOne", "isPositive",
            "isNegative", "isNotPositive", "isNotNegative", "isIn", "isAfter", "isBefore", "isAfterOrEqualTo",
            "isBeforeOrEqualTo", "isEqualToIgnoringWhitespace", "isEqualToNormalizingWhitespace", "hasValue",
            "containsIgnoringCase", "isSameAs", "isNull", "isEmpty", "isBlank", "isToday", "hasToString",
            "containsPattern", "isSubsetOf", "isEqualToIgnoringNanos", "isEqualToIgnoringSeconds", "hasMessage",
            "hasFieldOrPropertyWithValue", "isEqualToIgnoringNullFields", "isPresent", "contain", "isExactlyInstanceOf");
    static final Set<String> ASSERTJ_PRESENCE = Set.of("isNotNull", "isNotEmpty", "isNotBlank", "isInstanceOf",
            "hasNoNullFieldsOrProperties", "hasFieldOrProperty", "isInstanceOfAny", "doesNotContainNull", "hasAllNullFieldsOrProperties");
    static final Set<String> ASSERTJ_SHAPE = Set.of("hasSize", "hasSizeGreaterThan", "hasSizeGreaterThanOrEqualTo",
            "hasSizeLessThan", "hasSizeLessThanOrEqualTo", "hasSizeBetween", "hasSameSizeAs", "hasLineCount", "hasLength");
    static final Set<String> ASSERTJ_NEGATIVE = Set.of("isNotEqualTo", "doesNotContain", "isNotIn", "isNotSameAs",
            "doesNotContainAnyElementsOf", "doesNotStartWith", "doesNotEndWith", "doesNotMatch", "isNotZero",
            "doesNotContainKey", "doesNotContainEntry", "isNotEqualToIgnoringCase");

    void assertJ(List<MethodCallExpr> chain, Ctx ctx) {
        MethodCallExpr root = chain.get(0);
        Binding subject = bindingOf(root.getArgument(0), ctx);
        List<String> fields = new ArrayList<>();
        boolean recursive = false;
        Set<String> ignored = new LinkedHashSet<>();
        Strength best = Strength.NONE;
        Set<String> toks = new LinkedHashSet<>();
        int line = Sources.line(root);
        Node at = root;
        for (int i = 1; i < chain.size(); i++) {
            MethodCallExpr l = chain.get(i);
            String n = l.getNameAsString();
            if (n.equals("extracting") || n.equals("flatExtracting")) {
                fields.clear();
                for (Expression a : l.getArguments()) {
                    String c = constantOrNull(a);
                    if (c != null) fields.add(c);
                    else if (a instanceof MethodReferenceExpr mr) {
                        String f = accessor(mr.getIdentifier());
                        if (f != null) fields.add(f);
                    } else if (a instanceof LambdaExpr le && le.getExpressionBody().isPresent()
                            && le.getExpressionBody().get() instanceof MethodCallExpr lm && lm.getArguments().isEmpty()) {
                        String f = accessor(lm.getNameAsString());
                        if (f != null) fields.add(f);
                    }
                }
                continue;
            }
            if (n.equals("usingRecursiveComparison") || n.equals("usingFieldByFieldElementComparator")
                    || n.equals("usingRecursiveFieldByFieldElementComparator")) {
                recursive = true;
                continue;
            }
            if (n.startsWith("ignoringFields") || n.equals("ignoringFieldsOfTypes")) {
                for (Expression a : l.getArguments()) {
                    String c = constantOrNull(a);
                    if (c != null) ignored.add(c);
                }
                continue;
            }
            if (n.equals("as") || n.equals("describedAs") || n.equals("withFailMessage") || n.equals("overridingErrorMessage")
                    || n.startsWith("using") || n.equals("asString") || n.equals("asList") || n.equals("first") || n.equals("element")
                    || n.equals("singleElement") || n.equals("last") || n.equals("get") || n.equals("asInstanceOf")) {
                continue;
            }
            Strength s = ASSERTJ_VALUE.contains(n) ? Strength.VALUE : ASSERTJ_PRESENCE.contains(n) ? Strength.PRESENCE
                    : ASSERTJ_SHAPE.contains(n) ? Strength.SHAPE : ASSERTJ_NEGATIVE.contains(n) ? Strength.NEGATIVE
                    : (n.equals("satisfies") || n.equals("allSatisfy") || n.equals("anySatisfy") || n.equals("matches")) ? Strength.PRESENCE
                    : null;
            if (s == null) continue;
            if (s.ordinal() > best.ordinal()) best = s;
            for (Expression a : l.getArguments()) if (!(a instanceof LambdaExpr)) tokens(a, toks);
            at = l;
        }
        if (best == Strength.NONE) best = Strength.PRESENCE;
        record(subject, fields, recursive, ignored, best, toks, at, ctx);
    }

    void record(Binding subject, List<String> fields, boolean recursive, Set<String> ignored, Strength strength,
                Set<String> toks, Node at, Ctx ctx) {
        if (subject == null) {
            Assertion a = assertion(-1, "other", at, ctx);
            a.strength = strength;
            a.tokens.addAll(toks);
            return;
        }
        switch (subject.kind) {
            case "status" -> {
                Assertion a = assertion(subject.call, "status", at, ctx);
                for (String t : toks) {
                    try {
                        a.status = Integer.parseInt(t);
                    } catch (NumberFormatException ignoredEx) {
                        Integer c = Http.STATUS.get(t);
                        if (c != null) a.status = c;
                    }
                }
                a.looseStatus = a.status == null || strength != Strength.VALUE;
                a.strength = a.looseStatus ? Strength.LOOSE : Strength.VALUE;
            }
            case "db" -> {
                if (fields.isEmpty()) fields = List.of(subject.field);
                for (String f : fields) {
                    Assertion a = assertion(-1, "db", at, ctx);
                    a.db = subject.db;
                    a.field = joinPath(subject.field.equals(f) ? "" : subject.field, f);
                    a.strength = strength;
                    a.tokens.addAll(toks);
                }
            }
            case "text" -> {
                Assertion a = assertion(subject.call, "body", at, ctx);
                a.field = subject.field;
                a.strength = strength;
                a.tokens.addAll(toks);
            }
            case "object", "response", "entity" -> {
                if (!fields.isEmpty()) {
                    for (String f : fields) {
                        Assertion a = assertion(subject.call, "field", at, ctx);
                        a.field = joinPath(subject.field, f);
                        a.strength = strength;
                        a.tokens.addAll(toks);
                    }
                } else if (strength == Strength.VALUE) {
                    Assertion a = assertion(subject.call, "whole", at, ctx);
                    a.field = subject.field;
                    a.strength = strength;
                    a.ignored.addAll(ignored);
                    a.tokens.addAll(toks);
                } else {
                    Assertion a = assertion(subject.call, "field", at, ctx);
                    a.field = subject.field;
                    a.strength = strength;
                    a.tokens.addAll(toks);
                }
            }
            case "field", "size" -> {
                List<String> fs = fields.isEmpty() ? List.of("") : fields;
                for (String f : fs) {
                    Assertion a = assertion(subject.call, "field", at, ctx);
                    a.field = joinPath(subject.field, f);
                    a.strength = subject.kind.equals("size") && strength == Strength.VALUE ? Strength.SHAPE : strength;
                    a.tokens.addAll(toks);
                }
            }
            default -> {
                Assertion a = assertion(subject.call, "other", at, ctx);
                a.strength = strength;
                a.tokens.addAll(toks);
            }
        }
    }

    boolean junitAssert(MethodCallExpr m, Ctx ctx) {
        String n = m.getNameAsString();
        int argc = m.getArguments().size();
        switch (n) {
            case "assertEquals", "assertIterableEquals", "assertArrayEquals", "assertLinesMatch", "assertSame" -> {
                if (argc < 2) return true;
                Expression exp = m.getArgument(0);
                Expression act = m.getArgument(1);
                Binding b = bindingOf(act, ctx);
                Binding be = bindingOf(exp, ctx);
                if (b == null && be != null) { // assertEquals(actual, expected) written the other way round
                    Expression t = exp;
                    exp = act;
                    act = t;
                    b = be;
                }
                Set<String> toks = new LinkedHashSet<>();
                tokens(exp, toks);
                record(b, List.of(), false, Set.of(), Strength.VALUE, toks, m, ctx);
                return true;
            }
            case "assertNotEquals", "assertNotSame" -> {
                if (argc < 2) return true;
                record(bindingOf(m.getArgument(1), ctx), List.of(), false, Set.of(), Strength.NEGATIVE, Set.of(), m, ctx);
                return true;
            }
            case "assertNull" -> {
                if (argc < 1) return true;
                record(bindingOf(m.getArgument(0), ctx), List.of(), false, Set.of(), Strength.VALUE, Set.of("null"), m, ctx);
                return true;
            }
            case "assertNotNull", "assertInstanceOf" -> {
                if (argc < 1) return true;
                Expression x = n.equals("assertInstanceOf") && argc >= 2 ? m.getArgument(1) : m.getArgument(0);
                record(bindingOf(x, ctx), List.of(), false, Set.of(), Strength.PRESENCE, Set.of(), m, ctx);
                return true;
            }
            case "assertTrue", "assertFalse" -> {
                if (argc < 1) return true;
                Expression cond = m.getArgument(0);
                Set<String> toks = new LinkedHashSet<>();
                tokens(cond, toks);
                List<Binding> subjects = new ArrayList<>();
                Binding direct = bindingOf(cond, ctx);
                if (direct != null) subjects.add(direct);
                else {
                    for (Node x : cond.findAll(Node.class)) {
                        if (x instanceof Expression ex && x != cond) {
                            Binding bb = ctx.exprs.get(ex);
                            if (bb == null && ex instanceof NameExpr ne) bb = ctx.vars.get(ne.getNameAsString());
                            if (bb != null) subjects.add(bb);
                        }
                    }
                }
                if (subjects.isEmpty()) record(null, List.of(), false, Set.of(), Strength.VALUE, toks, m, ctx);
                for (Binding b : subjects) record(b, List.of(), false, Set.of(), Strength.VALUE, toks, m, ctx);
                return true;
            }
            case "fail" -> {
                return true;
            }
            default -> {
                return false;
            }
        }
    }

    void hamcrestAssert(MethodCallExpr m, Ctx ctx) {
        int argc = m.getArguments().size();
        Expression actual = m.getArgument(argc - 2);
        Expression mat = m.getArgument(argc - 1);
        MatcherInfo mi = matcher(mat);
        record(bindingOf(actual, ctx), List.of(), false, Set.of(), mi.strength, mi.tokens, m, ctx);
    }

    // ------------------------------------------------------------------ helpers in test sources

    CallableDeclaration<?> resolveHelper(MethodCallExpr call, Expression scope, Ctx ctx) {
        String name = call.getNameAsString();
        if (VERBS.contains(name) || name.equals("given") || name.equals("when") || name.startsWith("assert")) return null;
        int argc = call.getArguments().size();
        List<TypeDeclaration<?>> owners = new ArrayList<>();
        if (scope == null || scope instanceof ThisExpr) {
            TypeDeclaration<?> t = ctx.owner;
            Set<String> seen = new HashSet<>();
            while (t != null && seen.add(t.getNameAsString())) {
                owners.add(t);
                t = testSources.superType(t);
            }
            TypeDeclaration<?> encl = call.findAncestor(TypeDeclaration.class).orElse(null);
            while (encl != null) {
                owners.add(encl);
                TypeDeclaration<?> s = testSources.superType(encl);
                if (s != null) owners.add(s);
                encl = encl.findAncestor(TypeDeclaration.class).orElse(null);
            }
            // static imports from test sources
            call.findCompilationUnit().ifPresent(cu -> cu.getImports().forEach(imp -> {
                if (imp.isStatic()) {
                    String nm = imp.getNameAsString();
                    String owner = imp.isAsterisk() ? nm : nm.substring(0, Math.max(0, nm.lastIndexOf('.')));
                    TypeDeclaration<?> td = testSources.typesByFqcn.get(owner);
                    if (td != null && (imp.isAsterisk() || nm.endsWith("." + name))) owners.add(td);
                }
            }));
        } else if (scope instanceof NameExpr ne) {
            String type = CallGraph.declaredType(ne.getNameAsString(), call);
            if (type == null && Character.isUpperCase(ne.getNameAsString().charAt(0))) type = ne.getNameAsString();
            if (type != null) {
                TypeDeclaration<?> t = testSources.type(type, call);
                if (t != null) owners.add(t);
            }
        }
        for (TypeDeclaration<?> t : owners) {
            for (MethodDeclaration md : t.getMethodsByName(name)) {
                if (md.getParameters().size() == argc && md.getBody().isPresent() && !isTest(md)) return md;
            }
        }
        return null;
    }

    Binding inline(CallableDeclaration<?> helper, MethodCallExpr call, Ctx ctx) {
        if (ctx.stack.size() > 3 || ctx.stack.contains(helper)) return null;
        Deque<CallableDeclaration<?>> st = new ArrayDeque<>(ctx.stack);
        st.push(helper);
        Ctx sub = new Ctx(ctx.tc, ctx.owner, ctx.via == null ? helper.getNameAsString() : ctx.via, st);
        for (int i = 0; i < helper.getParameters().size() && i < call.getArguments().size(); i++) {
            Binding b = bindingOf(call.getArgument(i), ctx);
            if (b != null) sub.vars.put(helper.getParameter(i).getNameAsString(), b);
        }
        if (helper instanceof MethodDeclaration md && md.getBody().isPresent()) analyze(md.getBody().get(), sub);
        return sub.returned;
    }
}
