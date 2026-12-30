package qualityskills.springcov.rules;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.*;
import qualityskills.springcov.core.*;

import java.util.*;

/**
 * Where a value ends up: "response:field" ("response:" is the whole body), "db:Entity.field", "view:attribute".
 *
 * Works on states "this expression's value" and "uses of this variable from here on", linked to the states that value
 * flows to. A state may carry the one field of an object that is being followed, so a value put into field f of an object
 * comes out only at f's getter. Each state is expanded once and its answer is kept; sinks are pushed back along the links
 * until nothing changes. So the cost grows with the size of the code, calls in a circle end, and there is no depth limit.
 */
final class ValueFlow {
    static final Set<String> LAMBDA_VALUE = Set.of("map", "flatMap", "mapToObj", "mapToInt", "mapToLong", "mapToDouble",
            "orElseGet", "thenApply", "thenCompose", "supplyAsync", "computeIfAbsent", "collect", "reduce");
    static final Set<String> MUTATORS = Set.of("add", "addAll", "remove", "removeAll", "clear", "put", "putAll", "append");
    static final Set<String> SAVES = Set.of("save", "saveAll", "saveAndFlush", "persist", "merge", "insert", "update", "delete",
            "deleteById", "deleteAll");
    static final Set<String> LOMBOK_CONSTRUCTOR = Set.of("AllArgsConstructor", "Value", "Data", "RequiredArgsConstructor");

    enum Kind {VALUE, USES, RETURN}

    /** VALUE: node is the expression. USES: node is the callable, name the variable, from the first use to look at. RETURN: node is the callable. */
    record State(Kind kind, int node, String name, int from, String field) {
    }

    /** Names used and declared in one callable, read once. */
    static final class Names {
        final Map<String, List<NameExpr>> uses = new HashMap<>();
        final Set<String> locals = new HashSet<>();
        long work; // syntax nodes to read when every if in here is read with all it contains
    }

    final Sources main;
    final Endpoints eps;
    final CallGraph graph;
    final Set<String> entities = new HashSet<>();
    final Set<String> repositories = new HashSet<>();
    final IdentityHashMap<CallableDeclaration<?>, List<Expression>> callSites = new IdentityHashMap<>();

    private final IdentityHashMap<Node, Integer> idOf = new IdentityHashMap<>();
    private final List<Node> nodes = new ArrayList<>();
    private final IdentityHashMap<CallableDeclaration<?>, Names> names = new IdentityHashMap<>();
    private final Map<State, Set<String>> found = new HashMap<>();
    private final Map<State, List<State>> cameFrom = new HashMap<>();

    ValueFlow(Sources main, Endpoints eps, CallGraph graph) {
        this.main = main;
        this.eps = eps;
        this.graph = graph;
        for (Sources.Unit u : main.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                if (Sources.has(t, "Entity", "Document", "Table")) entities.add(t.getNameAsString());
                if (t instanceof ClassOrInterfaceDeclaration c && c.isInterface()
                        && c.getExtendedTypes().stream().anyMatch(x -> x.getNameAsString().endsWith("Repository"))) repositories.add(t.getNameAsString());
            }
            for (MethodCallExpr mc : u.cu.findAll(MethodCallExpr.class)) {
                for (CallableDeclaration<?> c : targets(mc)) callSites.computeIfAbsent(c, k -> new ArrayList<>()).add(mc);
            }
            for (MethodReferenceExpr mr : u.cu.findAll(MethodReferenceExpr.class)) {
                for (CallableDeclaration<?> c : graph.targets(mr.getIdentifier(), -1, mr.getScope(), mr)) callSites.computeIfAbsent(c, k -> new ArrayList<>()).add(mr);
            }
        }
    }

    List<CallableDeclaration<?>> targets(MethodCallExpr mc) {
        return graph.targets(mc.getNameAsString(), mc.getArguments().size(), mc.getScope().orElse(null), mc);
    }

    Names names(CallableDeclaration<?> c) {
        return names.computeIfAbsent(c, k -> {
            Names n = new Names();
            for (Parameter p : c.getParameters()) n.locals.add(p.getNameAsString());
            Deque<Node> todo = new ArrayDeque<>(List.of(c)); // no recursion: a tree can be very deep
            Deque<Integer> insideIfs = new ArrayDeque<>(List.of(0));
            while (!todo.isEmpty()) {
                Node x = todo.pop();
                int depth = insideIfs.pop();
                n.work += 1 + depth;
                if (x instanceof VariableDeclarator v) n.locals.add(v.getNameAsString());
                if (x instanceof NameExpr e && !(x.getParentNode().orElse(null) instanceof AssignExpr as && as.getTarget() == e)) {
                    n.uses.computeIfAbsent(e.getNameAsString(), z -> new ArrayList<>()).add(e);
                }
                for (Node child : x.getChildNodes()) {
                    todo.push(child);
                    insideIfs.push(x instanceof IfStmt ? depth + 1 : depth);
                }
            }
            Comparator<NameExpr> byPosition = Comparator.comparing(e -> e.getBegin().orElseThrow());
            n.uses.values().forEach(l -> l.sort(byPosition));
            return n;
        });
    }

    // ------------------------------------------------------------------ questions

    Set<String> sinks(Expression value) {
        return solve(List.of(value(value, null)));
    }

    /** Where the assigned variable or field goes from this assignment on. */
    Set<String> targetSinks(Expression target, Node at) {
        Step s = new Step();
        target(target, at, null, s);
        return with(s);
    }

    /** Where the object goes that this call changes (a list that gets an item, a map that gets a value). */
    Set<String> scopeSinks(Expression scope, Node at) {
        Step s = new Step();
        scope(scope, at, null, s);
        return with(s);
    }

    Set<String> argumentSinks(MethodCallExpr mc, Expression value) {
        Step s = new Step();
        argument(mc, value, null, s);
        return with(s);
    }

    Set<String> returnSinks(CallableDeclaration<?> c) {
        return solve(List.of(new State(Kind.RETURN, id(c), null, 0, null)));
    }

    private Set<String> with(Step s) {
        Set<String> out = new TreeSet<>(s.own);
        out.addAll(solve(s.next));
        return out;
    }

    // ------------------------------------------------------------------ solving

    private Set<String> solve(List<State> starts) {
        Deque<State> expand = new ArrayDeque<>(), changed = new ArrayDeque<>();
        for (State s : starts) if (!found.containsKey(s)) {
            found.put(s, new TreeSet<>());
            expand.add(s);
        }
        while (!expand.isEmpty()) {
            State s = expand.poll();
            Step step = new Step();
            step(s, step);
            Set<String> mine = found.get(s);
            mine.addAll(step.own);
            for (State n : step.next) {
                Set<String> theirs = found.get(n);
                if (theirs == null) {
                    found.put(n, new TreeSet<>());
                    expand.add(n);
                } else mine.addAll(theirs);
                cameFrom.computeIfAbsent(n, k -> new ArrayList<>()).add(s);
            }
            if (!mine.isEmpty()) changed.add(s);
        }
        while (!changed.isEmpty()) {
            State s = changed.poll();
            Set<String> mine = found.get(s);
            for (State p : cameFrom.getOrDefault(s, List.of())) if (found.get(p).addAll(mine)) changed.add(p);
        }
        Set<String> out = new TreeSet<>();
        for (State s : starts) out.addAll(found.get(s));
        return out;
    }

    /** One step from a state: sinks reached right here, and the states the value goes on to. */
    private static final class Step {
        final Set<String> own = new TreeSet<>();
        final List<State> next = new ArrayList<>();
    }

    private int id(Node n) {
        return idOf.computeIfAbsent(n, k -> {
            nodes.add(n);
            return nodes.size() - 1;
        });
    }

    private State value(Expression e, String field) {
        return new State(Kind.VALUE, id(e), null, 0, field);
    }

    private State uses(CallableDeclaration<?> c, String name, int from, String field) {
        return new State(Kind.USES, id(c), name, from, field);
    }

    private void step(State s, Step out) {
        Node n = nodes.get(s.node);
        switch (s.kind) {
            case USES -> {
                List<NameExpr> l = names((CallableDeclaration<?>) n).uses.getOrDefault(s.name, List.of());
                if (s.from >= l.size()) return;
                out.next.add(value(l.get(s.from), s.field));
                out.next.add(uses((CallableDeclaration<?>) n, s.name, s.from + 1, s.field));
            }
            case RETURN -> returned((CallableDeclaration<?>) n, s.field, out);
            case VALUE -> consumed((Expression) n, s.field, out);
        }
    }

    private static String named(String sink, String field) {
        return field == null ? sink : sink.endsWith(":") ? sink + field : sink + "." + field;
    }

    /** The place an expression stands in decides where its value goes. */
    private void consumed(Expression value, String f, Step out) {
        Node p = value.getParentNode().orElse(null);
        if (p instanceof EnclosedExpr || p instanceof CastExpr || p instanceof ArrayInitializerExpr) out.next.add(value((Expression) p, f));
        else if (p instanceof BinaryExpr || p instanceof UnaryExpr) out.next.add(value((Expression) p, null));
        else if (p instanceof ConditionalExpr ce) {
            if (value != ce.getCondition()) out.next.add(value(ce, f));
        } else if (p instanceof VariableDeclarator v) {
            CallableDeclaration<?> c = CallGraph.enclosing(p);
            if (c != null) out.next.add(uses(c, v.getNameAsString(), 0, f));
        } else if (p instanceof AssignExpr as) {
            if (as.getValue() == value) target(as.getTarget(), as, f, out);
        } else if (p instanceof ReturnStmt) {
            LambdaExpr l = SuccessRules.lambdaOf(p);
            CallableDeclaration<?> c = CallGraph.enclosing(p);
            if (l != null) lambda(l, f, out);
            else if (c != null) out.next.add(new State(Kind.RETURN, id(c), null, 0, f));
        } else if (p instanceof ExpressionStmt es) {
            if (es.getParentNode().orElse(null) instanceof LambdaExpr l) lambda(l, f, out);
        } else if (p instanceof ForEachStmt fe) {
            CallableDeclaration<?> c = CallGraph.enclosing(p);
            if (fe.getIterable() == value && c != null) out.next.add(uses(c, fe.getVariable().getVariable(0).getNameAsString(), 0, f));
        } else if (p instanceof FieldAccessExpr fa) {
            if (f == null || fa.getNameAsString().equals(f)) out.next.add(value(fa, null));
        } else if (p instanceof ObjectCreationExpr oc) creation(oc, value, f, out);
        else if (p instanceof MethodCallExpr mc) {
            if (mc.getScope().orElse(null) == value) receiver(mc, f, out);
            else argument(mc, value, f, out);
        }
    }

    private void returned(CallableDeclaration<?> c, String f, Step out) {
        if (c.getNameAsString().equals("toString")) return;
        if (c instanceof MethodDeclaration md) for (Endpoints.Endpoint e : eps.byHandler.getOrDefault(md, List.of())) if (!e.html) out.own.add(named("response:", f));
        for (Expression site : callSites.getOrDefault(c, List.of())) {
            if (site instanceof MethodReferenceExpr) lambda(site, f, out);
            else out.next.add(value(site, f));
        }
    }

    /** What a lambda or method reference returns becomes the result of the call it is given to. */
    private void lambda(Expression lambda, String f, Step out) {
        if (lambda.getParentNode().orElse(null) instanceof MethodCallExpr mc && LAMBDA_VALUE.contains(mc.getNameAsString())) out.next.add(value(mc, f));
    }

    private void target(Expression target, Node at, String f, Step out) {
        CallableDeclaration<?> c = CallGraph.enclosing(at);
        if (target instanceof ArrayAccessExpr aa) {
            scope(aa.getName(), at, f, out);
            return;
        }
        if (target instanceof NameExpr ne && c != null && names(c).locals.contains(ne.getNameAsString())) {
            List<NameExpr> l = names(c).uses.getOrDefault(ne.getNameAsString(), List.of());
            int lo = 0, hi = l.size(); // only uses that come later in the text can see the new value
            while (lo < hi) {
                int mid = (lo + hi) / 2;
                if (l.get(mid).getBegin().orElseThrow().isAfter(at.getEnd().orElseThrow())) hi = mid;
                else lo = mid + 1;
            }
            out.next.add(uses(c, ne.getNameAsString(), lo, f));
            return;
        }
        if (target instanceof FieldAccessExpr fa && !(fa.getScope() instanceof ThisExpr)) {
            scope(fa.getScope(), at, fa.getNameAsString(), out);
            return;
        }
        TypeDeclaration<?> owner = at.findAncestor(TypeDeclaration.class).orElse(null);
        if (owner == null || !entities.contains(owner.getNameAsString())) return;
        String field = target instanceof FieldAccessExpr fa ? fa.getNameAsString() : target.toString();
        out.own.add("db:" + owner.getNameAsString() + "." + field);
    }

    /** A value handed to a constructor comes out as the fields the constructor puts it in. */
    private void creation(ObjectCreationExpr oc, Expression value, String f, Step out) {
        int i = oc.getArguments().indexOf(value);
        for (int k = 0; k < oc.getArguments().size(); k++) if (oc.getArgument(k) == value) i = k; // equal arguments: the very one
        TypeDeclaration<?> t = main.type(oc.getType().getNameAsString(), oc);
        Set<String> fields = t == null || i < 0 ? Set.of() : constructorFields(t, oc.getArguments().size(), i, 0);
        if (fields.isEmpty()) out.next.add(value(oc, f));
        else for (String x : fields) out.next.add(value(oc, x));
    }

    private Set<String> constructorFields(TypeDeclaration<?> t, int arity, int i, int depth) {
        if (t instanceof RecordDeclaration r && r.getParameters().size() == arity) return Set.of(r.getParameter(i).getNameAsString());
        Set<String> out = new TreeSet<>();
        for (ConstructorDeclaration cd : t.getConstructors()) {
            if (cd.getParameters().size() != arity) continue;
            String p = cd.getParameter(i).getNameAsString();
            for (AssignExpr as : cd.getBody().findAll(AssignExpr.class)) {
                if (!mentions(as.getValue(), p)) continue;
                if (as.getTarget() instanceof FieldAccessExpr fa && fa.getScope() instanceof ThisExpr) out.add(fa.getNameAsString());
                else if (as.getTarget() instanceof NameExpr ne && !names(cd).locals.contains(ne.getNameAsString())) out.add(ne.getNameAsString());
            }
            for (MethodCallExpr mc : cd.getBody().findAll(MethodCallExpr.class)) {
                if (isSetter(mc) && mc.getScope().map(x -> x instanceof ThisExpr).orElse(true) && mentions(mc.getArgument(0), p)) out.add(setterField(mc));
            }
            for (ExplicitConstructorInvocationStmt call : cd.getBody().findAll(ExplicitConstructorInvocationStmt.class)) {
                TypeDeclaration<?> next = call.isThis() ? t : main.superType(t);
                if (next == null || depth > 5) continue;
                for (int k = 0; k < call.getArguments().size(); k++) {
                    if (mentions(call.getArgument(k), p)) out.addAll(constructorFields(next, call.getArguments().size(), k, depth + 1));
                }
            }
        }
        if (t.getConstructors().isEmpty() && Sources.has(t, LOMBOK_CONSTRUCTOR.toArray(String[]::new))) {
            List<String> declared = new ArrayList<>();
            for (FieldDeclaration fd : t.getFields()) if (!fd.isStatic()) for (VariableDeclarator v : fd.getVariables()) declared.add(v.getNameAsString());
            if (declared.size() == arity) out.add(declared.get(i));
        }
        return out;
    }

    private static boolean mentions(Expression e, String name) {
        return e.findAll(NameExpr.class).stream().anyMatch(n -> n.getNameAsString().equals(name));
    }

    static boolean isSetter(MethodCallExpr mc) {
        String n = mc.getNameAsString();
        return n.startsWith("set") && n.length() > 3 && Character.isUpperCase(n.charAt(3)) && mc.getArguments().size() == 1;
    }

    static String setterField(MethodCallExpr mc) {
        String n = mc.getNameAsString();
        return Character.toLowerCase(n.charAt(3)) + n.substring(4);
    }

    /** getX() and isX() read x; x() reads x when the followed object has a field of that name. */
    private static String accessed(MethodCallExpr mc, String f) {
        if (!mc.getArguments().isEmpty()) return null;
        String n = mc.getNameAsString();
        if (n.equalsIgnoreCase(f)) return n;
        for (String p : List.of("get", "is")) {
            if (n.startsWith(p) && n.length() > p.length() && Character.isUpperCase(n.charAt(p.length()))) {
                return Character.toLowerCase(n.charAt(p.length())) + n.substring(p.length() + 1);
            }
        }
        return null;
    }

    /** A method called on the value. */
    private void receiver(MethodCallExpr mc, String f, Step out) {
        if (f != null) {
            String read = accessed(mc, f);
            if (read != null) {
                if (read.equalsIgnoreCase(f)) out.next.add(value(mc, null));
                return; // another field of the same object
            }
            TypeDeclaration<?> t = mc.getScope().map(x -> graph.typeOf(x, mc)).map(x -> main.type(x, mc)).orElse(null);
            if (t instanceof RecordDeclaration r && mc.getArguments().isEmpty() && r.getParameters().stream().anyMatch(p -> p.getNameAsString().equals(mc.getNameAsString()))) return;
            List<CallableDeclaration<?>> own = t == null ? List.of() : targets(mc);
            if (!own.isEmpty()) { // the object's own method reads its field by name
                for (CallableDeclaration<?> c : own) if (!names(c).locals.contains(f)) out.next.add(uses(c, f, 0, null));
                return;
            }
            boolean followed = false;
            if (LAMBDA_VALUE.contains(mc.getNameAsString())) for (Expression a : mc.getArguments()) {
                if (a instanceof LambdaExpr l && l.getParameters().size() == 1 && CallGraph.enclosing(l) != null) {
                    out.next.add(uses(CallGraph.enclosing(l), l.getParameter(0).getNameAsString(), 0, f));
                    followed = true;
                } else if (a instanceof MethodReferenceExpr mr) {
                    String read2 = mr.getIdentifier().replaceFirst("^get(?=[A-Z])", "");
                    for (CallableDeclaration<?> c : graph.targets(mr.getIdentifier(), -1, mr.getScope(), mr)) {
                        if (c.getParameters().size() == 1) out.next.add(uses(c, c.getParameter(0).getNameAsString(), 0, f));
                        else if (c instanceof ConstructorDeclaration) out.next.add(value(mc, null));
                        followed = true;
                    }
                    if (read2.equalsIgnoreCase(f)) out.next.add(value(mc, null));
                }
            }
            if (followed) return;
        }
        out.next.add(value(mc, f));
    }

    private void argument(MethodCallExpr mc, Expression value, String f, Step out) {
        String n = mc.getNameAsString();
        int i = -1;
        for (int k = 0; k < mc.getArguments().size(); k++) if (mc.getArgument(k) == value) i = k;
        Expression scope = mc.getScope().orElse(null);
        if (n.equals("addAttribute") && i == 1) {
            out.own.add("view:" + text(mc.getArgument(0)));
            return;
        }
        String type = scope == null ? null : graph.typeOf(scope, mc);
        if (isSetter(mc) && scope != null) {
            String field = setterField(mc);
            if (type != null && entities.contains(type)) out.own.add("db:" + type + "." + field);
            scope(scope, mc, field, out);
            return;
        }
        if (n.equals("put") && i == 1 && scope != null) {
            scope(scope, mc, text(mc.getArgument(0)), out);
            return;
        }
        if (type != null && repositories.contains(type)) {
            if (SAVES.contains(n)) out.own.add(named("db:" + type.replaceFirst("Repository$", ""), f));
            out.next.add(value(mc, f));
            return;
        }
        if (MUTATORS.contains(n) && scope != null) {
            scope(scope, mc, f, out);
            return;
        }
        List<CallableDeclaration<?>> targets = targets(mc);
        for (CallableDeclaration<?> c : targets) if (i >= 0 && i < c.getParameters().size()) out.next.add(uses(c, c.getParameter(i).getNameAsString(), 0, f));
        if (targets.isEmpty()) out.next.add(value(mc, inBuilder(mc) ? n : f)); // X.builder().tier(v): v is the tier of what comes out
    }

    private static boolean inBuilder(MethodCallExpr mc) {
        if (mc.getArguments().size() != 1) return false;
        for (Expression e = mc.getScope().orElse(null); e instanceof MethodCallExpr m; e = m.getScope().orElse(null)) {
            if (m.getArguments().isEmpty() && Set.of("builder", "newBuilder", "toBuilder").contains(m.getNameAsString())) return true;
        }
        return false;
    }

    String text(Expression e) {
        String c = main.constant(e, e);
        return c == null ? e.toString() : c;
    }

    /** Where a changed object ends up: a local variable, or a collection of an entity. */
    private void scope(Expression scope, Node at, String f, Step out) {
        CallableDeclaration<?> c = CallGraph.enclosing(at);
        if (scope instanceof NameExpr ne && c != null && names(c).locals.contains(ne.getNameAsString())) {
            out.next.add(uses(c, ne.getNameAsString(), 0, f));
            return;
        }
        TypeDeclaration<?> owner = at.findAncestor(TypeDeclaration.class).orElse(null);
        boolean ownState = scope instanceof NameExpr || scope instanceof FieldAccessExpr
                || scope instanceof MethodCallExpr get && get.getNameAsString().startsWith("get") && get.getArguments().isEmpty()
                && get.getScope().map(x -> x instanceof ThisExpr).orElse(true);
        if (!ownState || owner == null || !entities.contains(owner.getNameAsString())) return;
        String field = scope instanceof MethodCallExpr g ? g.getNameAsString().replaceFirst("^get", "") : scope.toString().replaceFirst("^this\\.", "");
        out.own.add("db:" + owner.getNameAsString() + "." + Character.toLowerCase(field.charAt(0)) + field.substring(1));
    }
}
