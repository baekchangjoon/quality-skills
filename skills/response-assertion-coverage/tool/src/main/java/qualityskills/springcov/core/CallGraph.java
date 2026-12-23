package qualityskills.springcov.core;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.stmt.CatchClause;
import com.github.javaparser.ast.stmt.ForEachStmt;

import java.util.*;

/**
 * Name-based call graph of main sources. A call goes to methods with the same name and
 * argument count in the receiver's declared type (and its subtypes in this repository), or in
 * the enclosing class when there is no receiver. Unresolved receivers fall back to a unique
 * name+arity match. No classpath is needed; the result over- or under-approximates (limits.md).
 */
public final class CallGraph {

    public final Sources main;
    final Map<String, List<CallableDeclaration<?>>> byName = new HashMap<>();
    final Map<String, List<TypeDeclaration<?>>> subtypes = new HashMap<>();
    final IdentityHashMap<CallableDeclaration<?>, Set<CallableDeclaration<?>>> edges = new IdentityHashMap<>();
    static final Set<String> GENERIC = Set.of("get", "set", "of", "build", "builder", "toString", "equals", "hashCode",
            "apply", "accept", "test", "run", "call", "map", "filter", "size", "isEmpty", "add", "put", "remove",
            "contains", "stream", "orElse", "orElseThrow", "valueOf", "name", "value", "getId", "id", "save", "findById",
            "findAll", "delete", "deleteById", "count", "existsById", "flush", "close");

    public CallGraph(Sources main) {
        this.main = main;
        for (Sources.Unit u : main.units) {
            for (CallableDeclaration<?> c : u.cu.findAll(CallableDeclaration.class)) {
                byName.computeIfAbsent(c.getNameAsString(), k -> new ArrayList<>()).add(c);
            }
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                for (String sn : Sources.superNames(t)) subtypes.computeIfAbsent(sn, k -> new ArrayList<>()).add(t);
            }
        }
    }

    public Set<CallableDeclaration<?>> callees(CallableDeclaration<?> c) {
        Set<CallableDeclaration<?>> out = edges.get(c);
        if (out != null) return out;
        out = Collections.newSetFromMap(new IdentityHashMap<>());
        edges.put(c, out);
        for (MethodCallExpr call : c.findAll(MethodCallExpr.class)) {
            out.addAll(targets(call.getNameAsString(), call.getArguments().size(), call.getScope().orElse(null), call));
        }
        for (MethodReferenceExpr ref : c.findAll(MethodReferenceExpr.class)) {
            out.addAll(targets(ref.getIdentifier(), -1, ref.getScope(), ref));
        }
        for (ObjectCreationExpr oc : c.findAll(ObjectCreationExpr.class)) {
            TypeDeclaration<?> t = main.type(oc.getType().getNameAsString(), oc);
            if (t == null) continue;
            for (ConstructorDeclaration cd : t.getConstructors()) {
                if (cd.getParameters().size() == oc.getArguments().size()) out.add(cd);
            }
        }
        return out;
    }

    /** Candidate declarations for a call; arity -1 means any. */
    public List<CallableDeclaration<?>> targets(String name, int arity, Expression scope, Node at) {
        List<CallableDeclaration<?>> all = byName.getOrDefault(name, List.of());
        if (all.isEmpty()) return List.of();
        List<CallableDeclaration<?>> sameArity = new ArrayList<>();
        for (CallableDeclaration<?> c : all) if (arity < 0 || c.getParameters().size() == arity || isVarArgs(c)) sameArity.add(c);
        if (sameArity.isEmpty()) return List.of();
        Set<String> owners = null;
        if (scope == null || scope instanceof ThisExpr) {
            TypeDeclaration<?> encl = at.findAncestor(TypeDeclaration.class).orElse(null);
            owners = new HashSet<>();
            while (encl != null) {
                owners.addAll(main.ancestry(encl.getNameAsString(), encl));
                encl = encl.findAncestor(TypeDeclaration.class).orElse(null);
            }
        } else if (scope instanceof SuperExpr) {
            TypeDeclaration<?> encl = at.findAncestor(TypeDeclaration.class).orElse(null);
            if (encl != null) {
                owners = new HashSet<>(main.ancestry(encl.getNameAsString(), encl));
                owners.remove(encl.getNameAsString());
            }
        } else {
            String type = typeOf(scope, at);
            if (type != null) {
                owners = new HashSet<>();
                owners.add(type);
                owners.addAll(main.ancestry(type, at));
                owners.addAll(allSubtypes(type));
                if (main.type(type, at) == null && !owners.stream().anyMatch(o -> main.type(o, at) != null)) return List.of();
            }
        }
        List<CallableDeclaration<?>> out = new ArrayList<>();
        if (owners != null) {
            for (CallableDeclaration<?> c : sameArity) {
                TypeDeclaration<?> t = c.findAncestor(TypeDeclaration.class).orElse(null);
                if (t != null && owners.contains(t.getNameAsString())) out.add(c);
            }
            return out;
        }
        if (GENERIC.contains(name) || sameArity.size() > 2) return List.of();
        return sameArity;
    }

    static boolean isVarArgs(CallableDeclaration<?> c) {
        return !c.getParameters().isEmpty() && c.getParameter(c.getParameters().size() - 1).isVarArgs();
    }

    Set<String> allSubtypes(String type) {
        Set<String> out = new HashSet<>();
        Deque<String> q = new ArrayDeque<>(List.of(type));
        while (!q.isEmpty()) {
            String n = q.poll();
            for (TypeDeclaration<?> t : subtypes.getOrDefault(n, List.of())) {
                if (out.add(t.getNameAsString())) q.add(t.getNameAsString());
            }
        }
        return out;
    }

    /** Declared simple type of a receiver expression (variable, parameter, field, static type), or null. */
    public String typeOf(Expression scope, Node at) {
        if (scope instanceof NameExpr n) {
            String name = n.getNameAsString();
            String t = declaredType(name, at);
            if (t != null) return t;
            if (Character.isUpperCase(name.charAt(0))) return name; // static call on a type
            return null;
        }
        if (scope instanceof FieldAccessExpr f && f.getScope() instanceof ThisExpr) {
            return declaredType(f.getNameAsString(), at);
        }
        if (scope instanceof FieldAccessExpr f && Character.isUpperCase(f.getNameAsString().charAt(0))) {
            return f.getNameAsString();
        }
        if (scope instanceof MethodCallExpr m) {
            // getter on a field: this.repo().x() is rare; a call returning a repo type
            List<CallableDeclaration<?>> t = targets(m.getNameAsString(), m.getArguments().size(), m.getScope().orElse(null), at);
            if (t.size() == 1 && t.get(0) instanceof MethodDeclaration md) return Sources.simple(md.getType());
        }
        if (scope instanceof ObjectCreationExpr oc) return oc.getType().getNameAsString();
        return null;
    }

    /** Declared type of a local variable, parameter, lambda parameter or field visible at a node. */
    public static String declaredType(String name, Node at) {
        Node n = at;
        while (n != null) {
            if (n instanceof CallableDeclaration<?> c) {
                for (Parameter p : c.getParameters()) if (p.getNameAsString().equals(name)) return Sources.simple(p.getType());
                for (VariableDeclarator v : c.findAll(VariableDeclarator.class)) {
                    if (v.getNameAsString().equals(name) && !v.getType().isVarType()) return Sources.simple(v.getType());
                    if (v.getNameAsString().equals(name) && v.getType().isVarType() && v.getInitializer().isPresent()
                            && v.getInitializer().get() instanceof ObjectCreationExpr oc) return oc.getType().getNameAsString();
                }
            }
            if (n instanceof LambdaExpr l) {
                for (Parameter p : l.getParameters()) {
                    if (p.getNameAsString().equals(name) && !p.getType().isUnknownType()) return Sources.simple(p.getType());
                }
            }
            if (n instanceof CatchClause cc && cc.getParameter().getNameAsString().equals(name)) {
                return Sources.simple(cc.getParameter().getType());
            }
            if (n instanceof ForEachStmt fe) {
                for (VariableDeclarator v : fe.getVariable().getVariables()) {
                    if (v.getNameAsString().equals(name) && !v.getType().isVarType()) return Sources.simple(v.getType());
                }
            }
            if (n instanceof TypeDeclaration<?> t) {
                for (FieldDeclaration f : t.getFields()) for (VariableDeclarator v : f.getVariables())
                    if (v.getNameAsString().equals(name)) return Sources.simple(v.getType());
                if (t instanceof RecordDeclaration r) {
                    for (Parameter p : r.getParameters()) if (p.getNameAsString().equals(name)) return Sources.simple(p.getType());
                }
            }
            n = n.getParentNode().orElse(null);
        }
        return null;
    }

    /** Every callable reachable from the start (start included), up to maxDepth calls. */
    public Map<CallableDeclaration<?>, Integer> reachable(CallableDeclaration<?> start, int maxDepth) {
        Map<CallableDeclaration<?>, Integer> seen = new IdentityHashMap<>();
        Deque<CallableDeclaration<?>> q = new ArrayDeque<>();
        seen.put(start, 0);
        q.add(start);
        while (!q.isEmpty()) {
            CallableDeclaration<?> c = q.poll();
            int d = seen.get(c);
            if (d >= maxDepth) continue;
            for (CallableDeclaration<?> next : callees(c)) {
                if (!seen.containsKey(next)) {
                    seen.put(next, d + 1);
                    q.add(next);
                }
            }
        }
        return seen;
    }

    /** The callable that contains a node; a lambda counts as part of its enclosing callable. */
    public static CallableDeclaration<?> enclosing(Node n) {
        return n.findAncestor(CallableDeclaration.class).orElse(null);
    }
}
