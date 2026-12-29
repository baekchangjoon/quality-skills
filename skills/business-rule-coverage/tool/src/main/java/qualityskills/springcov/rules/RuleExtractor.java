package qualityskills.springcov.rules;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.NodeList;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.*;
import qualityskills.springcov.core.*;

import java.util.*;

/** Finds business rules in main sources and works out the error response each one produces. */
public final class RuleExtractor {

    final Sources main;
    final Endpoints endpoints;
    final CallGraph graph;
    final SpringProps props;
    final IdentityHashMap<CallableDeclaration<?>, Set<Endpoints.Endpoint>> reachedBy = new IdentityHashMap<>();
    final Set<CallableDeclaration<?>> nonHttpReach = Collections.newSetFromMap(new IdentityHashMap<>());
    final List<Handler> handlers = new ArrayList<>();
    public final List<Rule> rules = new ArrayList<>();

    static final Set<String> NON_HTTP_ENTRY = Set.of("KafkaListener", "RabbitListener", "JmsListener", "Scheduled",
            "EventListener", "TransactionalEventListener", "SqsListener", "StreamListener", "PostConstruct", "Bean");
    static final Set<String> STARTUP_TYPES = Set.of("Configuration", "AutoConfiguration", "SpringBootApplication");
    static final Set<String> ERROR_SINK_CALLS = Set.of("orElseThrow", "error", "onErrorMap", "onErrorResume", "switchIfEmpty",
            "defer", "orElseGet", "thenThrow", "failedFuture", "completeExceptionally", "failure", "raise", "supplyAsync");
    static final Map<String, String> DEFAULT_MESSAGE = Map.ofEntries(
            Map.entry("NotNull", "must not be null"), Map.entry("NotBlank", "must not be blank"),
            Map.entry("NotEmpty", "must not be empty"), Map.entry("Size", "size must be between"),
            Map.entry("Min", "must be greater than or equal to"), Map.entry("Max", "must be less than or equal to"),
            Map.entry("Positive", "must be greater than 0"), Map.entry("PositiveOrZero", "must be greater than or equal to 0"),
            Map.entry("Negative", "must be less than 0"), Map.entry("NegativeOrZero", "must be less than or equal to 0"),
            Map.entry("Email", "must be a well-formed email address"), Map.entry("Pattern", "must match"),
            Map.entry("Past", "must be a past date"), Map.entry("Future", "must be a future date"),
            Map.entry("PastOrPresent", "must be a date in the past or in the present"),
            Map.entry("FutureOrPresent", "must be a date in the present or in the future"),
            Map.entry("DecimalMin", "must be greater than"), Map.entry("DecimalMax", "must be less than"),
            Map.entry("Digits", "numeric value out of bounds"), Map.entry("AssertTrue", "must be true"),
            Map.entry("AssertFalse", "must be false"), Map.entry("Null", "must be null"),
            Map.entry("Length", "length must be between"), Map.entry("Range", "must be between"),
            Map.entry("URL", "must be a valid URL"));

    /** An @ExceptionHandler method. */
    static final class Handler {
        MethodDeclaration method;
        TypeDeclaration<?> owner;
        boolean advice;
        final List<String> handled = new ArrayList<>();
        final Set<String> assignableTypes = new HashSet<>();
        final List<String> basePackages = new ArrayList<>();
        Integer status;
        boolean statusFromException;
        boolean multipleStatus;
        boolean exposesMessage;
        boolean exposesFieldNames;
        final Set<String> exposedGetters = new HashSet<>();
        String module;

        String id() {
            return Sources.binaryName(owner) + "#" + method.getNameAsString();
        }
    }

    public RuleExtractor(Sources main, Endpoints endpoints, CallGraph graph, SpringProps props) {
        this.main = main;
        this.endpoints = endpoints;
        this.graph = graph;
        this.props = props;
    }

    public List<Rule> run() {
        for (Endpoints.Endpoint e : endpoints.all) {
            List<CallableDeclaration<?>> starts = new ArrayList<>(List.of(e.handler));
            // @ModelAttribute / @InitBinder methods run before every handler of their controller
            if (e.controller != null) {
                for (MethodDeclaration m : e.controller.getMethods()) {
                    if (Sources.has(m, "ModelAttribute", "InitBinder")) starts.add(m);
                }
            }
            for (CallableDeclaration<?> s : starts) {
                for (CallableDeclaration<?> c : graph.reachable(s, 10).keySet()) {
                    reachedBy.computeIfAbsent(c, k -> new LinkedHashSet<>()).add(e);
                }
            }
        }
        for (Sources.Unit u : main.units) {
            for (MethodDeclaration m : u.cu.findAll(MethodDeclaration.class)) {
                for (AnnotationExpr a : m.getAnnotations()) {
                    if (NON_HTTP_ENTRY.contains(Sources.simple(a.getNameAsString()))) nonHttpReach.addAll(graph.reachable(m, 10).keySet());
                }
            }
        }
        collectHandlers();
        for (Sources.Unit u : main.units) {
            for (ThrowStmt t : u.cu.findAll(ThrowStmt.class)) throwRule(u, t);
            for (ObjectCreationExpr oc : u.cu.findAll(ObjectCreationExpr.class)) creationRule(u, oc);
            for (MethodReferenceExpr mr : u.cu.findAll(MethodReferenceExpr.class)) refRule(u, mr);
            for (ReturnStmt r : u.cu.findAll(ReturnStmt.class)) responseRule(u, r);
            for (MethodCallExpr mc : u.cu.findAll(MethodCallExpr.class)) sendErrorRule(u, mc);
        }
        validationRules();
        for (Rule r : rules) mapResponse(r);
        distinguish();
        rules.sort(Comparator.comparing((Rule r) -> r.file).thenComparingInt(r -> r.line));
        return rules;
    }

    // ------------------------------------------------------------------ rule sites

    boolean insideHandlerOrTestSupport(Node n) {
        MethodDeclaration m = n.findAncestor(MethodDeclaration.class).orElse(null);
        return m != null && Sources.has(m, "ExceptionHandler");
    }

    Rule newRule(Sources.Unit u, Node at, String kind) {
        Rule r = new Rule();
        r.kind = kind;
        r.file = u.rel;
        r.module = u.module;
        r.line = Sources.line(at);
        r.endLine = Sources.endLine(at);
        r.id = u.rel + ":" + r.line;
        CallableDeclaration<?> c = CallGraph.enclosing(at);
        TypeDeclaration<?> t = at.findAncestor(TypeDeclaration.class).orElse(null);
        r.method = (t == null ? "?" : Sources.binaryName(t)) + "#" + (c == null ? "<init>" : c.getNameAsString());
        if (c != null) {
            Set<Endpoints.Endpoint> eps = reachedBy.get(c);
            if (eps != null) r.endpoints.addAll(eps);
            if ((eps == null || eps.isEmpty()) && nonHttpReach.contains(c)) r.nonHttpEntry = true;
        }
        r.condition = guard(at);
        if (r.condition == null && c != null && !c.findAll(ReturnStmt.class).isEmpty()
                && c.findAll(IfStmt.class).stream().anyMatch(i -> Sources.line(i) < Sources.line(at))) {
            r.condition = "(reached when the earlier ifs did not return)";
        }
        guardLines(at, c, r.guardLines);
        r.category = category(at, c, t);
        return r;
    }

    /**
     * Lines a rule's decision is made on: the condition that guards it and the initializers of the local variables
     * that condition reads. The graph step looks up what the bytecode reads on these lines.
     */
    static void guardLines(Node at, CallableDeclaration<?> c, Set<Integer> out) {
        List<Node> guards = new ArrayList<>();
        Node prev = null;
        for (Node n = at; n != null && !(n instanceof CallableDeclaration) && guards.isEmpty(); n = n.getParentNode().orElse(null)) {
            if (n instanceof IfStmt is && prev != null && prev != is.getCondition()) guards.add(is.getCondition());
            else if (n instanceof ConditionalExpr ce && prev != null && prev != ce.getCondition()) guards.add(ce.getCondition());
            else if (n instanceof MethodCallExpr mc && ERROR_SINK_CALLS.contains(mc.getNameAsString()) && mc.getScope().isPresent()
                    && prev != mc.getScope().get()) guards.add(mc.getScope().get());
            prev = n;
        }
        if (guards.isEmpty() && c != null) {
            for (IfStmt is : c.findAll(IfStmt.class)) if (Sources.line(is) < Sources.line(at)) guards.add(is.getCondition());
        }
        if (guards.isEmpty()) guards.add(at);
        for (Node g : guards) {
            addLines(g, out);
            if (c == null) continue;
            Set<String> names = new HashSet<>();
            for (NameExpr ne : g.findAll(NameExpr.class)) names.add(ne.getNameAsString());
            for (VariableDeclarator v : c.findAll(VariableDeclarator.class)) {
                if (names.contains(v.getNameAsString()) && Sources.line(v) <= Sources.line(at)) v.getInitializer().ifPresent(i -> addLines(i, out));
            }
        }
    }

    private static void addLines(Node n, Set<Integer> out) {
        for (int l = Sources.line(n); l <= Sources.endLine(n); l++) out.add(l);
    }

    String category(Node at, CallableDeclaration<?> c, TypeDeclaration<?> t) {
        if (at.findAncestor(CatchClause.class).isPresent()) return "translation";
        Node p = t;
        while (p != null) {
            if (p instanceof TypeDeclaration<?> td) {
                for (AnnotationExpr a : td.getAnnotations()) if (STARTUP_TYPES.contains(Sources.simple(a.getNameAsString()))) return "startup";
            }
            p = p.getParentNode().orElse(null);
        }
        if (c instanceof MethodDeclaration md && Sources.has(md, "Bean", "PostConstruct")) return "startup";
        if (c instanceof ConstructorDeclaration && t != null && Sources.has(t, "Component", "Service", "Repository",
                "Controller", "RestController", "Configuration", "ControllerAdvice", "RestControllerAdvice")) return "startup";
        if (c instanceof MethodDeclaration md && md.getBody().isPresent()) {
            NodeList<Statement> st = md.getBody().get().getStatements();
            if (st.size() == 1 && st.get(0) instanceof ThrowStmt) return "default";
        }
        if (at.findAncestor(SwitchEntry.class).map(se -> se.getLabels().isEmpty()).orElse(false)
                && at.findAncestor(IfStmt.class).isEmpty()) return "default";
        return "guard";
    }

    /** The if-condition (or ternary) that guards a node, shortened. */
    static String guard(Node at) {
        Node n = at;
        Node prev = null;
        while (n != null && !(n instanceof CallableDeclaration)) {
            if (n instanceof IfStmt is && prev != null && prev != is.getCondition()) {
                String c = is.getCondition().toString();
                boolean elseBranch = is.getElseStmt().map(e -> e == finalPrev(is, at)).orElse(false);
                c = (elseBranch ? "!(" + c + ")" : c);
                return c.length() > 160 ? c.substring(0, 157) + "..." : c;
            }
            if (n instanceof ConditionalExpr ce && prev != null && prev != ce.getCondition()) {
                String c = ce.getCondition().toString();
                return c.length() > 160 ? c.substring(0, 157) + "..." : c;
            }
            if (n instanceof MethodCallExpr mc && ERROR_SINK_CALLS.contains(mc.getNameAsString()) && prev != null && prev != mc.getScope().orElse(null)) {
                return mc.getNameAsString() + "(...)";
            }
            prev = n;
            n = n.getParentNode().orElse(null);
        }
        return null;
    }

    private static Node finalPrev(IfStmt is, Node at) {
        Node n = at;
        while (n != null && n.getParentNode().orElse(null) != is) n = n.getParentNode().orElse(null);
        return n;
    }

    void throwRule(Sources.Unit u, ThrowStmt t) {
        if (insideHandlerOrTestSupport(t)) return;
        Expression e = t.getExpression();
        while (e instanceof EnclosedExpr en) e = en.getInner();
        Rule r;
        if (e instanceof ObjectCreationExpr oc) {
            if (!main.isThrowableName(oc.getType().getNameAsString(), oc)) return;
            r = newRule(u, t, "throw");
            r.exception = oc.getType().getNameAsString();
            argsTokens(r, r.exception, oc.getArguments(), oc);
        } else if (e instanceof MethodCallExpr mc) {
            r = newRule(u, t, "throw");
            factory(r, mc);
        } else {
            return; // rethrow of a caught or stored exception
        }
        Node parentIf = t.getParentNode().orElse(null);
        if (parentIf instanceof IfStmt is && Sources.line(is) == r.line) r.sameLineAsCondition = true;
        rules.add(r);
    }

    void factory(Rule r, MethodCallExpr mc) {
        r.exception = null;
        List<CallableDeclaration<?>> ts = graph.targets(mc.getNameAsString(), mc.getArguments().size(), mc.getScope().orElse(null), mc);
        for (CallableDeclaration<?> c : ts) {
            for (ReturnStmt rs : c.findAll(ReturnStmt.class)) {
                if (rs.getExpression().isPresent() && rs.getExpression().get() instanceof ObjectCreationExpr oc) {
                    r.exception = oc.getType().getNameAsString();
                    argsTokens(r, r.exception, oc.getArguments(), oc);
                }
            }
        }
        if (r.exception == null) r.exception = "?";
        // arguments and receiver of the factory call: ErrorCode.X.exception(), BizException.of("CODE", "msg")
        mc.getScope().ifPresent(s -> literalTokens(s, r));
        for (Expression a : mc.getArguments()) literalTokens(a, r);
        r.notes.add("thrown via factory " + mc.getNameAsString() + "()");
    }

    void creationRule(Sources.Unit u, ObjectCreationExpr oc) {
        Node p = oc.getParentNode().orElse(null);
        while (p instanceof EnclosedExpr || p instanceof CastExpr) p = p.getParentNode().orElse(null);
        if (p instanceof ThrowStmt) return;
        if (insideHandlerOrTestSupport(oc)) return;
        String type = oc.getType().getNameAsString();
        if (!main.isThrowableName(type, oc)) return;
        if (p instanceof ObjectCreationExpr) return;              // cause of another exception
        if (p instanceof ReturnStmt && oc.findAncestor(LambdaExpr.class).isEmpty()
                && oc.findAncestor(MethodDeclaration.class).map(m -> main.isThrowableName(Sources.simple(m.getType()), m)).orElse(false)) {
            return; // factory method body (counted at the throw site)
        }
        boolean inLambda = oc.findAncestor(LambdaExpr.class).isPresent();
        boolean sink = false;
        Node q = oc.getParentNode().orElse(null);
        for (int i = 0; q != null && i < 6; i++, q = q.getParentNode().orElse(null)) {
            if (q instanceof MethodCallExpr mc && ERROR_SINK_CALLS.contains(mc.getNameAsString())) {
                sink = true;
                break;
            }
            if (q instanceof Statement) break;
        }
        if (!inLambda && !sink) return; // created and stored or logged: not a rejection site
        Rule r = newRule(u, oc, inLambda ? "lazy-throw" : "eager-error");
        r.exception = type;
        argsTokens(r, type, oc.getArguments(), oc);
        if (!inLambda) r.notes.add("exception object is built before it is known to be needed: line coverage cannot show that the rule fired");
        rules.add(r);
    }

    void refRule(Sources.Unit u, MethodReferenceExpr mr) {
        if (!mr.getIdentifier().equals("new")) return;
        String type = Sources.simple(mr.getScope().toString());
        if (!main.isThrowableName(type, mr)) return;
        Node p = mr.getParentNode().orElse(null);
        if (!(p instanceof MethodCallExpr mc && ERROR_SINK_CALLS.contains(mc.getNameAsString()))) return;
        Rule r = newRule(u, mr, "lazy-throw");
        r.exception = type;
        argsTokens(r, type, new NodeList<>(), mr);
        rules.add(r);
    }

    static final Set<String> ERROR_BUILDERS = Set.of("badRequest", "notFound", "unprocessableEntity", "unprocessableContent",
            "internalServerError", "status", "forbidden", "unauthorized");

    void responseRule(Sources.Unit u, ReturnStmt rs) {
        if (rs.getExpression().isEmpty() || insideHandlerOrTestSupport(rs)) return;
        Expression e = rs.getExpression().get();
        Integer status = null;
        for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
            String n = mc.getNameAsString();
            String scope = mc.getScope().map(Object::toString).orElse("");
            if (!(scope.endsWith("ResponseEntity") || scope.endsWith("ServerResponse") || scope.endsWith("HttpResponse"))) continue;
            if (!ERROR_BUILDERS.contains(n)) continue;
            status = switch (n) {
                case "badRequest" -> 400;
                case "notFound" -> 404;
                case "unprocessableEntity", "unprocessableContent" -> 422;
                case "internalServerError" -> 500;
                case "status" -> mc.getArguments().isEmpty() ? null : Http.code(mc.getArgument(0));
                default -> null;
            };
            if (status != null) break;
        }
        if (status == null) {
            for (ObjectCreationExpr oc : e.findAll(ObjectCreationExpr.class)) {
                if (!oc.getType().getNameAsString().equals("ResponseEntity")) continue;
                for (Expression a : oc.getArguments()) {
                    Integer c = Http.code(a);
                    if (c != null) status = c;
                }
            }
        }
        if (status == null || status < 400) return;
        if (errorHelperCallSites(u, rs, status)) return;
        Rule r = newRule(u, rs, "error-response");
        for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
            if (Set.of("orElse", "orElseGet", "defaultIfEmpty", "switchIfEmpty").contains(mc.getNameAsString())) r.lineRunsOnSuccess = true;
        }
        if (e.findFirst(ConditionalExpr.class).isPresent()) r.lineRunsOnSuccess = true;
        if (r.lineRunsOnSuccess) {
            r.condition = r.condition == null ? "empty / false branch of the same expression" : r.condition;
            r.notes.add("the error response is built in the same expression as the success response: line coverage cannot show that it fired");
        }
        r.exception = "-";
        r.status = status;
        r.statusSource = "response";
        r.messageVisible = true;
        bodyTokens(e, r);
        rules.add(r);
    }

    void sendErrorRule(Sources.Unit u, MethodCallExpr mc) {
        String n = mc.getNameAsString();
        if (!(n.equals("sendError") || n.equals("setStatusCode") || n.equals("setStatus")) || mc.getArguments().isEmpty()) return;
        if (insideHandlerOrTestSupport(mc)) return;
        if (!n.equals("sendError")) {
            String scope = mc.getScope().map(Object::toString).orElse("");
            if (!scope.toLowerCase(Locale.ROOT).contains("response")) return;
        }
        Integer status = Http.code(mc.getArgument(0));
        if (status == null || status < 400) return;
        if (errorHelperCallSites(u, mc, status)) return;
        Rule r = newRule(u, mc, "error-response");
        r.exception = "-";
        r.status = status;
        r.statusSource = "response";
        r.messageVisible = mc.getArguments().size() > 1 && props.isTrue(u.module, "server.error.include-message");
        for (int i = 1; i < mc.getArguments().size(); i++) literalTokens(mc.getArgument(i), r);
        rules.add(r);
    }

    /**
     * An error response written in a private helper (unauthorized(exchange), badRequest(msg)) is one rule per call site:
     * each call site has its own condition. Returns true when call-site rules were added.
     */
    boolean errorHelperCallSites(Sources.Unit u, Node at, Integer status) {
        MethodDeclaration helper = at.findAncestor(MethodDeclaration.class).orElse(null);
        if (helper == null || Endpoints.mappingAnnPublic(helper) || !helper.isPrivate()) return false;
        TypeDeclaration<?> owner = helper.findAncestor(TypeDeclaration.class).orElse(null);
        if (owner == null) return false;
        List<MethodCallExpr> sites = new ArrayList<>();
        for (MethodCallExpr call : owner.findAll(MethodCallExpr.class)) {
            if (call.getNameAsString().equals(helper.getNameAsString()) && call.getArguments().size() == helper.getParameters().size()
                    && (call.getScope().isEmpty() || call.getScope().get() instanceof ThisExpr)
                    && call.findAncestor(MethodDeclaration.class).orElse(null) != helper) sites.add(call);
        }
        if (sites.isEmpty()) return false;
        for (MethodCallExpr call : sites) {
            Rule r = newRule(u, call, "error-response");
            r.exception = "-";
            r.status = status;
            r.statusSource = "response";
            for (Expression a : call.getArguments()) literalTokens(a, r);
            r.messageVisible = !r.messageTokens.isEmpty();
            r.notes.add("error response written by helper " + helper.getNameAsString() + "() at line " + Sources.line(at));
            rules.add(r);
        }
        return true;
    }

    // ------------------------------------------------------------------ tokens

    /** Assigns constructor arguments to message / code roles using the exception class constructors. */
    void argsTokens(Rule r, String type, NodeList<Expression> args, Node at) {
        TypeDeclaration<?> t = main.type(type, at);
        if (type.equals("ResponseStatusException") || type.endsWith("ErrorResponseException")) {
            if (!args.isEmpty()) {
                Integer c = Http.code(args.get(0));
                if (c != null) {
                    r.status = c;
                    r.statusSource = "exception";
                }
            }
            if (args.size() >= 2) messageTokens(args.get(1), r);
            return;
        }
        if (t == null) { // library exception: message is the first String argument
            for (Expression a : args) {
                if (isStringExpr(a)) {
                    messageTokens(a, r);
                    break;
                }
            }
            return;
        }
        // find the constructor with the same arity; follow super(...) to the library exception
        ConstructorDeclaration ctor = null;
        for (ConstructorDeclaration cd : t.getConstructors()) if (cd.getParameters().size() == args.size()) ctor = cd;
        if (ctor == null) {
            for (Expression a : args) literalTokens(a, r);
            classLevelStatus(r, t);
            return;
        }
        Map<String, String> roles = new HashMap<>(); // param -> message | field:<name>
        for (ExplicitConstructorInvocationStmt sup : ctor.findAll(ExplicitConstructorInvocationStmt.class)) {
            for (int i = 0; i < sup.getArguments().size(); i++) {
                Expression sa = sup.getArguments().get(i);
                for (NameExpr ne : sa.findAll(NameExpr.class)) roles.putIfAbsent(ne.getNameAsString(), "message");
                if (sa instanceof NameExpr ne0) roles.put(ne0.getNameAsString(), sup.getArguments().size() == 1 || i == 0 && isStringParam(ctor, ne0) ? "message" : roles.get(ne0.getNameAsString()));
                if (isStringExpr(sa) && !(sa instanceof NameExpr)) {
                    // super("literal" + x): the literal parts are the message
                    messageTokens(sa, r);
                }
            }
        }
        for (AssignExpr as : ctor.findAll(AssignExpr.class)) {
            if (as.getValue() instanceof NameExpr ne) {
                String target = as.getTarget() instanceof FieldAccessExpr fa ? fa.getNameAsString() : as.getTarget().toString();
                roles.putIfAbsent(ne.getNameAsString(), "field:" + target);
            }
        }
        for (int i = 0; i < args.size(); i++) {
            String pn = ctor.getParameter(i).getNameAsString();
            String role = roles.getOrDefault(pn, "other");
            Expression a = args.get(i);
            if (role.equals("message")) messageTokens(a, r);
            else if (role.startsWith("field:")) {
                r.notes.add("arg " + i + " -> field " + role.substring(6));
                codeTokensFor(a, r, role.substring(6));
            } else literalTokens(a, r);
        }
        classLevelStatus(r, t);
    }

    static boolean isStringParam(ConstructorDeclaration c, NameExpr ne) {
        for (Parameter p : c.getParameters()) if (p.getNameAsString().equals(ne.getNameAsString())) return Sources.simple(p.getType()).equals("String");
        return false;
    }

    void classLevelStatus(Rule r, TypeDeclaration<?> t) {
        for (String anc : main.ancestry(t.getNameAsString(), t)) {
            TypeDeclaration<?> a = main.type(anc, t);
            if (a == null) continue;
            AnnotationExpr rs = Sources.ann(a, "ResponseStatus");
            if (rs != null && r.status == null) {
                Expression v = Sources.attr(rs, "value", "code");
                Integer c = Http.code(v);
                if (c != null) {
                    r.status = c;
                    r.statusSource = "response-status";
                }
                Expression reason = Sources.attr(rs, "reason");
                if (reason != null) messageTokens(reason, r);
            }
            if (anc.equals("ResponseStatusException") || anc.equals("ErrorResponseException")) r.notes.add("extends " + anc);
        }
    }

    boolean isStringExpr(Expression e) {
        if (e instanceof StringLiteralExpr || e instanceof TextBlockLiteralExpr) return true;
        if (e instanceof BinaryExpr b && b.getOperator() == BinaryExpr.Operator.PLUS) return isStringExpr(b.getLeft()) || isStringExpr(b.getRight());
        if (e instanceof MethodCallExpr m && (m.getNameAsString().equals("format") || m.getNameAsString().equals("formatted"))) return true;
        if (e instanceof NameExpr || e instanceof FieldAccessExpr) return main.constant(e, e) != null;
        return false;
    }

    /** Literal fragments of a message expression ("booking " + id + " not found" -> booking, not found). */
    void messageTokens(Expression e, Rule r) {
        String full = main.constant(e, e);
        if (full != null) {
            add(r.messageTokens, full.trim());
            return;
        }
        String tpl = main.template(e, e);
        if (tpl != null) {
            for (String frag : tpl.replaceAll("%[-#+ 0,(]*\\d*(\\.\\d+)?[a-zA-Z]", "{*}").split("\\{\\*}|\\{\\d*}")) {
                String f = frag.trim().replaceAll("[:=,]+$", "").trim();
                if (f.length() >= 4) add(r.messageTokens, f);
            }
        }
        // enum constant or getter passed as the message: ErrorCode.X.getMessage()
        for (FieldAccessExpr fa : e.findAll(FieldAccessExpr.class)) enumTokens(fa, r, true);
    }

    void codeTokensFor(Expression a, Rule r, String field) {
        String c = main.constant(a, a);
        if (c != null) {
            add(r.codeTokens, c);
            return;
        }
        if (a instanceof FieldAccessExpr fa) {
            enumTokens(fa, r, false);
            return;
        }
        if (a instanceof NameExpr ne && ne.getNameAsString().matches("[A-Z][A-Z0-9_]+")) {
            add(r.codeTokens, ne.getNameAsString());
            return;
        }
        literalTokens(a, r);
    }

    /** Strings, UPPER_CASE constants and enum constants in an expression, as code tokens. */
    void literalTokens(Expression e, Rule r) {
        if (e instanceof StringLiteralExpr s) {
            String v = s.asString();
            if (v.matches("[A-Z][A-Z0-9_.-]{2,}") || v.matches("[A-Z]{1,5}-?\\d{2,}")) add(r.codeTokens, v);
            else add(r.messageTokens, v.trim());
            return;
        }
        if (e instanceof FieldAccessExpr fa) {
            enumTokens(fa, r, false);
            return;
        }
        for (FieldAccessExpr fa : e.findAll(FieldAccessExpr.class)) enumTokens(fa, r, false);
        for (StringLiteralExpr s : e.findAll(StringLiteralExpr.class)) {
            if (s == e) continue;
            String v = s.asString();
            if (v.matches("[A-Z][A-Z0-9_.-]{2,}")) add(r.codeTokens, v);
            else if (v.trim().length() >= 4) add(r.messageTokens, v.trim());
        }
    }

    /** ErrorCode.INSUFFICIENT_POINTS -> code token plus the enum constant's own literal arguments and status. */
    void enumTokens(FieldAccessExpr fa, Rule r, boolean asMessage) {
        String name = fa.getNameAsString();
        if (!name.matches("[A-Z][A-Z0-9_]+")) return;
        String owner = Sources.simple(fa.getScope().toString());
        if (owner.equals("HttpStatus")) {
            Integer c = Http.STATUS.get(name);
            if (c != null && r.status == null) {
                r.status = c;
                r.statusSource = "exception";
            }
            return;
        }
        String constant = main.constant(fa, fa);
        if (constant != null) {
            add(asMessage ? r.messageTokens : r.codeTokens, constant);
            return;
        }
        TypeDeclaration<?> t = main.type(owner, fa);
        if (t instanceof EnumDeclaration ed) {
            add(r.codeTokens, name);
            for (EnumConstantDeclaration c : ed.getEntries()) {
                if (!c.getNameAsString().equals(name)) continue;
                for (Expression a : c.getArguments()) {
                    String v = main.constant(a, a);
                    Integer st = Http.code(a);
                    if (st != null && a.toString().contains("HttpStatus")) {
                        if (r.status == null) {
                            r.status = st;
                            r.statusSource = "exception";
                        }
                    } else if (v != null && !(a instanceof IntegerLiteralExpr)) {
                        if (v.matches("[A-Z][A-Z0-9_.-]{2,}") || v.matches("[A-Z]{1,5}-?\\d{2,}")) add(r.codeTokens, v);
                        else add(r.messageTokens, v);
                    } else if (a instanceof IntegerLiteralExpr il) {
                        int n = Integer.parseInt(il.getValue());
                        if (n >= 400 && n < 600 && r.status == null) {
                            r.status = n;
                            r.statusSource = "exception";
                        } else add(r.codeTokens, il.getValue());
                    }
                }
            }
        } else if (Character.isUpperCase(owner.charAt(0))) {
            add(r.codeTokens, name);
        }
    }

    void bodyTokens(Expression e, Rule r) {
        Set<Node> keys = Collections.newSetFromMap(new IdentityHashMap<>());
        for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
            String n = mc.getNameAsString();
            if ((n.equals("of") && mc.getScope().map(s -> s.toString().endsWith("Map")).orElse(false)) || n.equals("entry") || n.equals("put")) {
                for (int i = 0; i < mc.getArguments().size(); i += 2) keys.add(mc.getArgument(i));
            }
        }
        for (StringLiteralExpr s : e.findAll(StringLiteralExpr.class)) {
            if (keys.contains(s)) continue;
            String v = s.asString();
            if (v.matches("[A-Z][A-Z0-9_.-]{2,}")) add(r.codeTokens, v);
            else if (v.trim().length() >= 3) add(r.messageTokens, v.trim());
        }
        for (FieldAccessExpr fa : e.findAll(FieldAccessExpr.class)) enumTokens(fa, r, false);
        r.codeVisible = true;
    }

    static void add(List<String> list, String v) {
        if (v == null) return;
        v = v.trim();
        if (v.isEmpty() || list.contains(v)) return;
        list.add(v);
    }

    // ------------------------------------------------------------------ validation

    static final Set<String> CONSTRAINTS = DEFAULT_MESSAGE.keySet();

    void validationRules() {
        Set<String> customConstraints = new HashSet<>();
        for (Sources.Unit u : main.units) {
            for (AnnotationDeclaration ad : u.cu.findAll(AnnotationDeclaration.class)) {
                if (Sources.has(ad, "Constraint")) customConstraints.add(ad.getNameAsString());
            }
        }
        Set<String> all = new HashSet<>(CONSTRAINTS);
        all.addAll(customConstraints);
        // type -> endpoints that validate it
        Map<TypeDeclaration<?>, List<Endpoints.Endpoint>> validated = new IdentityHashMap<>();
        Map<TypeDeclaration<?>, String> how = new IdentityHashMap<>();
        for (Endpoints.Endpoint e : endpoints.all) {
            boolean validatedClass = Sources.has(e.controller, "Validated");
            for (Parameter p : e.handler.getParameters()) {
                boolean valid = Sources.has(p, "Valid", "Validated");
                if (valid && validatorReplaced(e.controller, p)) {
                    continue; // @InitBinder setValidator(...) replaces Bean Validation for this model attribute
                }
                if (valid) {
                    TypeDeclaration<?> t = main.type(Sources.simple(Endpoints.unwrap(p.getType()).getKey()), p);
                    if (t != null) {
                        collectValidated(t, e, validated, 0);
                        boolean bindingResult = e.handler.getParameters().stream()
                                .anyMatch(q -> Set.of("BindingResult", "Errors").contains(Sources.simple(q.getType())));
                        String mode = bindingResult ? (redirectsOnErrors(e.handler) ? "binding-result-redirect" : "binding-result")
                                : Sources.has(p, "RequestBody") ? "body" : "model";
                        how.putIfAbsent(t, mode);
                    }
                }
                if (validatedClass || valid) {
                    for (AnnotationExpr a : p.getAnnotations()) {
                        String an = Sources.simple(a.getNameAsString());
                        if (!all.contains(an)) continue;
                        Sources.Unit u = main.unitOf(p);
                        Rule r = validationRule(u, a, an, p.getNameAsString());
                        r.endpoints.add(e);
                        r.notes.add("method parameter constraint");
                        r.exception = an;
                        rules.add(r);
                        mapValidation(r, List.of("HandlerMethodValidationException", "ConstraintViolationException"), e);
                    }
                }
            }
        }
        for (Map.Entry<TypeDeclaration<?>, List<Endpoints.Endpoint>> en : validated.entrySet()) {
            TypeDeclaration<?> t = en.getKey();
            List<Map.Entry<String, NodeList<AnnotationExpr>>> props = new ArrayList<>();
            List<Node> nodes = new ArrayList<>();
            if (t instanceof RecordDeclaration rd) {
                for (Parameter p : rd.getParameters()) {
                    props.add(Map.entry(jsonName(p.getNameAsString(), p.getAnnotations()), p.getAnnotations()));
                    nodes.add(p);
                }
            }
            for (TypeDeclaration<?> cur = t; cur != null; cur = main.superType(cur)) {
                for (FieldDeclaration fd : cur.getFields()) {
                    if (fd.isStatic()) continue;
                    for (VariableDeclarator v : fd.getVariables()) {
                        props.add(Map.entry(jsonName(v.getNameAsString(), fd.getAnnotations()), fd.getAnnotations()));
                        nodes.add(fd);
                    }
                }
            }
            for (Map.Entry<String, NodeList<AnnotationExpr>> pe : props) {
                for (AnnotationExpr a : pe.getValue()) {
                    String an = Sources.simple(a.getNameAsString());
                    if (!all.contains(an)) continue;
                    Sources.Unit u = main.unitOf(a);
                    if (rules.stream().anyMatch(x -> x.kind.equals("validation") && x.file.equals(u.rel) && x.line == Sources.line(a)
                            && x.exception.equals(an) && x.field.equals(pe.getKey()))) {
                        // superclass field already listed for another validated subtype: add the endpoints
                        rules.stream().filter(x -> x.kind.equals("validation") && x.file.equals(u.rel) && x.line == Sources.line(a)
                                && x.exception.equals(an)).forEach(x -> en.getValue().forEach(ep -> { if (!x.endpoints.contains(ep)) x.endpoints.add(ep); }));
                        continue;
                    }
                    Rule r = validationRule(u, a, an, pe.getKey());
                    r.endpoints.addAll(en.getValue());
                    r.exception = an;
                    rules.add(r);
                    String kind = how.getOrDefault(t, "body");
                    if (kind.equals("binding-result-redirect")) {
                        r.status = 302;
                        r.statusSource = "handler code (BindingResult, redirect)";
                        r.messageVisible = false;
                        r.notes.add("errors go to a BindingResult and the handler redirects: the response shows nothing about the field");
                        continue;
                    }
                    if (kind.equals("binding-result")) {
                        r.status = 200;
                        r.statusSource = "handler code (BindingResult)";
                        r.messageVisible = true;
                        r.fieldVisible = true;
                        r.notes.add("errors go to a BindingResult: the handler re-renders the form, usually with the field message");
                        continue;
                    }
                    List<String> exs = kind.equals("body") ? List.of("MethodArgumentNotValidException", "WebExchangeBindException")
                            : List.of("BindException", "MethodArgumentNotValidException", "WebExchangeBindException");
                    mapValidation(r, exs, en.getValue().isEmpty() ? null : en.getValue().get(0));
                }
            }
        }
    }

    /** @InitBinder("name") (or unnamed) method that calls setValidator(...) for the parameter's model attribute. */
    static boolean validatorReplaced(TypeDeclaration<?> controller, Parameter p) {
        if (controller == null) return false;
        String attr = p.getNameAsString();
        AnnotationExpr ma = Sources.ann(p, "ModelAttribute");
        Expression mv = Sources.attr(ma, "value", "name");
        if (mv instanceof StringLiteralExpr sl) attr = sl.asString();
        for (MethodDeclaration m : controller.getMethods()) {
            AnnotationExpr ib = Sources.ann(m, "InitBinder");
            if (ib == null || m.findAll(MethodCallExpr.class).stream().noneMatch(c -> c.getNameAsString().equals("setValidator"))) continue;
            List<Expression> names = Sources.elements(Sources.attr(ib, "value"));
            if (names.isEmpty()) return true;
            for (Expression x : names) if (x instanceof StringLiteralExpr sl && sl.asString().equals(attr)) return true;
        }
        return false;
    }

    static boolean redirectsOnErrors(MethodDeclaration h) {
        for (IfStmt is : h.findAll(IfStmt.class)) {
            if (!is.getCondition().toString().contains("hasErrors")) continue;
            for (StringLiteralExpr sl : is.getThenStmt().findAll(StringLiteralExpr.class)) {
                if (sl.asString().startsWith("redirect:")) return true;
            }
        }
        return false;
    }

    void collectValidated(TypeDeclaration<?> t, Endpoints.Endpoint e, Map<TypeDeclaration<?>, List<Endpoints.Endpoint>> out, int depth) {
        List<Endpoints.Endpoint> l = out.computeIfAbsent(t, k -> new ArrayList<>());
        if (!l.contains(e)) l.add(e);
        if (depth > 3) return;
        // cascaded @Valid fields
        List<Map.Entry<com.github.javaparser.ast.type.Type, NodeList<AnnotationExpr>>> fields = new ArrayList<>();
        if (t instanceof RecordDeclaration rd) rd.getParameters().forEach(p -> fields.add(Map.entry(p.getType(), p.getAnnotations())));
        for (FieldDeclaration fd : t.getFields()) fd.getVariables().forEach(v -> fields.add(Map.entry(v.getType(), fd.getAnnotations())));
        for (var f : fields) {
            boolean cascade = f.getValue().stream().anyMatch(a -> Sources.simple(a.getNameAsString()).equals("Valid"));
            if (!cascade) continue;
            TypeDeclaration<?> nt = main.type(Sources.simple(Endpoints.unwrap(f.getKey()).getKey()), t);
            if (nt != null && nt != t) collectValidated(nt, e, out, depth + 1);
        }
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

    Rule validationRule(Sources.Unit u, AnnotationExpr a, String an, String field) {
        Rule r = new Rule();
        r.kind = "validation";
        r.category = "validation";
        r.file = u.rel;
        r.module = u.module;
        r.line = Sources.line(a);
        r.endLine = r.line;
        r.id = u.rel + ":" + r.line + ":" + an;
        TypeDeclaration<?> t = a.findAncestor(TypeDeclaration.class).orElse(null);
        r.method = (t == null ? "?" : Sources.binaryName(t)) + "." + field;
        r.field = field;
        r.member = a.getParentNode().map(p -> p instanceof Parameter q ? q.getNameAsString()
                : p instanceof FieldDeclaration fd ? fd.getVariable(0).getNameAsString() : null).orElse(null);
        r.condition = "@" + an + (a instanceof NormalAnnotationExpr || a instanceof SingleMemberAnnotationExpr ? a.toString().substring(a.toString().indexOf('(')) : "");
        Expression msg = Sources.attr(a, "message");
        String m = msg == null ? null : main.constant(msg, a);
        if (m != null && m.startsWith("{") && m.endsWith("}")) {
            String resolved = props.message(r.module, m.substring(1, m.length() - 1));
            if (resolved != null) add(r.messageTokens, resolved);
            else r.notes.add("message key " + m + " not found in messages.properties / ValidationMessages.properties");
        } else if (m != null) add(r.messageTokens, m);
        else if (DEFAULT_MESSAGE.containsKey(an)) add(r.messageTokens, DEFAULT_MESSAGE.get(an));
        return r;
    }

    void mapValidation(Rule r, List<String> exceptionTypes, Endpoints.Endpoint e) {
        Handler h = null;
        for (String ex : exceptionTypes) {
            h = handlerFor(ex, e);
            if (h != null) break;
        }
        r.statusSource = "default";
        if (h != null && bootProblemDetailsWins(h, r.module)) {
            r.status = 400;
            r.statusSource = "spring-boot problem details";
            r.messageVisible = false;
            r.fieldVisible = false;
            r.notes.add("spring.*.problemdetails.enabled=true: Boot's @Order(0) handler answers before " + h.id()
                    + " and the body only says 'Invalid request content.'");
            return;
        }
        if (h != null) {
            r.handler = h.id();
            r.statusSource = "handler";
            r.status = h.status != null ? h.status : 400;
            r.messageVisible = h.exposesMessage;
            r.fieldVisible = h.exposesFieldNames;
        } else {
            r.status = 400;
            boolean binding = props.isTrue(r.module, "server.error.include-binding-errors");
            r.messageVisible = binding;
            r.fieldVisible = binding;
            if (!binding) r.notes.add("default error response carries no field errors (server.error.include-binding-errors is not 'always')");
        }
    }

    /**
     * With spring.mvc/webflux.problemdetails.enabled=true Boot registers ProblemDetailsExceptionHandler with @Order(0)
     * (unless the app has its own ResponseEntityExceptionHandler bean). It handles Spring's standard exceptions
     * before an unordered application @ControllerAdvice. Controller-local handlers still win.
     */
    boolean bootProblemDetailsWins(Handler h, String module) {
        boolean pd = props.isTrue(module, "spring.mvc.problemdetails.enabled") || props.isTrue(module, "spring.webflux.problemdetails.enabled");
        if (!pd || !h.advice) return false;
        if (Sources.has(h.owner, "Order", "Priority")) return false;
        for (Sources.Unit u : main.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                if (Sources.superNames(t).contains("ResponseEntityExceptionHandler")) return false;
            }
        }
        return true;
    }

    // ------------------------------------------------------------------ exception handlers

    void collectHandlers() {
        for (Sources.Unit u : main.units) {
            for (MethodDeclaration m : u.cu.findAll(MethodDeclaration.class)) {
                AnnotationExpr eh = Sources.ann(m, "ExceptionHandler");
                if (eh == null) continue;
                Handler h = new Handler();
                h.method = m;
                h.module = u.module;
                h.owner = m.findAncestor(TypeDeclaration.class).orElse(null);
                if (h.owner == null) continue;
                AnnotationExpr adv = Sources.ann(h.owner, "ControllerAdvice", "RestControllerAdvice");
                h.advice = adv != null;
                if (adv != null) {
                    for (Expression x : Sources.elements(Sources.attr(adv, "assignableTypes"))) {
                        if (x instanceof ClassExpr ce) h.assignableTypes.add(Sources.simple(ce.getType()));
                    }
                    for (Expression x : Sources.elements(Sources.attr(adv, "basePackages", "value"))) {
                        String c = main.constant(x, x);
                        if (c != null) h.basePackages.add(c);
                    }
                }
                for (Expression x : Sources.elements(Sources.attr(eh, "value", "exception"))) {
                    if (x instanceof ClassExpr ce) h.handled.add(Sources.simple(ce.getType()));
                }
                if (h.handled.isEmpty()) {
                    for (Parameter p : m.getParameters()) {
                        String pt = Sources.simple(p.getType());
                        if (main.isThrowableName(pt, p)) h.handled.add(pt);
                    }
                }
                analyzeHandler(h);
                handlers.add(h);
            }
        }
    }

    void analyzeHandler(Handler h) {
        MethodDeclaration m = h.method;
        AnnotationExpr rs = Sources.ann(m, "ResponseStatus");
        if (rs != null) h.status = Http.code(Sources.attr(rs, "value", "code"));
        Set<Integer> statuses = new TreeSet<>();
        for (MethodCallExpr mc : m.findAll(MethodCallExpr.class)) {
            String n = mc.getNameAsString();
            String scope = mc.getScope().map(Object::toString).orElse("");
            Integer c = null;
            if (scope.endsWith("ResponseEntity") || scope.endsWith("ServerResponse")) {
                c = switch (n) {
                    case "ok" -> 200;
                    case "badRequest" -> 400;
                    case "notFound" -> 404;
                    case "unprocessableEntity", "unprocessableContent" -> 422;
                    case "internalServerError" -> 500;
                    case "status" -> statusArg(mc, h);
                    default -> null;
                };
            } else if (scope.endsWith("ProblemDetail") && (n.equals("forStatus") || n.equals("forStatusAndDetail"))) {
                c = statusArg(mc, h);
            } else if (n.equals("setStatus") && !mc.getArguments().isEmpty()) {
                c = statusArg(mc, h);
            } else if (scope.endsWith("ErrorResponse") && n.equals("create") && mc.getArguments().size() >= 2) {
                c = Http.code(mc.getArgument(1));
            }
            if (c != null) statuses.add(c);
        }
        for (ObjectCreationExpr oc : m.findAll(ObjectCreationExpr.class)) {
            if (oc.getType().getNameAsString().equals("ResponseEntity")) {
                for (Expression a : oc.getArguments()) {
                    Integer c = Http.code(a);
                    if (c != null) statuses.add(c);
                    else if (a.toString().matches(".*\\b(getStatus|getStatusCode|status)\\(\\).*")) h.statusFromException = true;
                }
            }
        }
        if (statuses.isEmpty() && rs == null) {
            // status passed to a helper: return problem(HttpStatus.NOT_FOUND, ...)
            for (FieldAccessExpr fa : m.findAll(FieldAccessExpr.class)) {
                if (Sources.simple(fa.getScope().toString()).equals("HttpStatus")) {
                    Integer c = Http.STATUS.get(fa.getNameAsString());
                    if (c != null) statuses.add(c);
                }
            }
        }
        if (h.status == null && statuses.size() == 1) h.status = statuses.iterator().next();
        if (statuses.size() > 1) h.multipleStatus = true;
        // what the response shows from the exception
        String exParam = m.getParameters().stream().filter(p -> main.isThrowableName(Sources.simple(p.getType()), p))
                .map(p -> p.getNameAsString()).findFirst().orElse(null);
        for (MethodCallExpr mc : m.findAll(MethodCallExpr.class)) {
            String n = mc.getNameAsString();
            if (n.equals("getMessage") || n.equals("getLocalizedMessage") || n.equals("getReason") || n.equals("getDetail")
                    || n.equals("getDefaultMessage") || n.equals("getBody") || n.equals("toString") && mc.getScope().map(s -> s.toString().equals(exParam)).orElse(false)) {
                h.exposesMessage = true;
            }
            if (n.equals("getField") || n.equals("getFieldErrors") || n.equals("getPropertyPath") || n.equals("getObjectName")) h.exposesFieldNames = true;
            if (n.equals("getAllErrors") && m.toString().contains("getField")) h.exposesFieldNames = true;
            if (exParam != null && mc.getScope().map(s -> s.toString().equals(exParam)).orElse(false) && n.startsWith("get")
                    && !n.equals("getMessage") && !n.equals("getLocalizedMessage") && !n.equals("getClass") && !n.equals("getCause")
                    && !n.equals("getStackTrace")) {
                h.exposedGetters.add(Character.toLowerCase(n.charAt(3)) + n.substring(4));
            }
        }
    }

    Integer statusArg(MethodCallExpr mc, Handler h) {
        if (mc.getArguments().isEmpty()) return null;
        Integer c = Http.code(mc.getArgument(0));
        if (c == null && mc.getArgument(0).toString().matches(".*(getStatus|getStatusCode|status|getHttpStatus)\\(\\).*")) h.statusFromException = true;
        return c;
    }

    /** Most specific handler for an exception type thrown under endpoint e (controller-local handlers first). */
    Handler handlerFor(String exception, Endpoints.Endpoint e) {
        List<String> anc = main.ancestry(exception, null);
        Handler best = null;
        int bestScore = Integer.MAX_VALUE;
        for (Handler h : handlers) {
            if (e != null && !h.module.equals(e.module) && !h.module.isEmpty()) continue;
            if (!h.advice) {
                if (e == null || h.owner != e.controller) continue;
            } else if (e != null) {
                if (!h.assignableTypes.isEmpty() && !h.assignableTypes.contains(e.controller.getNameAsString())) continue;
                if (!h.basePackages.isEmpty()) {
                    String pkg = Sources.fqcn(e.controller);
                    if (h.basePackages.stream().noneMatch(pkg::startsWith)) continue;
                }
            }
            for (String handled : h.handled) {
                int d = anc.indexOf(handled);
                if (d < 0) continue;
                int score = d + (h.advice ? 1000 : 0);
                if (score < bestScore) {
                    bestScore = score;
                    best = h;
                }
            }
        }
        return best;
    }

    static final Set<String> CONVERTER_TYPES = Set.of("Formatter", "Converter", "PropertyEditorSupport", "PropertyEditor",
            "Parser", "GenericConverter", "ConditionalGenericConverter");

    boolean bindingConverter(Rule r) {
        String[] parts = r.method.split("#");
        String m = parts.length > 1 ? parts[1] : "";
        if (!(m.equals("parse") || m.equals("convert") || m.equals("setAsText"))) return false;
        TypeDeclaration<?> t = main.typesByFqcn.get(parts[0].replace('$', '.'));
        if (t == null) t = main.type(parts[0].substring(parts[0].lastIndexOf('.') + 1).replaceAll(".*\\$", ""), null);
        if (t == null) return false;
        for (String sn : Sources.superNames(t)) if (CONVERTER_TYPES.contains(sn)) return true;
        return false;
    }

    /** Status from `if (ex instanceof X) status = HttpStatus.Y` in a custom ErrorWebExceptionHandler/ErrorController. */
    Integer customErrorStatus(String module, List<String> ancestry) {
        Integer fallback = null;
        for (TypeDeclaration<?> t : customHandlers(module)) {
            for (IfStmt is : t.findAll(IfStmt.class)) {
                for (InstanceOfExpr io : is.getCondition().findAll(InstanceOfExpr.class)) {
                    String type = Sources.simple(io.getType().asString());
                    if (!ancestry.contains(type)) continue;
                    for (FieldAccessExpr fa : is.getThenStmt().findAll(FieldAccessExpr.class)) {
                        Integer c = Http.STATUS.get(fa.getNameAsString());
                        if (c != null && Sources.simple(fa.getScope().toString()).equals("HttpStatus")) return c;
                    }
                }
            }
        }
        return fallback;
    }

    boolean customHandlerShowsMessage(String module) {
        for (TypeDeclaration<?> t : customHandlers(module)) {
            for (MethodCallExpr mc : t.findAll(MethodCallExpr.class)) {
                if (mc.getNameAsString().equals("getMessage") || mc.getNameAsString().equals("getReason")) return true;
            }
        }
        return false;
    }

    List<TypeDeclaration<?>> customHandlers(String module) {
        List<TypeDeclaration<?>> out = new ArrayList<>();
        for (Sources.Unit u : main.units) {
            if (!u.module.equals(module)) continue;
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                for (String s : Sources.superNames(t)) {
                    if (s.equals("AbstractErrorWebExceptionHandler") || s.equals("ErrorWebExceptionHandler") || s.equals("ErrorController")) out.add(t);
                }
            }
        }
        return out;
    }

    boolean customErrorHandler(String module) {
        for (Sources.Unit u : main.units) {
            if (!u.module.equals(module)) continue;
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                for (String s : Sources.superNames(t)) {
                    if (s.equals("AbstractErrorWebExceptionHandler") || s.equals("ErrorWebExceptionHandler")
                            || s.equals("DefaultErrorAttributes") || s.equals("ErrorController") || s.equals("HandlerExceptionResolver")
                            || s.equals("ResponseEntityExceptionHandler")) return true;
                }
            }
        }
        return false;
    }

    // ------------------------------------------------------------------ response mapping

    void mapResponse(Rule r) {
        if (r.kind.equals("validation") || r.kind.equals("error-response")) {
            finishVisible(r);
            scope(r);
            return;
        }
        Endpoints.Endpoint e = r.endpoints.isEmpty() ? null : r.endpoints.get(0);
        Handler h = r.exception == null || r.exception.equals("?") ? null : handlerFor(r.exception, e);
        if (h != null) {
            r.handler = h.id();
            if (h.status != null && !h.statusFromException) {
                r.status = h.status;
                r.statusSource = "handler";
            } else if (h.statusFromException && r.status != null) {
                r.statusSource = "exception";
            } else if (h.multipleStatus) {
                r.status = null;
                r.statusSource = "handler (several statuses)";
            } else if (r.status == null) r.statusSource = "unknown";
            r.messageVisible = h.exposesMessage;
            r.codeVisible = !h.exposedGetters.isEmpty();
        } else {
            boolean rse = r.exception != null && main.ancestry(r.exception, null).contains("ResponseStatusException");
            boolean pd = props.isTrue(r.module, "spring.mvc.problemdetails.enabled") || props.isTrue(r.module, "spring.webflux.problemdetails.enabled");
            boolean incl = props.isTrue(r.module, "server.error.include-message");
            List<String> anc = r.exception == null ? List.of() : main.ancestry(r.exception, null);
            Integer custom = customErrorStatus(r.module, anc);
            if (bindingConverter(r)) {
                r.status = 400;
                r.statusSource = "binding (type mismatch)";
                r.messageVisible = false;
                r.notes.add("thrown while binding a request value (Formatter/Converter/PropertyEditor): 400, or a form error when the handler takes a BindingResult");
            } else if (custom != null) {
                r.status = custom;
                r.statusSource = "custom-error-handler";
                r.messageVisible = customHandlerShowsMessage(r.module);
            } else if (anc.contains("AuthenticationException") || anc.contains("AccessDeniedException")) {
                r.status = anc.contains("AuthenticationException") ? 401 : 403;
                r.statusSource = "spring-security";
                r.messageVisible = false;
                r.notes.add("Spring Security turns this into " + r.status + " (or a redirect for form login)");
            } else if (customErrorHandler(r.module)) {
                r.statusSource = "custom-error-handler";
                r.messageVisible = true;
                r.notes.add("module has a custom global error handler; status and body read from it are not modelled");
            } else if (rse || r.statusSource != null && r.statusSource.equals("response-status")) {
                if (r.statusSource == null) r.statusSource = "exception";
                r.messageVisible = incl || (rse && pd);
                if (!r.messageVisible) r.notes.add("default error response hides the reason (server.error.include-message is not 'always'"
                        + (rse ? " and problem details are off" : "") + ")");
            } else {
                r.status = 500;
                r.statusSource = "default";
                r.messageVisible = incl;
            }
        }
        finishVisible(r);
        scope(r);
    }

    void finishVisible(Rule r) {
        r.visibleTokens.clear();
        if (r.messageVisible) r.visibleTokens.addAll(r.messageTokens);
        if (r.codeVisible || r.kind.equals("error-response")) r.visibleTokens.addAll(r.codeTokens);
        if (r.fieldVisible && r.field != null) r.visibleTokens.add(r.field);
    }

    void scope(Rule r) {
        if (r.category.equals("translation") || r.category.equals("startup") || r.category.equals("default")) {
            r.inScope = false;
            r.outOfScopeReason = r.category;
        } else if (r.nonHttpEntry) {
            r.inScope = false;
            r.outOfScopeReason = "no HTTP entry (listener/scheduler only)";
        }
    }

    // ------------------------------------------------------------------ distinguishability

    void distinguish() {
        Map<Endpoints.Endpoint, List<Rule>> byEndpoint = new IdentityHashMap<>();
        for (Rule r : rules) for (Endpoints.Endpoint e : r.endpoints) byEndpoint.computeIfAbsent(e, k -> new ArrayList<>()).add(r);
        for (Rule r : rules) {
            if (r.endpoints.isEmpty()) {
                r.distinguishable = r.visibleTokens.isEmpty() ? "unknown" : "token";
                continue;
            }
            Set<Rule> peers = new LinkedHashSet<>(); // in source order, so the report is the same on every run
            for (Endpoints.Endpoint e : r.endpoints) peers.addAll(byEndpoint.getOrDefault(e, List.of()));
            peers.remove(r);
            boolean statusUnique = r.status != null;
            boolean tokenUnique = !r.visibleTokens.isEmpty();
            for (Rule p : peers) {
                if (!p.inScope && !p.category.equals("translation")) continue;
                boolean sameStatus = r.status == null || p.status == null || r.status.equals(p.status);
                if (!sameStatus) continue;
                statusUnique = false;
                if (tokenUnique && sameTokens(r, p)) {
                    tokenUnique = false;
                    r.sameSignatureAs.add(p.id);
                } else if (!tokenUnique) {
                    r.sameSignatureAs.add(p.id);
                }
            }
            r.distinguishable = statusUnique ? "status" : tokenUnique ? "token" : "no";
        }
    }

    /** Two rules look the same to a client when every visible token of one also appears in the other. */
    static boolean sameTokens(Rule a, Rule b) {
        if (b.visibleTokens.isEmpty()) return false;
        for (String t : a.visibleTokens) {
            boolean found = false;
            for (String u : b.visibleTokens) if (t.equalsIgnoreCase(u)) found = true;
            if (!found) return false;
        }
        return true;
    }
}
