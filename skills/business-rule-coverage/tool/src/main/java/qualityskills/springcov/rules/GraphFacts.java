package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import qualityskills.springcov.core.Endpoints;
import qualityskills.springcov.core.Sources;
import qualityskills.springcov.core.TestModel;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * Writes what this tool knows and bytecode does not (conditions, client-visible status and message, which test fired a
 * rule, what it asserted) as flat records that jQAssistant's JSON scanner reads next to the compiled classes. The Cypher
 * in jqa/rules/business-rule.xml turns them into nodes; "links" become relations. Verdicts are decided here, not there.
 */
final class GraphFacts {

    private final List<Map<String, Object>> rules = new ArrayList<>(), endpoints = new ArrayList<>(),
            tests = new ArrayList<>(), assertions = new ArrayList<>(), links = new ArrayList<>();
    private final Map<Endpoints.Endpoint, String> endpointKeys = new IdentityHashMap<>();
    private final Map<String, String> testKeys = new HashMap<>();
    private final Map<TestModel.Assertion, String> assertionKeys = new IdentityHashMap<>();
    private final Path root;
    private final List<Path> classDirs;

    private GraphFacts(Path root, List<Path> classDirs) {
        this.root = root;
        this.classDirs = classDirs.stream().map(p -> p.toAbsolutePath().normalize()).toList();
    }

    static void write(Path file, Path root, List<Path> classDirs, boolean coverageMode, boolean includeOutOfScope, List<Rule> rules,
                      Endpoints eps, TestModel tm, Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps,
                      Function<String, TestModel.TestCase> resolve) throws IOException {
        GraphFacts g = new GraphFacts(root, classDirs);
        for (Endpoints.Endpoint e : eps.all) g.endpoint(e);
        for (TestModel.TestCase tc : tm.tests) {
            for (Endpoints.Endpoint e : callEps.get(tc)) if (e != null) g.link(g.test(tc), "CALLS", g.endpoint(e));
        }
        for (Rule r : rules) if (r.inScope || includeOutOfScope) g.rule(r, tm, callEps, resolve);
        Map<String, Object> j = new LinkedHashMap<>();
        j.put("businessRuleFacts", 1);
        j.put("mode", coverageMode ? "coverage" : "static");
        j.put("rules", g.rules);
        j.put("endpoints", g.endpoints);
        j.put("tests", g.tests);
        j.put("assertions", g.assertions);
        g.links.sort(Comparator.comparing(Object::toString));
        j.put("links", g.links);
        if (file.toAbsolutePath().getParent() != null) Files.createDirectories(file.toAbsolutePath().getParent());
        new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT).writeValue(file.toFile(), j);
        Files.writeString(file.resolveSibling(".jqassistant.yml"), g.scanConfig(file));
    }

    /** What jQAssistant scans, in the folder it runs in. One entry per class folder keeps modules apart as artifacts. */
    private String scanConfig(Path facts) throws IOException {
        ObjectMapper quote = new ObjectMapper(); // a JSON string is a valid YAML string
        StringBuilder b = new StringBuilder("jqassistant:\n  scan:\n    include:\n      files:\n");
        b.append("        - ").append(quote.writeValueAsString(facts.getFileName().toString())).append("\n");
        for (Path p : classDirs) {
            b.append("        - ").append(quote.writeValueAsString("java:classpath::" + p.toString().replace('\\', '/'))).append("\n");
        }
        return b.toString();
    }

    private void rule(Rule r, TestModel tm, Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps, Function<String, TestModel.TestCase> resolve) {
        String key = "rule-" + (rules.size() + 1);
        boolean validation = r.kind.equals("validation");
        int cut = validation ? r.method.lastIndexOf('.' + r.field) : r.method.indexOf('#');
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("key", key);
        m.put("id", r.id);
        m.put("kind", r.kind);
        m.put("line", r.line);
        m.put("endLine", r.endLine);
        put(m, "artifact", artifact(r.module));
        m.put("type", cut < 0 ? r.method : r.method.substring(0, cut));
        put(m, "method", validation || cut < 0 ? null : r.method.substring(cut + 1));
        put(m, "member", r.member);
        put(m, "condition", r.condition);
        put(m, "exception", r.exception == null || r.exception.equals("-") ? null : r.exception);
        put(m, "status", r.status);
        put(m, "visible", r.visibleTokens.isEmpty() ? null : String.join(", ", r.visibleTokens));
        m.put("distinguishable", r.distinguishable);
        m.put("verdict", r.verdict);
        put(m, "guardLines", r.guardLines.isEmpty() ? null
                : r.guardLines.stream().map(String::valueOf).collect(Collectors.joining(",")));
        rules.add(m);
        for (Endpoints.Endpoint e : r.endpoints) link(key, "REJECTS", endpoint(e));

        for (String id : r.firedBy) {
            TestModel.TestCase tc = resolve.apply(id);
            link(tc != null ? test(tc) : test(id, null, 0), "FIRED", key);
        }
        if (r.firedBy.isEmpty() && !r.verdict.equals("not-fired")) { // judged without line coverage: the callers are only candidates
            for (TestModel.TestCase tc : tm.tests) {
                if (callEps.get(tc).stream().anyMatch(e -> e != null && r.endpoints.contains(e))) link(test(tc), "MAY_FIRE", key);
            }
        }
        for (Rule.Evidence e : r.evidence) {
            String a = assertion(e.assertion());
            link(test(e.test()), "MAKES", a);
            link(a, e.shows().equals(Rule.Evidence.TOKEN) ? "TELLS_APART" : "CHECKS_STATUS_OF", key);
        }
    }

    private String endpoint(Endpoints.Endpoint e) {
        return endpointKeys.computeIfAbsent(e, x -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("key", "endpoint-" + (endpoints.size() + 1));
            m.put("id", e.id());
            put(m, "artifact", artifact(e.module));
            if (e.controller != null && e.handler != null) {
                m.put("type", Sources.binaryName(e.controller));
                m.put("method", e.handler.getNameAsString());
                m.put("line", Sources.line(e.handler));
                m.put("endLine", Sources.endLine(e.handler));
            }
            endpoints.add(m);
            return (String) m.get("key");
        });
    }

    private String test(TestModel.TestCase tc) {
        return test(tc.id, tc.file, tc.line);
    }

    private String test(String id, String file, int line) {
        return testKeys.computeIfAbsent(id, x -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("key", "test-" + (tests.size() + 1));
            m.put("id", id);
            if (file != null) {
                m.put("file", file);
                m.put("line", line);
            }
            tests.add(m);
            return (String) m.get("key");
        });
    }

    private String assertion(TestModel.Assertion a) {
        return assertionKeys.computeIfAbsent(a, x -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("key", "assertion-" + (assertions.size() + 1));
            m.put("id", a.file + ":" + a.line);
            m.put("kind", a.kind);
            m.put("asserts", what(a));
            assertions.add(m);
            return (String) m.get("key");
        });
    }

    /** One readable phrase for an assertion: "status 422", "error = nights must be ...". */
    static String what(TestModel.Assertion a) {
        if (a.kind.equals("status")) return "status " + a.status;
        String where = a.field == null || a.field.isEmpty() ? a.kind : a.field;
        return a.tokens.isEmpty() ? where : where + " = " + String.join(", ", a.tokens);
    }

    private void link(String from, String rel, String to) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("from", from);
        m.put("rel", rel);
        m.put("to", to);
        if (seen.add(from + ' ' + rel + ' ' + to)) links.add(m);
    }

    private final Set<String> seen = new HashSet<>();

    /** The scanned class folder of a source module, written the way jQAssistant names it. Null when it cannot be told. */
    private String artifact(String module) {
        Path base = root.resolve(module).normalize();
        for (String own : List.of("build/classes/java/main", "target/classes", "build/classes/kotlin/main")) {
            if (classDirs.contains(base.resolve(own))) return base.resolve(own).toString().replace('\\', '/');
        }
        return classDirs.size() == 1 ? classDirs.get(0).toString().replace('\\', '/') : null; // --classes given by hand
    }

    private static void put(Map<String, Object> m, String k, Object v) {
        if (v != null) m.put(k, v);
    }
}
