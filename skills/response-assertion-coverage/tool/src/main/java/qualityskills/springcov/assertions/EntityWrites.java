package qualityskills.springcov.assertions;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import qualityskills.springcov.core.*;

import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Which entities (and which of their fields) a write endpoint changes, read from the call graph. */
public final class EntityWrites {

    public static final class Write {
        public final Map<String, Set<String>> fields = new TreeMap<>(); // entity -> changed fields ("(deleted)" for deletes)
        public final Set<String> fieldsUnknown = new TreeSet<>();        // entities saved with no setter/constructor seen
        public final List<String> evidence = new ArrayList<>();
    }

    static final Set<String> SAVE = Set.of("save", "saveAll", "saveAndFlush", "saveAllAndFlush", "persist", "merge",
            "insert", "update", "upsert", "persistAndFlush");
    static final Set<String> DELETE = Set.of("delete", "deleteById", "deleteAll", "deleteAllById", "deleteInBatch",
            "deleteAllInBatch", "remove", "deleteAllByIdInBatch");
    static final Pattern TABLE = Pattern.compile("(?i)\\b(?:update|into|from)\\s+([A-Za-z_][A-Za-z0-9_.]*)");

    final Sources main;
    final CallGraph graph;
    final Map<String, TypeDeclaration<?>> entities = new HashMap<>();
    final Map<String, String> repoEntity = new HashMap<>();

    public EntityWrites(Sources main, CallGraph graph) {
        this.main = main;
        this.graph = graph;
        for (Sources.Unit u : main.units) {
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                if (Sources.has(t, "Entity", "Document", "Table")) entities.put(t.getNameAsString(), t);
                if (t instanceof ClassOrInterfaceDeclaration c && c.isInterface()) {
                    for (var ext : c.getExtendedTypes()) {
                        String n = ext.getNameAsString();
                        if (n.endsWith("Repository") && ext.getTypeArguments().isPresent() && !ext.getTypeArguments().get().isEmpty()) {
                            repoEntity.put(c.getNameAsString(), Sources.simple(ext.getTypeArguments().get().get(0)));
                        }
                    }
                    if (Sources.has(c, "Mapper", "Repository") && !repoEntity.containsKey(c.getNameAsString())) repoEntity.put(c.getNameAsString(), "?");
                }
            }
        }
    }

    public boolean hasEntities() {
        return !entities.isEmpty();
    }

    public Write of(Endpoints.Endpoint e) {
        Write w = new Write();
        if (e.handler == null) return w;
        for (CallableDeclaration<?> c : graph.reachable(e.handler, 8).keySet()) {
            for (MethodCallExpr mc : c.findAll(MethodCallExpr.class)) {
                String n = mc.getNameAsString();
                boolean save = SAVE.contains(n), del = DELETE.contains(n);
                if (!save && !del) continue;
                String scopeType = mc.getScope().map(s -> graph.typeOf(s, mc)).orElse(null);
                String entity = null;
                if (scopeType != null && repoEntity.containsKey(scopeType)) {
                    entity = repoEntity.get(scopeType);
                    if (entity.equals("?") && !mc.getArguments().isEmpty()) entity = argType(mc.getArgument(0), mc);
                } else if (scopeType != null && (scopeType.equals("EntityManager") || scopeType.equals("Session"))) {
                    entity = mc.getArguments().isEmpty() ? null : argType(mc.getArgument(0), mc);
                } else if (scopeType != null && (scopeType.contains("JdbcTemplate") || scopeType.equals("JdbcClient"))) {
                    for (Expression a : mc.getArguments()) {
                        String sql = main.constant(a, a);
                        if (sql == null) continue;
                        Matcher m = TABLE.matcher(sql);
                        if (m.find()) entity = "table:" + m.group(1);
                    }
                    if (n.equals("update") && entity != null) save = true;
                } else continue;
                if (entity == null || entity.equals("?")) entity = "?";
                w.evidence.add(n + " at " + main.unitOf(mc).rel + ":" + Sources.line(mc));
                if (del && !n.equals("update")) {
                    w.fields.computeIfAbsent(entity, k -> new TreeSet<>()).add("(deleted)");
                    continue;
                }
                Set<String> fs = w.fields.computeIfAbsent(entity, k -> new TreeSet<>());
                Set<String> found = changedFields(entity, mc.getArguments().isEmpty() ? null : mc.getArgument(0), c);
                if (found.isEmpty()) w.fieldsUnknown.add(entity);
                fs.addAll(found);
            }
        }
        // changes to loaded or cascaded entities with no save call: JPA dirty checking / cascade
        boolean transactional = false;
        Map<CallableDeclaration<?>, Integer> reach = graph.reachable(e.handler, 8);
        for (CallableDeclaration<?> c : reach.keySet()) {
            if (Sources.has(c, "Transactional")) transactional = true;
            TypeDeclaration<?> owner = c.findAncestor(TypeDeclaration.class).orElse(null);
            if (owner != null && Sources.has(owner, "Transactional")) transactional = true;
        }
        if (transactional || !w.fields.isEmpty()) {
            boolean added = false;
            for (CallableDeclaration<?> c : reach.keySet()) {
                if (c.findAncestor(TypeDeclaration.class).map(t -> entities.containsKey(t.getNameAsString())).orElse(false)) continue;
                for (MethodCallExpr mc : c.findAll(MethodCallExpr.class)) {
                    if (mc.getScope().isEmpty()) continue;
                    String t = graph.typeOf(mc.getScope().get(), mc);
                    if (t == null || !entities.containsKey(t)) continue;
                    Set<String> f = changedFields(t, null, c);
                    if (f.isEmpty()) continue;
                    Set<String> fs = w.fields.computeIfAbsent(t, k -> new TreeSet<>());
                    if (fs.addAll(f)) {
                        added = true;
                        w.evidence.add("changes to " + t + " in " + Sources.binaryName(c.findAncestor(TypeDeclaration.class).get()) + "#" + c.getNameAsString()
                                + (transactional ? " (transactional)" : ""));
                    }
                }
            }
            if (added) {
                // a saved aggregate whose only change is a cascaded child: keep the child's fields, do not assume all root fields
                w.fieldsUnknown.removeIf(ent -> w.fields.getOrDefault(ent, Set.of()).isEmpty()
                        && w.fields.keySet().stream().anyMatch(o -> !o.equals(ent) && !w.fields.get(o).isEmpty()));
                w.fields.entrySet().removeIf(en -> en.getValue().isEmpty() && !w.fieldsUnknown.contains(en.getKey()));
            }
        }
        // entities with no field evidence: every persistent field
        for (String ent : w.fieldsUnknown) {
            Set<String> fs = w.fields.get(ent);
            if (fs == null || !fs.isEmpty()) continue;
            fs.addAll(persistentFields(ent));
        }
        return w;
    }

    String argType(Expression a, Node at) {
        if (a instanceof ObjectCreationExpr oc) return oc.getType().getNameAsString();
        if (a instanceof NameExpr ne) return CallGraph.declaredType(ne.getNameAsString(), at);
        return null;
    }

    /** Setters on variables of the entity type, constructor arguments, builder calls in the same callable. */
    Set<String> changedFields(String entity, Expression saved, CallableDeclaration<?> c) {
        Set<String> out = new TreeSet<>();
        TypeDeclaration<?> et = entities.get(entity);
        for (MethodCallExpr mc : c.findAll(MethodCallExpr.class)) {
            String n = mc.getNameAsString();
            if (!n.startsWith("set") || n.length() < 4 || mc.getArguments().size() != 1 || mc.getScope().isEmpty()) continue;
            String t = graph.typeOf(mc.getScope().get(), mc);
            if (t == null || !(t.equals(entity) || main.ancestry(t, mc).contains(entity) || main.ancestry(entity, mc).contains(t))) continue;
            out.add(Character.toLowerCase(n.charAt(3)) + n.substring(4));
        }
        for (ObjectCreationExpr oc : c.findAll(ObjectCreationExpr.class)) {
            if (!oc.getType().getNameAsString().equals(entity) || et == null) continue;
            for (ConstructorDeclaration cd : et.getConstructors()) {
                if (cd.getParameters().size() != oc.getArguments().size()) continue;
                for (AssignExpr as : cd.findAll(AssignExpr.class)) {
                    String target = as.getTarget() instanceof FieldAccessExpr fa ? fa.getNameAsString() : as.getTarget().toString();
                    out.add(target);
                }
                for (MethodCallExpr sc : cd.findAll(MethodCallExpr.class)) {
                    String sn = sc.getNameAsString();
                    if (sn.startsWith("set") && sn.length() > 3) out.add(Character.toLowerCase(sn.charAt(3)) + sn.substring(4));
                }
            }
        }
        for (MethodCallExpr mc : c.findAll(MethodCallExpr.class)) {
            if (!mc.getNameAsString().equals("builder") || !mc.getScope().map(s -> s.toString().equals(entity)).orElse(false)) continue;
            Node p = mc.getParentNode().orElse(null);
            while (p instanceof MethodCallExpr pm && !pm.getNameAsString().equals("build")) {
                if (pm.getArguments().size() == 1) out.add(pm.getNameAsString());
                p = pm.getParentNode().orElse(null);
            }
        }
        // a domain method on the entity that sets its own fields: order.confirm() -> status
        for (MethodCallExpr mc : c.findAll(MethodCallExpr.class)) {
            if (mc.getScope().isEmpty() || et == null) continue;
            String t = graph.typeOf(mc.getScope().get(), mc);
            if (t == null || !t.equals(entity)) continue;
            for (MethodDeclaration md : et.getMethodsByName(mc.getNameAsString())) {
                if (md.getNameAsString().startsWith("get") || md.getNameAsString().startsWith("is")) continue;
                for (AssignExpr as : md.findAll(AssignExpr.class)) {
                    String target = as.getTarget() instanceof FieldAccessExpr fa ? fa.getNameAsString() : as.getTarget().toString();
                    if (isField(et, target)) out.add(target);
                }
            }
        }
        out.removeIf(f -> !isField(et, f) && et != null);
        return out;
    }

    static boolean isField(TypeDeclaration<?> t, String name) {
        if (t == null) return true;
        for (FieldDeclaration fd : t.getFields()) for (VariableDeclarator v : fd.getVariables()) if (v.getNameAsString().equals(name)) return true;
        return false;
    }

    public List<String> persistentFields(String entity) {
        List<String> out = new ArrayList<>();
        TypeDeclaration<?> t = entities.get(entity);
        for (TypeDeclaration<?> cur = t; cur != null; cur = main.superType(cur)) {
            for (FieldDeclaration fd : cur.getFields()) {
                if (fd.isStatic() || fd.isTransient() || Sources.has(fd, "Transient", "Id", "GeneratedValue", "Version",
                        "CreatedDate", "LastModifiedDate", "CreationTimestamp", "UpdateTimestamp")) continue;
                for (VariableDeclarator v : fd.getVariables()) out.add(v.getNameAsString());
            }
        }
        return out;
    }
}
