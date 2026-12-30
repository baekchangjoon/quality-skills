package qualityskills.springcov.rules;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.*;
import qualityskills.springcov.core.*;

import java.util.*;

/**
 * Finds success rules in the syntax tree. A condition counts when neither side turns the request down and the side taken
 * decides a value in the response body, a stored value, or which rows a list holds (ValueFlow says where a value goes).
 * Only walks over the tree, so the same sources always give the same list.
 */
final class SuccessRules {
    static final Set<String> FILTERS = Set.of("filter", "removeIf", "takeWhile", "dropWhile");
    static final Set<String> FIRST = Set.of("findFirst", "findAny");
    static final Set<String> BOOLEAN_CALLS = Set.of("equals", "equalsIgnoreCase", "contains", "startsWith", "endsWith", "matches",
            "isBefore", "isAfter", "isEmpty", "isBlank", "containsKey", "anyMatch", "allMatch", "noneMatch", "isPresent", "hasText");
    static final Set<String> PRESENCE_CALLS = Set.of("isEmpty", "isBlank", "hasText", "hasLength", "isPresent");
    static final Set<String> FORM_ERRORS = Set.of("rejectValue", "reject", "sendError");
    static final Set<String> ERROR_BUILDERS = Set.of("badRequest", "notFound", "unprocessableEntity", "unprocessableContent",
            "internalServerError");
    /** Syntax nodes to read for one method, an if inside an if read again. 1000 plain ifs need about 40,000, 1000 nested ones about 6 million. */
    static final int METHOD_LIMIT = 10_000_000;

    final Sources main;
    final CallGraph graph;
    final RuleExtractor rejections;
    final int methodLimit;
    final ValueFlow flow;
    final List<SuccessRule> rules = new ArrayList<>();
    final List<SuccessRule.Skipped> skipped = new ArrayList<>();
    private final IdentityHashMap<SuccessRule, Node> nodeOf = new IdentityHashMap<>();
    private final IdentityHashMap<SuccessRule, Expression> condOf = new IdentityHashMap<>();
    private final IdentityHashMap<CallableDeclaration<?>, Boolean> tooLarge = new IdentityHashMap<>();
    private final IdentityHashMap<CallableDeclaration<?>, Direct> direct = new IdentityHashMap<>();
    private final IdentityHashMap<CallableDeclaration<?>, Set<String>> calleeEffects = new IdentityHashMap<>();

    SuccessRules(Sources main, Endpoints eps, CallGraph graph, RuleExtractor rejections, int methodLimit) {
        this.main = main;
        this.graph = graph;
        this.rejections = rejections;
        this.methodLimit = methodLimit;
        this.flow = new ValueFlow(main, eps, graph);
    }

    void run() {
        for (String e : main.parseErrors) {
            int c = e.indexOf(": ");
            skipped.add(new SuccessRule.Skipped(c < 0 ? e : e.substring(0, c), null, "parse error: " + (c < 0 ? "" : e.substring(c + 2))));
        }
        for (Sources.Unit u : main.units) {
            for (IfStmt is : u.cu.findAll(IfStmt.class)) if (readable(u, is)) ifRule(u, is);
            for (ConditionalExpr ce : u.cu.findAll(ConditionalExpr.class)) {
                if (!readable(u, ce) || isErrorResponse(ce.getThenExpr()) || isErrorResponse(ce.getElseExpr())) continue;
                SuccessRule r = add(u, ce, ce.getCondition(), "ternary", flow.sinks(ce));
                if (r != null) for (Expression side : List.of(ce.getThenExpr(), ce.getElseExpr())) literals(r, side);
            }
            for (MethodCallExpr mc : u.cu.findAll(MethodCallExpr.class)) if (FILTERS.contains(mc.getNameAsString()) && readable(u, mc)) filterRule(u, mc);
            for (Expression e : u.cu.findAll(Expression.class)) if (isDecidedValue(e) && readable(u, e)) add(u, e, e, "expression", flow.sinks(e));
        }
        merge();
    }

    /** False inside a method over the limit; the method is then listed as skipped, once. */
    private boolean readable(Sources.Unit u, Node at) {
        CallableDeclaration<?> c = CallGraph.enclosing(at);
        if (c == null || methodLimit <= 0) return true;
        Boolean known = tooLarge.get(c);
        if (known == null) {
            long work = flow.names(c).work;
            known = work > methodLimit;
            tooLarge.put(c, known);
            Set<Endpoints.Endpoint> reach = rejections.reachedBy.get(c);
            if (known && reach != null && !reach.isEmpty()) {
                skipped.add(new SuccessRule.Skipped(u.rel, methodName(at, c), "method too large: " + work + " syntax nodes to read, limit " + methodLimit + " (--success-method-limit)"));
            }
        }
        return !known;
    }

    private static String methodName(Node at, CallableDeclaration<?> c) {
        return Sources.binaryName(at.findAncestor(TypeDeclaration.class).orElseThrow()) + "#" + c.getNameAsString();
    }

    // ------------------------------------------------------------------ what a branch does

    /** What a piece of code does by itself: statements that decide a value with where it goes, and the methods it calls as statements. */
    private static final class Direct {
        final Map<Node, Set<String>> effects = new LinkedHashMap<>();
        final Map<Node, List<CallableDeclaration<?>>> calls = new LinkedHashMap<>();
    }

    private Direct direct(List<? extends Node> code) {
        Direct out = new Direct();
        if (code.isEmpty()) return out;
        CallableDeclaration<?> c = CallGraph.enclosing(code.get(0));
        if (c == null) return out;
        Set<String> declared = new HashSet<>();
        for (Node part : code) for (VariableDeclarator v : part.findAll(VariableDeclarator.class)) declared.add(v.getNameAsString());
        for (Node part : code) for (Node n : part.findAll(Node.class)) {
            Set<String> s = Set.of();
            if (n instanceof AssignExpr as) {
                if (as.getTarget() instanceof NameExpr ne && declared.contains(ne.getNameAsString())) continue;
                s = flow.targetSinks(as.getTarget(), as);
            } else if (n instanceof UnaryExpr ue && ue.getOperator().name().matches(".*(INCREMENT|DECREMENT)")) {
                s = flow.targetSinks(ue.getExpression(), ue);
            } else if (n instanceof ReturnStmt rs && rs.getExpression().isPresent() && lambdaOf(rs) == lambdaOf(part)) {
                if (isErrorResponse(rs.getExpression().get()) || returnsLoopVariable(rs)) continue;
                LambdaExpr l = lambdaOf(rs);
                s = l == null ? flow.returnSinks(c) : flow.sinks(rs.getExpression().get());
            } else if (n instanceof MethodCallExpr mc) {
                String name = mc.getNameAsString();
                String type = mc.getScope().map(x -> graph.typeOf(x, mc)).orElse(null);
                if (ValueFlow.isSetter(mc) && mc.getScope().isPresent()) {
                    s = flow.argumentSinks(mc, mc.getArgument(0));
                } else if (type != null && flow.repositories.contains(type) && ValueFlow.SAVES.contains(name)) {
                    s = Set.of("db:" + type.replaceFirst("Repository$", ""));
                } else if (ValueFlow.MUTATORS.contains(name) && mc.getScope().isPresent()) {
                    s = mc.getArguments().isEmpty() ? flow.scopeSinks(mc.getScope().get(), mc)
                            : flow.argumentSinks(mc, mc.getArgument(mc.getArguments().size() - 1));
                } else if (mc.getParentNode().orElse(null) instanceof ExpressionStmt) {
                    List<CallableDeclaration<?>> t = flow.targets(mc);
                    if (!t.isEmpty()) out.calls.put(mc, t);
                }
            }
            if (!s.isEmpty()) out.effects.put(n, s);
        }
        return out;
    }

    /** Everything a called method does, through the methods it calls in turn; calls in a circle are read once. */
    private Set<String> calleeEffects(CallableDeclaration<?> start) {
        Set<String> known = calleeEffects.get(start);
        if (known != null) return known;
        Set<String> out = new TreeSet<>();
        Set<CallableDeclaration<?>> seen = Collections.newSetFromMap(new IdentityHashMap<>());
        Deque<CallableDeclaration<?>> todo = new ArrayDeque<>(List.of(start));
        seen.add(start);
        while (!todo.isEmpty()) {
            CallableDeclaration<?> c = todo.poll();
            Direct d = direct.get(c);
            if (d == null) {
                d = c instanceof MethodDeclaration md && md.getBody().isPresent() ? direct(List.of(md.getBody().get())) : new Direct();
                direct.put(c, d);
            }
            d.effects.values().forEach(out::addAll);
            for (List<CallableDeclaration<?>> l : d.calls.values()) for (CallableDeclaration<?> t : l) if (seen.add(t)) todo.add(t);
        }
        calleeEffects.put(start, out);
        return out;
    }

    /** Statements in the branch that decide a value, with where that value ends up. */
    Map<Node, Set<String>> effects(List<? extends Node> branch) {
        Direct d = direct(branch);
        Map<Node, Set<String>> out = new LinkedHashMap<>(d.effects);
        d.calls.forEach((call, targets) -> {
            Set<String> s = new TreeSet<>();
            for (CallableDeclaration<?> t : targets) s.addAll(calleeEffects(t));
            if (!s.isEmpty()) out.put(call, s);
        });
        return out;
    }

    /** The lambda a return statement belongs to, or null when it returns from the method. */
    static LambdaExpr lambdaOf(Node n) {
        for (Node q = n; q != null && !(q instanceof CallableDeclaration); q = q.getParentNode().orElse(null)) if (q instanceof LambdaExpr l) return l;
        return null;
    }

    /** for (x : xs) if (...) return x;  -- a search for one element, not a decision about a value. */
    static boolean returnsLoopVariable(ReturnStmt rs) {
        for (Node q = rs; q != null && !(q instanceof CallableDeclaration); q = q.getParentNode().orElse(null)) {
            if (q instanceof ForEachStmt fe && rs.getExpression().get().toString().equals(fe.getVariable().getVariable(0).getNameAsString())) return true;
        }
        return false;
    }

    static boolean isErrorResponse(Expression e) {
        for (MethodCallExpr mc : e.findAll(MethodCallExpr.class)) {
            if (ERROR_BUILDERS.contains(mc.getNameAsString())) return true;
            if (mc.getNameAsString().equals("status") && !mc.getArguments().isEmpty()) {
                Integer c = Http.code(mc.getArgument(0));
                if (c != null && c >= 400) return true;
            }
        }
        return false;
    }

    static Statement last(Statement s) {
        Statement last = s;
        while (last instanceof BlockStmt b && !b.getStatements().isEmpty()) last = b.getStatement(b.getStatements().size() - 1);
        return last;
    }

    /** The branch ends by turning the request down: a throw, an error response, or a form error. */
    static boolean rejects(Statement s) {
        Statement last = last(s);
        while (last instanceof IfStmt i && i.getElseStmt().isPresent()) { // if .. else if .. else: every side has to reject
            if (!rejects(i.getThenStmt())) return formError(s);
            last = last(i.getElseStmt().get());
        }
        if (last instanceof ThrowStmt) return true;
        if (last instanceof ReturnStmt r && r.getExpression().isPresent() && isErrorResponse(r.getExpression().get())) return true;
        return formError(s);
    }

    private static boolean formError(Statement s) {
        return s.findAll(MethodCallExpr.class).stream().anyMatch(m -> FORM_ERRORS.contains(m.getNameAsString()));
    }

    /** Statements after this one that the same method, or the same round of the loop, would go on to run. */
    static List<Statement> rest(Statement from, boolean sameRound) {
        List<Statement> out = new ArrayList<>();
        Node child = from;
        for (Node p = from.getParentNode().orElse(null); p != null && !(p instanceof CallableDeclaration) && !(p instanceof LambdaExpr); child = p, p = p.getParentNode().orElse(null)) {
            if (sameRound && (p instanceof ForEachStmt || p instanceof ForStmt || p instanceof WhileStmt || p instanceof DoStmt)) break;
            if (!(p instanceof BlockStmt b)) continue;
            int at = b.getStatements().size();
            for (int i = 0; i < b.getStatements().size(); i++) if (b.getStatement(i) == child) at = i;
            for (int i = at + 1; i < b.getStatements().size(); i++) out.add(b.getStatement(i));
        }
        return out;
    }

    /** When the branch returns and there is no else: does everything after it only reject? */
    static boolean restRejects(IfStmt is) {
        List<Statement> exits = new ArrayList<>();
        for (Statement s : rest(is, false)) {
            exits.addAll(s.findAll(ReturnStmt.class));
            exits.addAll(s.findAll(ThrowStmt.class));
        }
        return !exits.isEmpty() && exits.stream().allMatch(SuccessRules::rejects);
    }

    static boolean lazyInit(IfStmt is) {
        if (!(is.getCondition() instanceof BinaryExpr b) || b.getOperator() != BinaryExpr.Operator.EQUALS || !(b.getRight() instanceof NullLiteralExpr)) return false;
        List<AssignExpr> as = is.getThenStmt().findAll(AssignExpr.class);
        return is.getElseStmt().isEmpty() && as.size() == 1 && as.get(0).getValue() instanceof ObjectCreationExpr
                && as.get(0).getTarget().toString().equals(b.getLeft().toString());
    }

    // ------------------------------------------------------------------ extraction

    private SuccessRule add(Sources.Unit u, Node at, Expression cond, String kind, Set<String> effects) {
        CallableDeclaration<?> c = CallGraph.enclosing(at);
        Set<Endpoints.Endpoint> reach = c == null ? null : rejections.reachedBy.get(c);
        if (c != null && Set.of("toString", "hashCode", "equals").contains(c.getNameAsString())) return null;
        if (effects.isEmpty() || reach == null || reach.isEmpty() || at.findAncestor(CatchClause.class).isPresent()) return null;
        SuccessRule r = new SuccessRule();
        r.kind = kind;
        r.group = kind.equals("if") && presenceOnly(cond) ? "presence" : "rule";
        r.file = u.rel;
        r.line = r.decidingLine = Sources.line(cond);
        for (int l = Sources.line(cond); l <= Sources.endLine(cond); l++) r.lines.add(l);
        r.method = methodName(at, c);
        r.condition = cond.toString().replaceAll("\\s+", " ");
        r.effects.addAll(effects);
        r.endpoints.addAll(reach);
        nodeOf.put(r, at);
        condOf.put(r, cond);
        rules.add(r);
        return r;
    }

    private static void literals(SuccessRule r, Node n) {
        for (StringLiteralExpr s : n.findAll(StringLiteralExpr.class)) r.literals.add(s.asString());
    }

    private void ifRule(Sources.Unit u, IfStmt is) {
        Statement then = is.getThenStmt(), other = is.getElseStmt().orElse(null);
        if (rejects(then) || other != null && rejects(other) || lazyInit(is)) return;
        Statement end = last(then);
        if (other == null && end instanceof ReturnStmt && restRejects(is)) return;
        Map<Node, Set<String>> t = effects(List.of(then)), o = other == null ? Map.of() : effects(List.of(other));
        boolean loopJump = end instanceof ContinueStmt || end instanceof BreakStmt;
        boolean leaves = other == null && (end instanceof ContinueStmt || t.isEmpty() && (loopJump || end instanceof ReturnStmt r && r.getExpression().isEmpty()));
        if (leaves) o = effects(rest(is, loopJump)); // what the skipped rest of the round would have done
        Set<String> all = new TreeSet<>();
        t.values().forEach(all::addAll);
        o.values().forEach(all::addAll);
        SuccessRule r = add(u, is, is.getCondition(), "if", all);
        if (r == null) return;
        if (leaves) {
            r.group = "rule"; // "no such user: leave this order out" decides, even when it only asks for null
            r.takenLines.add(Sources.line(end));
        } else for (Node n : (t.isEmpty() ? o : t).keySet()) r.takenLines.add(Sources.line(n));
        for (Node n : t.keySet()) literals(r, n);
    }

    private void filterRule(Sources.Unit u, MethodCallExpr mc) {
        if (mc.getArguments().size() != 1) return;
        Expression arg = mc.getArgument(0);
        if (!(arg instanceof LambdaExpr) && !(arg instanceof MethodReferenceExpr) || arg.toString().equals("Objects::nonNull")) return;
        for (Node p = mc.getParentNode().orElse(null); p instanceof MethodCallExpr up; p = p.getParentNode().orElse(null)) {
            if (FIRST.contains(up.getNameAsString())) return; // a search for one element
        }
        Set<String> s = new TreeSet<>();
        for (String x : mc.getNameAsString().equals("removeIf") && mc.getScope().isPresent()
                ? flow.scopeSinks(mc.getScope().get(), mc) : flow.sinks(mc)) s.add(x + "[]");
        Expression cond = arg; // the deciding expression, not the line the lambda starts on
        if (arg instanceof LambdaExpr l) {
            List<ReturnStmt> rs = l.findAll(ReturnStmt.class);
            if (l.getExpressionBody().isPresent()) cond = l.getExpressionBody().get();
            else if (rs.size() == 1 && rs.get(0).getExpression().isPresent()) cond = rs.get(0).getExpression().get();
        }
        add(u, mc, cond, "filter", s);
    }

    /** A comparison whose true/false result is itself stored or returned. */
    static boolean isDecidedValue(Expression e) {
        boolean bool = e instanceof BinaryExpr b && Set.of("OR", "AND", "EQUALS", "NOT_EQUALS", "LESS", "GREATER", "LESS_EQUALS", "GREATER_EQUALS").contains(b.getOperator().name())
                || e instanceof UnaryExpr ue && ue.getOperator() == UnaryExpr.Operator.LOGICAL_COMPLEMENT
                || e instanceof MethodCallExpr mc && BOOLEAN_CALLS.contains(mc.getNameAsString());
        if (!bool) return false;
        Node p = e.getParentNode().orElse(null);
        while (p instanceof EnclosedExpr) p = p.getParentNode().orElse(null);
        if (p instanceof ReturnStmt) return lambdaOf(p) == null;
        return p instanceof VariableDeclarator || p instanceof AssignExpr || p instanceof ObjectCreationExpr
                || p instanceof MethodCallExpr up && (up.getNameAsString().startsWith("set") || up.getNameAsString().equals("put"));
    }

    /** if (x != null) return xs.filter(.. x ..): the if only asks whether x was given, so both lines are one rule. */
    private void merge() {
        Map<String, List<SuccessRule>> filters = new HashMap<>();
        for (SuccessRule r : rules) if (r.kind.equals("filter")) filters.computeIfAbsent(r.file, k -> new ArrayList<>()).add(r);
        Set<SuccessRule> merged = Collections.newSetFromMap(new IdentityHashMap<>());
        for (SuccessRule outer : rules) {
            if (!outer.group.equals("presence")) continue;
            Set<String> names = names(condOf.get(outer));
            List<SuccessRule> inner = filters.getOrDefault(outer.file, List.of()).stream().filter(r -> nodeOf.get(outer).isAncestorOf(nodeOf.get(r))
                    && names(condOf.get(r)).stream().anyMatch(names::contains)).toList();
            if (inner.size() != 1) continue;
            SuccessRule in = inner.get(0);
            in.lines.addAll(outer.lines);
            in.condition = outer.condition + " -> " + in.condition;
            in.line = outer.line;
            merged.add(outer);
        }
        rules.removeIf(merged::contains);
    }

    static Set<String> names(Node n) {
        Set<String> s = new TreeSet<>();
        for (NameExpr ne : n.findAll(NameExpr.class)) s.add(ne.getNameAsString());
        return s;
    }

    static boolean presenceOnly(Expression e) {
        if (e instanceof EnclosedExpr en) return presenceOnly(en.getInner());
        if (e instanceof UnaryExpr u) return presenceOnly(u.getExpression());
        if (e instanceof BinaryExpr b) {
            if (b.getOperator() == BinaryExpr.Operator.AND || b.getOperator() == BinaryExpr.Operator.OR) return presenceOnly(b.getLeft()) && presenceOnly(b.getRight());
            return b.getLeft() instanceof NullLiteralExpr || b.getRight() instanceof NullLiteralExpr;
        }
        return e instanceof MethodCallExpr mc && PRESENCE_CALLS.contains(mc.getNameAsString());
    }
}
