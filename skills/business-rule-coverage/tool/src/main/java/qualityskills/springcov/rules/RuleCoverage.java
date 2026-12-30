package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import qualityskills.springcov.core.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/**
 * Business-rule coverage: for every rule (a guarded throw, an error response, a Bean Validation
 * constraint) in main sources, did some test make it fire and assert something that tells this
 * rule apart from the other rejections of the same endpoint?
 */
public final class RuleCoverage {

    static final String VERSION = "1.2.0";
    static final String USAGE = """
            usage: rule-coverage [--root DIR] [--main DIR]... [--tests DIR]...
                                 [--exec-dir DIR [--classes DIR]...] [--xml-dir DIR] [--lines-json FILE]
                                 [--prefix-map /from=/to]... [--include-out-of-scope] [--min-ratio 0.0-1.0]
                                 [--success-rules [--success-method-limit N]]
                                 [--graph-facts FILE] [--out DIR] [--quiet]
                   rule-coverage graph-report --facts FILE --jqa-report FILE --out DIR [--quiet]
              --main        main source roots (default: every src/main/java under --root)
              --tests       test source roots or repositories (default: src/test/java and src/integrationTest,
                            src/it, src/testIntegration, src/blackboxTest, src/e2eTest, src/apiTest under --root)
              --exec-dir    pjacoco output folder with one <testId>.exec (+ .json sidecar) per test
              --classes     compiled main classes for the .exec files (default: build/classes/java/main, target/classes)
              --xml-dir     one JaCoCo XML report per test, named <testId>.xml
              --lines-json  {"<testId>": {"pkg/File.java": [lines]}}
              --prefix-map  rewrite a path prefix the tests call before matching endpoints (gateway routes)
              --graph-facts write rules, tests and assertions for the jQAssistant graph (scripts/rule-graph.sh does this)
              graph-report  turn jQAssistant's result into domain-report.md and rule-graph.json (same script)
              --min-ratio   exit 1 when satisfied / in-scope rules is below this
              --success-rules  also list conditions that change an accepted request's answer or stored data
                            (success-rules.json, success-report.md); a separate number, never part of --min-ratio
              --success-method-limit  skip and report methods that need more syntax nodes read than this
                            (default 10000000, 0 = no limit)
            Without per-test coverage the tool runs in static mode: a rule counts when a test that calls its
            endpoint asserts what tells the rule apart; whether the rule fired is not checked.""";

    Path root = Paths.get(".");
    final List<Path> mainDirs = new ArrayList<>();
    final List<Path> testDirs = new ArrayList<>();
    Path execDir;
    final List<Path> classDirs = new ArrayList<>();
    Path xmlDir;
    Path linesJson;
    final List<String[]> prefixMaps = new ArrayList<>();
    boolean includeOutOfScope;
    Double minRatio;
    boolean successRules;
    int successMethodLimit = SuccessRules.METHOD_LIMIT;
    Path out = Paths.get("rule-coverage");
    Path graphFacts;
    boolean quiet;
    boolean deepStack;

    public static void main(String[] args) throws Exception {
        RuleCoverage rc = new RuleCoverage();
        int code;
        try {
            if (args.length > 0 && args[0].equals("graph-report")) System.exit(GraphReport.run(args));
            rc.parse(args);
            code = rc.deepStack ? rc.runWithDeepStack() : rc.run();
        } catch (IllegalArgumentException e) {
            System.err.println("rule-coverage: " + e.getMessage());
            System.err.println(USAGE);
            code = 2;
        }
        System.exit(code);
    }

    /** Long "a" + "b" + ... chains and deep nesting are deep syntax trees: walk them on a thread with room for that. */
    int runWithDeepStack() throws Exception {
        java.util.concurrent.FutureTask<Integer> task = new java.util.concurrent.FutureTask<>(this::run);
        Thread t = new Thread(null, task, "rule-coverage", 1L << 29);
        t.start();
        try {
            return task.get();
        } catch (java.util.concurrent.ExecutionException e) {
            if (e.getCause() instanceof Exception cause) throw cause;
            throw e;
        }
    }

    void parse(String[] a) {
        for (int i = 0; i < a.length; i++) {
            String k = a[i];
            switch (k) {
                case "--root" -> root = Paths.get(val(a, ++i, k));
                case "--main" -> mainDirs.add(Paths.get(val(a, ++i, k)));
                case "--tests" -> testDirs.add(Paths.get(val(a, ++i, k)));
                case "--exec-dir" -> execDir = Paths.get(val(a, ++i, k));
                case "--classes" -> classDirs.add(Paths.get(val(a, ++i, k)));
                case "--xml-dir" -> xmlDir = Paths.get(val(a, ++i, k));
                case "--lines-json" -> linesJson = Paths.get(val(a, ++i, k));
                case "--prefix-map" -> {
                    String v = val(a, ++i, k);
                    int eq = v.indexOf('=');
                    if (eq <= 0) throw new IllegalArgumentException("--prefix-map needs /from=/to");
                    prefixMaps.add(new String[]{v.substring(0, eq), v.substring(eq + 1)});
                }
                case "--include-out-of-scope" -> includeOutOfScope = true;
                case "--min-ratio" -> {
                    try {
                        minRatio = Double.parseDouble(val(a, ++i, k));
                    } catch (NumberFormatException e) {
                        throw new IllegalArgumentException("--min-ratio needs a number");
                    }
                }
                case "--success-rules" -> successRules = deepStack = true;
                case "--success-method-limit" -> {
                    try {
                        successMethodLimit = Integer.parseInt(val(a, ++i, k));
                    } catch (NumberFormatException e) {
                        throw new IllegalArgumentException("--success-method-limit needs a whole number");
                    }
                }
                case "--graph-facts" -> graphFacts = Paths.get(val(a, ++i, k));
                case "--out" -> out = Paths.get(val(a, ++i, k));
                case "--quiet" -> quiet = true;
                case "--version" -> {
                    System.out.println("rule-coverage " + VERSION);
                    System.exit(0);
                }
                case "-h", "--help" -> {
                    System.out.println(USAGE);
                    System.exit(0);
                }
                default -> throw new IllegalArgumentException("unknown option " + k);
            }
        }
    }

    static String val(String[] a, int i, String k) {
        if (i >= a.length) throw new IllegalArgumentException(k + " needs a value");
        return a[i];
    }

    static List<Path> testRoots(Path root, List<Path> given) throws IOException {
        List<Path> out = new ArrayList<>();
        String[] suffixes = {"src/test/java", "src/integrationTest/java", "src/it/java", "src/testIntegration/java",
                "src/blackboxTest/java", "src/e2eTest/java", "src/apiTest/java"};
        if (given.isEmpty()) return Sources.findDirs(root, suffixes);
        for (Path g : given) {
            if (g.toString().endsWith("java")) out.add(g);
            else {
                List<Path> f = Sources.findDirs(g, suffixes);
                out.addAll(f.isEmpty() ? List.of(g) : f);
            }
        }
        return out;
    }

    int run() throws Exception {
        root = root.toAbsolutePath().normalize();
        List<Path> mains = mainDirs.isEmpty() ? Sources.findDirs(root, "src/main/java") : mainDirs;
        if (mains.isEmpty()) throw new IllegalArgumentException("no main sources (src/main/java) under " + root);
        List<Path> graphClasses = classDirs.isEmpty() && graphFacts != null ? Coverage.defaultClassDirs(root) : classDirs;
        if (graphFacts != null && graphClasses.isEmpty()) {
            throw new IllegalArgumentException("--graph-facts needs compiled main classes: build the project first"
                    + " (mvn compile, ./gradlew classes) or name them with --classes");
        }
        Sources main = Sources.load(root, mains);
        Sources tests = Sources.load(root, testRoots(root, testDirs));
        SpringProps props = SpringProps.load(root);
        Endpoints eps = Endpoints.extract(main);
        CallGraph graph = new CallGraph(main);
        RuleExtractor ex = new RuleExtractor(main, eps, graph, props);
        List<Rule> rules = ex.run();
        TestModel tm = TestModel.build(tests, main);
        PathMatch pm = new PathMatch(eps.all, props, prefixMaps);

        Coverage cov = new Coverage();
        if (execDir != null) {
            List<Path> cls = classDirs.isEmpty() ? Coverage.defaultClassDirs(root) : classDirs;
            if (cls.isEmpty()) throw new IllegalArgumentException("--exec-dir needs compiled classes (--classes)");
            cov = Coverage.fromExecDir(execDir, cls);
        } else if (xmlDir != null) cov = Coverage.fromXmlDir(xmlDir);
        else if (linesJson != null) cov = Coverage.fromJson(linesJson);

        Map<String, TestModel.TestCase> byNorm = new HashMap<>();
        Map<String, List<TestModel.TestCase>> bySimple = new HashMap<>();
        for (TestModel.TestCase tc : tm.tests) {
            byNorm.put(Coverage.normTestId(tc.id), tc);
            String simple = tc.cls.substring(tc.cls.lastIndexOf('.') + 1).replace('$', '.') + "#" + tc.method;
            bySimple.computeIfAbsent(simple, k -> new ArrayList<>()).add(tc);
        }
        // test -> endpoints it calls
        Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps = new IdentityHashMap<>();
        int matchedCalls = 0, unmatchedCalls = 0;
        List<String> unmatched = new ArrayList<>();
        for (TestModel.TestCase tc : tm.tests) {
            List<Endpoints.Endpoint> l = new ArrayList<>();
            for (TestModel.Call c : tc.calls) {
                Endpoints.Endpoint e = pm.match(c.method, c.rawPath);
                l.add(e);
                if (e != null) matchedCalls++;
                else {
                    unmatchedCalls++;
                    if (unmatched.size() < 50) unmatched.add(c.method + " " + c.rawPath + "  (" + c.file + ":" + c.line + ")");
                }
            }
            callEps.put(tc, l);
        }
        Set<String> unknownTestIds = new TreeSet<>();
        for (String id : cov.byTest.keySet()) {
            if (resolveTest(id, byNorm, bySimple) == null) unknownTestIds.add(id);
        }

        boolean coverageMode = !cov.isEmpty();
        for (Rule r : rules) verdict(r, coverageMode, cov, tm, callEps, byNorm, bySimple);

        Files.createDirectories(out);
        writeJson(rules, tm, eps, cov, ex, matchedCalls, unmatchedCalls, unmatched, unknownTestIds, main, tests, props, coverageMode);
        String md = markdown(rules, tm, eps, cov, coverageMode, matchedCalls, unmatchedCalls, unmatched, unknownTestIds, main, tests);
        Files.writeString(out.resolve("report.md"), md, StandardCharsets.UTF_8);
        if (successRules) {
            SuccessRules found = new SuccessRules(main, eps, graph, ex, successMethodLimit);
            found.run();
            SuccessReport success = new SuccessReport("javaparser", found.rules, found.skipped);
            success.judge(coverageMode, cov, tm, callEps, id -> resolveTest(id, byNorm, bySimple));
            success.write(out, coverageMode, quiet);
        }
        if (graphFacts != null) {
            GraphFacts.write(graphFacts, root, graphClasses, coverageMode, includeOutOfScope, rules, eps, tm, callEps, id -> resolveTest(id, byNorm, bySimple));
        }

        long inScope = rules.stream().filter(r -> includeOutOfScope || r.inScope).count();
        long sat = rules.stream().filter(r -> (includeOutOfScope || r.inScope) && r.verdict.startsWith("satisfied")).count();
        double ratio = inScope == 0 ? 1.0 : (double) sat / inScope;
        if (!quiet) {
            System.out.printf(Locale.ROOT, "rule-coverage: %d rules (%d in scope), %d satisfied = %.1f%% [%s mode], %d tests, report %s%n",
                    rules.size(), inScope, sat, ratio * 100, coverageMode ? "coverage" : "static", tm.tests.size(), out.resolve("report.md"));
        }
        if (minRatio != null && ratio + 1e-9 < minRatio) {
            System.err.printf(Locale.ROOT, "rule-coverage: %.1f%% is below --min-ratio %.1f%%%n", ratio * 100, minRatio * 100);
            return 1;
        }
        return 0;
    }

    static TestModel.TestCase resolveTest(String id, Map<String, TestModel.TestCase> byNorm, Map<String, List<TestModel.TestCase>> bySimple) {
        String n = Coverage.normTestId(id);
        TestModel.TestCase tc = byNorm.get(n);
        if (tc != null) return tc;
        int hash = n.indexOf('#');
        if (hash > 0) {
            String cls = n.substring(0, hash);
            String simple = cls.substring(cls.lastIndexOf('.') + 1) + n.substring(hash);
            List<TestModel.TestCase> l = bySimple.get(simple);
            if (l != null && l.size() == 1) return l.get(0);
        }
        return null;
    }

    // ------------------------------------------------------------------ verdicts

    void verdict(Rule r, boolean coverageMode, Coverage cov, TestModel tm, Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps,
                 Map<String, TestModel.TestCase> byNorm, Map<String, List<TestModel.TestCase>> bySimple) {
        boolean byCoverage = coverageMode && !r.lineRunsOnSuccess
                && (r.kind.equals("throw") || r.kind.equals("lazy-throw") || r.kind.equals("error-response"));
        String need = r.distinguishable.equals("unknown") ? (r.visibleTokens.isEmpty() ? "status" : "token") : r.distinguishable;
        boolean anyCandidate = false, anyStatus = false, anyToken = false;
        if (byCoverage) {
            int to = r.kind.equals("throw") ? Math.min(r.endLine, r.line + 3) : r.line;
            List<String> fired;
            if (r.kind.equals("lazy-throw") && cov.hasLambdaAt(r.file, r.line)) {
                fired = cov.testsRunningLambdaAt(r.file, r.line);
            } else {
                fired = cov.testsCovering(r.file, r.line, to);
                if (r.kind.equals("lazy-throw") && !fired.isEmpty()) {
                    r.notes.add("no lambda body found at this line (method reference or no class data): 'fired' counts the line, which also runs when nothing is thrown");
                }
            }
            for (String id : fired) {
                TestModel.TestCase tc = resolveTest(id, byNorm, bySimple);
                r.firedBy.add(id);
                if (tc == null) continue;
                anyCandidate = true;
                List<Integer> calls = callsFor(tc, r, callEps);
                if (statusOk(tc, calls, r)) {
                    anyStatus = true;
                    r.statusAssertedBy.add(tc.id);
                }
                if (tokenOk(tc, calls, r)) {
                    anyToken = true;
                    r.distinguishedBy.add(tc.id);
                }
            }
            if (r.sameLineAsCondition && !r.firedBy.isEmpty()) {
                r.notes.add("throw is on the same line as its condition: line coverage counts the condition, so 'fired' may be wrong");
            }
        } else {
            for (TestModel.TestCase tc : tm.tests) {
                List<Integer> calls = new ArrayList<>();
                List<Endpoints.Endpoint> le = callEps.get(tc);
                for (int i = 0; i < le.size(); i++) if (le.get(i) != null && r.endpoints.contains(le.get(i))) calls.add(i);
                if (calls.isEmpty()) continue;
                anyCandidate = true;
                if (statusOk(tc, calls, r)) {
                    anyStatus = true;
                    r.statusAssertedBy.add(tc.id);
                }
                if (tokenOk(tc, calls, r)) {
                    anyToken = true;
                    r.distinguishedBy.add(tc.id);
                }
            }
        }
        String v;
        if (need.equals("no")) {
            v = anyCandidate ? (byCoverage ? "indistinguishable" : "indistinguishable") : (byCoverage ? "not-fired" : "no-test");
        } else if (need.equals("status") ? anyStatus : anyToken) {
            v = "satisfied";
        } else if (anyStatus) {
            v = "status-only";
        } else if (anyCandidate) {
            v = byCoverage ? "fired-unasserted" : "unasserted";
        } else {
            v = byCoverage ? "not-fired" : "no-test";
        }
        if (!byCoverage) {
            v = v + (coverageMode ? " (static)" : "");
            if (v.startsWith("satisfied") && coverageMode) v = "satisfied (static)";
        }
        r.verdict = v;
    }

    /** The test's calls that target the rule's endpoints; all calls when none match (the rule may sit behind another call). */
    static List<Integer> callsFor(TestModel.TestCase tc, Rule r, Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps) {
        List<Integer> out = new ArrayList<>();
        List<Endpoints.Endpoint> le = callEps.get(tc);
        for (int i = 0; i < le.size(); i++) if (le.get(i) != null && r.endpoints.contains(le.get(i))) out.add(i);
        if (out.isEmpty()) for (int i = 0; i < tc.calls.size(); i++) out.add(i);
        out.add(-1);
        return out;
    }

    /** Records every assertion on the rule's status as evidence; true when there is one. */
    static boolean statusOk(TestModel.TestCase tc, List<Integer> calls, Rule r) {
        boolean found = false;
        for (TestModel.Assertion a : tc.assertions) {
            if (!a.kind.equals("status") || a.looseStatus || a.status == null || !calls.contains(a.call)) continue;
            if (r.status == null ? a.status >= 400 || r.statusSource != null && r.statusSource.contains("handler") : a.status.equals(r.status)) {
                r.evidence.add(new Rule.Evidence(tc, a, Rule.Evidence.STATUS));
                found = true;
            }
        }
        return found;
    }

    /** Records every assertion on a message or code the rule's response shows as evidence; true when there is one. */
    static boolean tokenOk(TestModel.TestCase tc, List<Integer> calls, Rule r) {
        if (r.visibleTokens.isEmpty()) return false;
        boolean found = false;
        for (TestModel.Assertion a : tc.assertions) {
            if (a.kind.equals("status") || !calls.contains(a.call)) continue;
            if (!a.strength.atLeast(TestModel.Strength.LOOSE)) continue;
            if (a.tokens.stream().noneMatch(t -> r.visibleTokens.stream().anyMatch(rt -> tokenMatch(t, rt)))) continue;
            r.evidence.add(new Rule.Evidence(tc, a, Rule.Evidence.TOKEN));
            found = true;
        }
        return found;
    }

    static boolean tokenMatch(String asserted, String rule) {
        String a = asserted.trim().toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
        String b = rule.trim().toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
        if (a.isEmpty() || b.isEmpty()) return false;
        if (a.equals(b)) return true;
        if (a.length() >= 4 && b.contains(a)) return true;
        return b.length() >= 6 && a.contains(b);
    }

    // ------------------------------------------------------------------ output

    void writeJson(List<Rule> rules, TestModel tm, Endpoints eps, Coverage cov, RuleExtractor ex, int matchedCalls,
                   int unmatchedCalls, List<String> unmatched, Set<String> unknownTestIds, Sources main, Sources tests,
                   SpringProps props, boolean coverageMode) throws IOException {
        Map<String, Object> j = new LinkedHashMap<>();
        j.put("tool", "business-rule-coverage " + VERSION);
        j.put("mode", coverageMode ? "coverage" : "static");
        j.put("coverage_source", cov.source);
        j.put("summary", summary(rules));
        List<Map<String, Object>> rl = new ArrayList<>();
        for (Rule r : rules) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", r.id);
            m.put("kind", r.kind);
            m.put("category", r.category);
            m.put("in_scope", r.inScope);
            if (r.outOfScopeReason != null) m.put("out_of_scope", r.outOfScopeReason);
            m.put("file", r.file);
            m.put("line", r.line);
            m.put("method", r.method);
            if (r.condition != null) m.put("condition", r.condition);
            m.put("exception", r.exception);
            if (r.field != null) m.put("field", r.field);
            m.put("status", r.status);
            m.put("status_source", r.statusSource);
            if (r.handler != null) m.put("handler", r.handler);
            m.put("message_tokens", r.messageTokens);
            m.put("code_tokens", r.codeTokens);
            m.put("visible_tokens", r.visibleTokens);
            m.put("endpoints", r.endpoints.stream().map(Endpoints.Endpoint::id).toList());
            m.put("distinguishable", r.distinguishable);
            if (!r.sameSignatureAs.isEmpty()) m.put("same_response_as", r.sameSignatureAs);
            m.put("verdict", r.verdict);
            m.put("fired_by", r.firedBy);
            m.put("status_asserted_by", r.statusAssertedBy);
            m.put("distinguished_by", r.distinguishedBy);
            m.put("evidence", r.evidence.stream().map(RuleCoverage::evidenceJson).toList());
            if (!r.notes.isEmpty()) m.put("notes", r.notes);
            rl.add(m);
        }
        j.put("rules", rl);
        j.put("endpoints", eps.all.stream().map(Endpoints.Endpoint::id).toList());
        Map<String, Object> t = new LinkedHashMap<>();
        t.put("test_methods", tm.tests.size());
        t.put("http_calls_matched", matchedCalls);
        t.put("http_calls_unmatched", unmatchedCalls);
        t.put("unmatched_examples", unmatched);
        j.put("tests", t);
        j.put("coverage_test_ids_without_source", unknownTestIds);
        j.put("coverage_warnings", cov.warnings);
        j.put("parse_errors", concat(main.parseErrors, tests.parseErrors));
        j.put("profile_files_not_applied", props.profileFiles);
        ObjectMapper om = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);
        om.writeValue(out.resolve("rules.json").toFile(), j);
    }

    static Map<String, Object> evidenceJson(Rule.Evidence e) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("test", e.test().id);
        m.put("at", e.assertion().file + ":" + e.assertion().line);
        m.put("shows", e.shows());
        m.put("asserts", GraphFacts.what(e.assertion()));
        return m;
    }

    static List<String> concat(List<String> a, List<String> b) {
        List<String> l = new ArrayList<>(a);
        l.addAll(b);
        return l;
    }

    Map<String, Object> summary(List<Rule> rules) {
        Map<String, Object> s = new LinkedHashMap<>();
        List<Rule> scoped = rules.stream().filter(r -> includeOutOfScope || r.inScope).toList();
        long sat = scoped.stream().filter(r -> r.verdict.startsWith("satisfied")).count();
        s.put("rules", rules.size());
        s.put("in_scope", scoped.size());
        s.put("satisfied", sat);
        s.put("ratio", scoped.isEmpty() ? 1.0 : Math.round(1000.0 * sat / scoped.size()) / 1000.0);
        Map<String, Long> byVerdict = new TreeMap<>();
        for (Rule r : scoped) byVerdict.merge(r.verdict, 1L, Long::sum);
        s.put("by_verdict", byVerdict);
        Map<String, Long> byKind = new TreeMap<>();
        for (Rule r : scoped) byKind.merge(r.kind, 1L, Long::sum);
        s.put("by_kind", byKind);
        s.put("indistinguishable_by_response", scoped.stream().filter(r -> r.distinguishable.equals("no")).count());
        return s;
    }

    String markdown(List<Rule> rules, TestModel tm, Endpoints eps, Coverage cov, boolean coverageMode, int matchedCalls,
                    int unmatchedCalls, List<String> unmatched, Set<String> unknownTestIds, Sources main, Sources tests) {
        StringBuilder b = new StringBuilder();
        List<Rule> scoped = rules.stream().filter(r -> includeOutOfScope || r.inScope).toList();
        long sat = scoped.stream().filter(r -> r.verdict.startsWith("satisfied")).count();
        b.append("# 업무 규칙 커버리지\n\n");
        b.append(String.format(Locale.ROOT, "- **충족 규칙 / 범위 안 규칙:** %d / %d = %.1f%%%n", sat, scoped.size(),
                scoped.isEmpty() ? 100.0 : 100.0 * sat / scoped.size()));
        b.append("- **방식:** ").append(coverageMode ? "테스트별 커버리지(" + cov.source + ")로 규칙이 발동한 테스트를 찾음"
                : "정적: 규칙의 엔드포인트를 부르는 테스트의 단언만 봄 (발동 여부는 확인하지 않음)").append("\n");
        b.append("- **규칙:** ").append(rules.size()).append("개 추출, 범위 밖 ").append(rules.size() - scoped.size()).append("개\n");
        b.append("- **테스트 메서드:** ").append(tm.tests.size()).append("개, HTTP 호출 ").append(matchedCalls).append("개 엔드포인트에 맞춤, ")
                .append(unmatchedCalls).append("개 못 맞춤\n");
        b.append("- **응답으로 구분 불가:** ").append(scoped.stream().filter(r -> r.distinguishable.equals("no")).count())
                .append("개 (같은 엔드포인트의 다른 규칙과 상태 코드와 응답 내용이 같음)\n\n");
        Map<String, Long> byVerdict = new TreeMap<>();
        for (Rule r : scoped) byVerdict.merge(r.verdict, 1L, Long::sum);
        b.append("| 판정 | 규칙 수 |\n|---|---|\n");
        byVerdict.forEach((k, v) -> b.append("| ").append(k).append(" | ").append(v).append(" |\n"));
        b.append("\n판정: satisfied = 발동한 테스트가 이 규칙을 구분하는 것(상태 코드가 유일하면 상태 코드, 아니면 메시지나 오류 코드)을 단언함; "
                + "status-only = 상태 코드만 단언함; fired-unasserted = 발동했지만 단언 없음; indistinguishable = 응답만으로는 다른 규칙과 구분할 수 없음; "
                + "not-fired / no-test = 발동한 테스트 없음 / 엔드포인트를 부르는 테스트 없음.\n\n");
        b.append("## 규칙\n\n| 위치 | 종류 | 조건 | 상태 | 응답에 보이는 것 | 구분 | 판정 | 근거 테스트 |\n|---|---|---|---|---|---|---|---|\n");
        for (Rule r : rules) {
            if (!includeOutOfScope && !r.inScope) continue;
            String evidence = !r.distinguishedBy.isEmpty() ? shortIds(r.distinguishedBy) : !r.statusAssertedBy.isEmpty()
                    ? shortIds(r.statusAssertedBy) : shortIds(r.firedBy);
            b.append("| `").append(r.file.substring(r.file.lastIndexOf('/') + 1)).append(":").append(r.line).append("` | ")
                    .append(r.kind).append(r.exception != null && !r.exception.equals("-") ? " " + r.exception : "").append(" | ")
                    .append(cell(r.condition)).append(" | ").append(r.status == null ? "?" : r.status).append(" | ")
                    .append(cell(String.join(", ", r.visibleTokens))).append(" | ").append(r.distinguishable).append(" | ")
                    .append(r.verdict).append(" | ").append(cell(evidence)).append(" |\n");
        }
        List<Rule> out = rules.stream().filter(r -> !r.inScope).toList();
        if (!out.isEmpty() && !includeOutOfScope) {
            b.append("\n## 범위 밖 규칙 (").append(out.size()).append(")\n\n");
            for (Rule r : out) b.append("- `").append(r.id).append("` ").append(r.kind).append(" ").append(r.exception == null ? "" : r.exception)
                    .append(": ").append(r.outOfScopeReason).append("\n");
        }
        if (!unmatched.isEmpty()) {
            b.append("\n## 엔드포인트에 못 맞춘 테스트 호출 (처음 ").append(unmatched.size()).append("개)\n\n");
            for (String u : unmatched) b.append("- ").append(u).append("\n");
            b.append("\n게이트웨이 경로나 기본 경로가 다르면 `--prefix-map /from=/to` 를 준다.\n");
        }
        if (!unknownTestIds.isEmpty()) {
            b.append("\n## 소스에서 못 찾은 커버리지 testId (").append(unknownTestIds.size()).append(")\n\n");
            unknownTestIds.stream().limit(30).forEach(id -> b.append("- ").append(id).append("\n"));
        }
        if (!cov.warnings.isEmpty()) {
            b.append("\n## 커버리지 경고\n\n");
            cov.warnings.stream().limit(30).forEach(w -> b.append("- ").append(w).append("\n"));
        }
        if (!main.parseErrors.isEmpty() || !tests.parseErrors.isEmpty()) {
            b.append("\n## 파싱 오류\n\n");
            concat(main.parseErrors, tests.parseErrors).forEach(e -> b.append("- ").append(e).append("\n"));
        }
        return b.toString();
    }

    static String shortIds(List<String> ids) {
        List<String> s = new ArrayList<>();
        for (String id : ids) {
            String x = id.substring(id.lastIndexOf('.') + 1);
            if (!s.contains(x)) s.add(x);
            if (s.size() >= 3) break;
        }
        String r = String.join(", ", s);
        return ids.size() > 3 ? r + " +" + (ids.size() - 3) : r;
    }

    static String cell(String s) {
        if (s == null) return "";
        String x = s.replace("|", "\\|").replace("\n", " ");
        return x.length() > 80 ? x.substring(0, 77) + "..." : x;
    }
}
