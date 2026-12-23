package qualityskills.springcov.assertions;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import qualityskills.springcov.core.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/**
 * Response and state assertion coverage: of the fields each endpoint returns, how many do the tests
 * check by value, and of the database fields each write endpoint changes, how many do the tests read
 * back (a later GET of the same resource, or a query in the test) and check.
 */
public final class AssertionCoverage {

    static final String VERSION = "1.0.0";
    static final String USAGE = """
            usage: assertion-coverage [--root DIR] [--main DIR]... [--tests DIR]... [--openapi FILE]
                                      [--prefix-map /from=/to]... [--include-html]
                                      [--min-response-ratio 0.0-1.0] [--min-db-ratio 0.0-1.0] [--out DIR] [--quiet]
              --main       main source roots (default: every src/main/java under --root)
              --tests      test source roots or repositories (default: src/test/java, src/integrationTest/java ...)
              --openapi    take endpoints and response fields from an OpenAPI 3 file instead of controller return types
              --prefix-map rewrite a path prefix the tests call before matching endpoints (gateway routes)
              --include-html  count @Controller methods that render views (excluded by default)
            Exit 1 when a --min-*-ratio is not met, 2 on a usage error.""";

    Path root = Paths.get(".");
    final List<Path> mainDirs = new ArrayList<>();
    final List<Path> testDirs = new ArrayList<>();
    Path openapi;
    final List<String[]> prefixMaps = new ArrayList<>();
    boolean includeHtml;
    Double minResponse;
    Double minDb;
    Path out = Paths.get("assertion-coverage");
    boolean quiet;
    int htmlCalls;

    public static void main(String[] args) throws Exception {
        AssertionCoverage ac = new AssertionCoverage();
        int code;
        try {
            ac.parse(args);
            code = ac.run();
        } catch (IllegalArgumentException e) {
            System.err.println("assertion-coverage: " + e.getMessage());
            System.err.println(USAGE);
            code = 2;
        }
        System.exit(code);
    }

    void parse(String[] a) {
        for (int i = 0; i < a.length; i++) {
            String k = a[i];
            switch (k) {
                case "--root" -> root = Paths.get(val(a, ++i, k));
                case "--main" -> mainDirs.add(Paths.get(val(a, ++i, k)));
                case "--tests" -> testDirs.add(Paths.get(val(a, ++i, k)));
                case "--openapi" -> openapi = Paths.get(val(a, ++i, k));
                case "--prefix-map" -> {
                    String v = val(a, ++i, k);
                    int eq = v.indexOf('=');
                    if (eq <= 0) throw new IllegalArgumentException("--prefix-map needs /from=/to");
                    prefixMaps.add(new String[]{v.substring(0, eq), v.substring(eq + 1)});
                }
                case "--include-html" -> includeHtml = true;
                case "--min-response-ratio" -> minResponse = num(val(a, ++i, k), k);
                case "--min-db-ratio" -> minDb = num(val(a, ++i, k), k);
                case "--out" -> out = Paths.get(val(a, ++i, k));
                case "--quiet" -> quiet = true;
                case "--version" -> {
                    System.out.println("assertion-coverage " + VERSION);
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

    static double num(String v, String k) {
        try {
            return Double.parseDouble(v);
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException(k + " needs a number");
        }
    }

    static String val(String[] a, int i, String k) {
        if (i >= a.length) throw new IllegalArgumentException(k + " needs a value");
        return a[i];
    }

    static List<Path> testRoots(Path root, List<Path> given) throws IOException {
        String[] suffixes = {"src/test/java", "src/integrationTest/java", "src/it/java", "src/testIntegration/java",
                "src/blackboxTest/java", "src/e2eTest/java", "src/apiTest/java"};
        if (given.isEmpty()) return Sources.findDirs(root, suffixes);
        List<Path> out = new ArrayList<>();
        for (Path g : given) {
            if (g.toString().endsWith("java")) out.add(g);
            else {
                List<Path> f = Sources.findDirs(g, suffixes);
                out.addAll(f.isEmpty() ? List.of(g) : f);
            }
        }
        return out;
    }

    // ------------------------------------------------------------------ model

    static final class EndpointResult {
        Endpoints.Endpoint ep;
        ResponseSchema.Body body;
        final Map<String, TestModel.Strength> fieldStrength = new LinkedHashMap<>();
        final Set<String> tests = new TreeSet<>();
        final Set<String> assertedNotInSchema = new TreeSet<>();
        int successCalls;
        // writes
        EntityWrites.Write write;
        final Map<String, Set<String>> verified = new TreeMap<>(); // entity -> verified fields
        final Set<String> readBackTests = new TreeSet<>();
        final Set<String> writeTests = new TreeSet<>();
    }

    static String norm(String p) {
        if (p == null) return "";
        return p.replace("[]", "").replaceAll("\\.+", ".").replaceAll("^\\.|\\.$", "");
    }

    static String leaf(String p) {
        String n = norm(p);
        int d = n.lastIndexOf('.');
        return d >= 0 ? n.substring(d + 1) : n;
    }

    int run() throws Exception {
        root = root.toAbsolutePath().normalize();
        List<Path> mains = mainDirs.isEmpty() ? Sources.findDirs(root, "src/main/java") : mainDirs;
        if (mains.isEmpty() && openapi == null) throw new IllegalArgumentException("no main sources (src/main/java) under " + root);
        Sources main = Sources.load(root, mains);
        Sources tests = Sources.load(root, testRoots(root, testDirs));
        SpringProps props = SpringProps.load(root);
        CallGraph graph = new CallGraph(main);
        ResponseSchema schema = new ResponseSchema(main, graph);
        EntityWrites writes = new EntityWrites(main, graph);

        List<EndpointResult> results = new ArrayList<>();
        Endpoints eps = Endpoints.extract(main);
        int html = 0;
        if (openapi != null) {
            Map<Endpoints.Endpoint, ResponseSchema.Body> spec = ResponseSchema.fromOpenApi(openapi);
            // join with controllers for the write analysis
            PathMatch byCtrl = new PathMatch(eps.all, props, List.of());
            for (Map.Entry<Endpoints.Endpoint, ResponseSchema.Body> en : spec.entrySet()) {
                EndpointResult r = new EndpointResult();
                Endpoints.Endpoint ctrl = byCtrl.match(en.getKey().method, en.getKey().path);
                r.ep = ctrl != null ? new Endpoints.Endpoint(en.getKey().method, en.getKey().path, ctrl.module, ctrl.handler,
                        ctrl.controller, false, ctrl.returnType, "openapi") : en.getKey();
                r.body = en.getValue();
                results.add(r);
            }
        } else {
            for (Endpoints.Endpoint e : eps.all) {
                if (e.html && !includeHtml) {
                    html++;
                    continue;
                }
                EndpointResult r = new EndpointResult();
                r.ep = e;
                r.body = schema.fromController(e);
                results.add(r);
            }
        }
        for (EndpointResult r : results) {
            for (String f : r.body.fields) r.fieldStrength.put(f, TestModel.Strength.NONE);
            if (r.ep.isWrite()) r.write = writes.of(r.ep);
        }

        TestModel tm = TestModel.build(tests, main);
        List<Endpoints.Endpoint> all = new ArrayList<>(results.stream().map(r -> r.ep).toList());
        Set<Endpoints.Endpoint> htmlEps = Collections.newSetFromMap(new IdentityHashMap<>());
        if (openapi == null && !includeHtml) for (Endpoints.Endpoint e : eps.all) if (e.html) {
            all.add(e);
            htmlEps.add(e);
        }
        PathMatch pm = new PathMatch(all, props, prefixMaps);
        IdentityHashMap<Endpoints.Endpoint, EndpointResult> byEp = new IdentityHashMap<>();
        for (EndpointResult r : results) byEp.put(r.ep, r);
        int matched = 0, unmatched = 0;
        htmlCalls = 0;
        List<String> unmatchedExamples = new ArrayList<>();
        for (TestModel.TestCase tc : tm.tests) {
            List<EndpointResult> callEp = new ArrayList<>();
            for (TestModel.Call c : tc.calls) {
                Endpoints.Endpoint e = pm.match(c.method, c.rawPath);
                if (e != null && htmlEps.contains(e)) {
                    htmlCalls++;
                    callEp.add(null);
                    continue;
                }
                callEp.add(e == null ? null : byEp.get(e));
                if (e != null) matched++;
                else {
                    unmatched++;
                    if (unmatchedExamples.size() < 50) unmatchedExamples.add(c.method + " " + c.rawPath + "  (" + c.file + ":" + c.line + ")");
                }
            }
            for (int i = 0; i < tc.calls.size(); i++) {
                EndpointResult r = callEp.get(i);
                if (r == null) continue;
                List<TestModel.Assertion> as = tc.assertionsFor(i);
                if (isErrorCall(as)) continue;
                r.successCalls++;
                r.tests.add(tc.id);
                applyResponse(r, as);
                if (r.write != null && !r.write.fields.isEmpty()) {
                    r.writeTests.add(tc.id);
                    readBack(tc, i, r, callEp);
                }
            }
        }

        Files.createDirectories(out);
        Map<String, Object> summary = summary(results);
        writeJson(results, summary, tm, matched, unmatched, unmatchedExamples, main, tests, html);
        Files.writeString(out.resolve("report.md"), markdown(results, summary, tm, matched, unmatched, unmatchedExamples, main, tests, html),
                StandardCharsets.UTF_8);
        double rr = (Double) summary.get("response_ratio");
        double dr = (Double) summary.get("db_ratio");
        if (!quiet) {
            System.out.printf(Locale.ROOT, "assertion-coverage: response fields %d/%d checked by value = %.1f%%, write endpoints %d/%d read back = %.1f%%, %d tests, report %s%n",
                    summary.get("response_fields_value"), summary.get("response_fields"), rr * 100,
                    summary.get("write_endpoints_read_back"), summary.get("write_endpoints"), dr * 100, tm.tests.size(), out.resolve("report.md"));
        }
        int code = 0;
        if (minResponse != null && rr + 1e-9 < minResponse) {
            System.err.printf(Locale.ROOT, "assertion-coverage: response ratio %.1f%% is below %.1f%%%n", rr * 100, minResponse * 100);
            code = 1;
        }
        if (minDb != null && dr + 1e-9 < minDb) {
            System.err.printf(Locale.ROOT, "assertion-coverage: db ratio %.1f%% is below %.1f%%%n", dr * 100, minDb * 100);
            code = 1;
        }
        return code;
    }

    /** A call whose test expects an error status: its body is an error body, not the endpoint's response. */
    static boolean isErrorCall(List<TestModel.Assertion> as) {
        for (TestModel.Assertion a : as) if (a.kind.equals("status") && a.status != null && a.status >= 400) return true;
        return false;
    }

    static TestModel.Strength max(TestModel.Strength a, TestModel.Strength b) {
        return a.ordinal() >= b.ordinal() ? a : b;
    }

    void applyResponse(EndpointResult r, List<TestModel.Assertion> as) {
        for (TestModel.Assertion a : as) {
            switch (a.kind) {
                case "field", "whole", "json", "body" -> {
                    List<String> paths = new ArrayList<>();
                    if (a.kind.equals("json")) {
                        for (String t : a.tokens) if (t.startsWith("@")) paths.add(t.substring(1));
                    } else paths.add(a.field == null ? "" : a.field);
                    for (String ap0 : paths) {
                        if (ap0.equals("?")) continue;
                        String ap = norm(ap0);
                        boolean subtree = a.kind.equals("whole") || a.kind.equals("json") || a.strength == TestModel.Strength.VALUE;
                        boolean hit = false;
                        for (String f : r.fieldStrength.keySet()) {
                            String nf = norm(f);
                            boolean match = nf.equals(ap) || (subtree && (ap.isEmpty() || nf.startsWith(ap + ".")));
                            if (a.kind.equals("body") && !ap.isEmpty()) match = nf.equals(ap);
                            if (a.kind.equals("body") && ap.isEmpty()) match = nf.isEmpty();
                            if (!match) continue;
                            if (a.kind.equals("whole") && (a.ignored.contains(leaf(f)) || a.ignored.contains(nf))) continue;
                            r.fieldStrength.put(f, max(r.fieldStrength.get(f), a.strength));
                            hit = true;
                        }
                        if (!hit && !ap.isEmpty() && !a.kind.equals("body")) r.assertedNotInSchema.add(ap0);
                    }
                }
                default -> {
                }
            }
        }
    }

    /** Later in the same test: a GET of a related path or a database read, with value assertions on changed fields. */
    void readBack(TestModel.TestCase tc, int writeIdx, EndpointResult w, List<EndpointResult> callEp) {
        TestModel.Call wc = tc.calls.get(writeIdx);
        boolean any = false;
        for (int j = writeIdx + 1; j < tc.calls.size(); j++) {
            EndpointResult r = callEp.get(j);
            TestModel.Call rc = tc.calls.get(j);
            if (r == null || !rc.method.equals("GET") || !related(w.ep.path, r.ep.path)) continue;
            if (laterWrite(tc, writeIdx, j, w, callEp)) continue; // the read checks the most recent write
            List<TestModel.Assertion> as = tc.assertionsFor(j);
            for (Map.Entry<String, Set<String>> en : w.write.fields.entrySet()) {
                for (String ef : en.getValue()) {
                    if (ef.equals("(deleted)")) {
                        for (TestModel.Assertion a : as) {
                            if (a.kind.equals("status") && a.status != null && (a.status == 404 || a.status == 410)) {
                                verify(w, en.getKey(), ef);
                                any = true;
                            }
                        }
                        continue;
                    }
                    for (TestModel.Assertion a : as) {
                        if (a.strength != TestModel.Strength.VALUE) continue;
                        if (covers(a, ef, r)) {
                            verify(w, en.getKey(), ef);
                            any = true;
                        }
                    }
                }
            }
        }
        for (TestModel.Assertion a : tc.assertions) {
            if (!a.kind.equals("db") || a.seq < wc.seq) continue;
            for (Map.Entry<String, Set<String>> en : w.write.fields.entrySet()) {
                if (!dbMatches(a.db, en.getKey())) continue;
                for (String ef : en.getValue()) {
                    boolean ok = ef.equals("(deleted)") ? a.strength.atLeast(TestModel.Strength.SHAPE)
                            : a.strength == TestModel.Strength.VALUE && (norm(a.field).isEmpty() || leaf(a.field).equalsIgnoreCase(ef));
                    if (ok) {
                        verify(w, en.getKey(), ef);
                        any = true;
                    }
                }
            }
        }
        if (any) w.readBackTests.add(tc.id);
    }

    static boolean laterWrite(TestModel.TestCase tc, int writeIdx, int readIdx, EndpointResult w, List<EndpointResult> callEp) {
        for (int k = writeIdx + 1; k < readIdx; k++) {
            EndpointResult o = callEp.get(k);
            if (o != null && o.ep.isWrite() && related(w.ep.path, o.ep.path) && !isErrorCall(tc.assertionsFor(k))) return true;
        }
        return false;
    }

    static boolean covers(TestModel.Assertion a, String entityField, EndpointResult readEp) {
        if (a.kind.equals("json")) {
            for (String t : a.tokens) if (t.startsWith("@") && leaf(t.substring(1)).equalsIgnoreCase(entityField)) return true;
            return false;
        }
        if (a.kind.equals("field") && leaf(a.field).equalsIgnoreCase(entityField)) return true;
        if (a.kind.equals("whole") || a.kind.equals("field")) {
            String ap = norm(a.field);
            for (String f : readEp.fieldStrength.keySet()) {
                String nf = norm(f);
                if ((ap.isEmpty() || nf.startsWith(ap + ".") || nf.equals(ap)) && leaf(f).equalsIgnoreCase(entityField)
                        && !a.ignored.contains(leaf(f))) return a.kind.equals("whole") || !nf.equals(ap) || true;
            }
        }
        return false;
    }

    static boolean dbMatches(String hint, String entity) {
        if (hint == null || hint.equals("db") || entity.equals("?")) return true;
        String h = hint.replaceFirst("^(entity|table):", "").toLowerCase(Locale.ROOT).replace("_", "");
        String e = entity.replaceFirst("^table:", "").toLowerCase(Locale.ROOT).replace("_", "");
        return h.equals(e) || h.equals(e + "s") || e.equals(h + "s") || h.endsWith("." + e);
    }

    void verify(EndpointResult w, String entity, String field) {
        w.verified.computeIfAbsent(entity, k -> new TreeSet<>()).add(field);
    }

    /** One path is a segment prefix of the other, sharing at least one literal segment other than api/v1. */
    static boolean related(String a, String b) {
        String[] x = segs(a), y = segs(b);
        int n = Math.min(x.length, y.length);
        int literal = 0;
        for (int i = 0; i < n; i++) {
            boolean vx = x[i].startsWith("{"), vy = y[i].startsWith("{");
            if (vx && vy) continue;
            if (vx != vy || !x[i].equals(y[i])) return false;
            if (!x[i].matches("(?i)api|v\\d+|rest|public|internal")) literal++;
        }
        return literal >= 1;
    }

    static String[] segs(String p) {
        String s = p.startsWith("/") ? p.substring(1) : p;
        return s.isEmpty() ? new String[0] : s.split("/");
    }

    // ------------------------------------------------------------------ output

    Map<String, Object> summary(List<EndpointResult> results) {
        Map<String, Object> s = new LinkedHashMap<>();
        int fields = 0, value = 0, shape = 0, presence = 0, weak = 0, endpointsWithBody = 0, endpointsTested = 0, unknown = 0;
        for (EndpointResult r : results) {
            if (r.body.unknown != null && r.body.fields.size() <= 1) unknown++;
            if (r.fieldStrength.isEmpty()) continue;
            endpointsWithBody++;
            if (r.successCalls > 0) endpointsTested++;
            for (TestModel.Strength st : r.fieldStrength.values()) {
                fields++;
                switch (st) {
                    case VALUE -> value++;
                    case SHAPE -> shape++;
                    case PRESENCE -> presence++;
                    case LOOSE, NEGATIVE -> weak++;
                    default -> {
                    }
                }
            }
        }
        s.put("endpoints", results.size());
        s.put("endpoints_with_body", endpointsWithBody);
        s.put("endpoints_with_body_called", endpointsTested);
        s.put("endpoints_body_unknown", unknown);
        s.put("response_fields", fields);
        s.put("response_fields_value", value);
        s.put("response_fields_shape_only", shape);
        s.put("response_fields_presence_only", presence);
        s.put("response_fields_weak_only", weak);
        s.put("response_ratio", fields == 0 ? 1.0 : Math.round(1000.0 * value / fields) / 1000.0);
        int we = 0, wr = 0, cf = 0, vf = 0, noWrite = 0;
        for (EndpointResult r : results) {
            if (r.write == null) continue;
            if (r.write.fields.isEmpty()) {
                noWrite++;
                continue;
            }
            we++;
            if (!r.verified.isEmpty()) wr++;
            for (Map.Entry<String, Set<String>> en : r.write.fields.entrySet()) {
                cf += en.getValue().size();
                vf += r.verified.getOrDefault(en.getKey(), Set.of()).size();
            }
        }
        s.put("write_endpoints", we);
        s.put("write_endpoints_read_back", wr);
        s.put("write_endpoints_without_db_write", noWrite);
        s.put("db_ratio", we == 0 ? 1.0 : Math.round(1000.0 * wr / we) / 1000.0);
        s.put("changed_fields", cf);
        s.put("changed_fields_verified", vf);
        s.put("changed_field_ratio", cf == 0 ? 1.0 : Math.round(1000.0 * vf / cf) / 1000.0);
        return s;
    }

    void writeJson(List<EndpointResult> results, Map<String, Object> summary, TestModel tm, int matched, int unmatched,
                   List<String> unmatchedExamples, Sources main, Sources tests, int html) throws IOException {
        Map<String, Object> j = new LinkedHashMap<>();
        j.put("tool", "response-assertion-coverage " + VERSION);
        j.put("schema_source", openapi != null ? "openapi" : "controller");
        j.put("summary", summary);
        List<Map<String, Object>> el = new ArrayList<>();
        for (EndpointResult r : results) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("endpoint", r.ep.id());
            if (r.ep.handler != null) m.put("handler", Sources.binaryName(r.ep.controller) + "#" + r.ep.handler.getNameAsString());
            m.put("body_type", r.body.type);
            if (r.body.unknown != null) m.put("body_unknown", r.body.unknown);
            Map<String, String> fs = new LinkedHashMap<>();
            r.fieldStrength.forEach((k, v) -> fs.put(k.isEmpty() ? "(body)" : k, v.name().toLowerCase(Locale.ROOT)));
            m.put("fields", fs);
            m.put("tests", r.tests);
            if (!r.assertedNotInSchema.isEmpty()) m.put("asserted_not_in_schema", r.assertedNotInSchema);
            if (r.write != null) {
                Map<String, Object> w = new LinkedHashMap<>();
                w.put("changes", r.write.fields);
                w.put("fields_assumed_all", r.write.fieldsUnknown);
                w.put("evidence", r.write.evidence);
                w.put("verified", r.verified);
                w.put("write_tests", r.writeTests);
                w.put("read_back_tests", r.readBackTests);
                m.put("db", w);
            }
            el.add(m);
        }
        j.put("endpoints", el);
        j.put("html_endpoints_excluded", html);
        Map<String, Object> t = new LinkedHashMap<>();
        t.put("test_methods", tm.tests.size());
        t.put("http_calls_matched", matched);
        t.put("http_calls_unmatched", unmatched);
        t.put("http_calls_to_html_endpoints", htmlCalls);
        t.put("unmatched_examples", unmatchedExamples);
        j.put("tests", t);
        List<String> pe = new ArrayList<>(main.parseErrors);
        pe.addAll(tests.parseErrors);
        j.put("parse_errors", pe);
        new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT).writeValue(out.resolve("assertion-coverage.json").toFile(), j);
    }

    String markdown(List<EndpointResult> results, Map<String, Object> s, TestModel tm, int matched, int unmatched,
                    List<String> unmatchedExamples, Sources main, Sources tests, int html) {
        StringBuilder b = new StringBuilder();
        b.append("# 응답·상태 단언 커버리지\n\n");
        b.append(String.format(Locale.ROOT, "- **응답 필드 값 단언:** %s / %s = %.1f%% (존재만 %s, 크기·모양만 %s, 느슨함 %s)%n",
                s.get("response_fields_value"), s.get("response_fields"), 100 * (Double) s.get("response_ratio"),
                s.get("response_fields_presence_only"), s.get("response_fields_shape_only"), s.get("response_fields_weak_only")));
        b.append(String.format(Locale.ROOT, "- **쓰기 뒤 다시 읽어 확인:** 엔드포인트 %s / %s = %.1f%%, 바뀐 필드 %s / %s = %.1f%%%n",
                s.get("write_endpoints_read_back"), s.get("write_endpoints"), 100 * (Double) s.get("db_ratio"),
                s.get("changed_fields_verified"), s.get("changed_fields"), 100 * (Double) s.get("changed_field_ratio")));
        b.append("- **응답 필드 출처:** ").append(openapi != null ? "OpenAPI 문서 " + openapi.getFileName() : "컨트롤러 반환 타입(DTO를 펼침)").append("\n");
        b.append("- **엔드포인트:** ").append(results.size()).append("개 (본문 있음 ").append(s.get("endpoints_with_body"))
                .append(", 그중 테스트가 성공 응답을 받는 것 ").append(s.get("endpoints_with_body_called")).append(", 본문 타입 모름 ")
                .append(s.get("endpoints_body_unknown")).append(", HTML 화면 제외 ").append(html).append(")\n");
        b.append("- **테스트 메서드:** ").append(tm.tests.size()).append("개, HTTP 호출 ").append(matched).append("개 맞춤, ")
                .append(unmatched).append("개 못 맞춤, HTML 화면 호출 ").append(htmlCalls).append("개 뺌\n");
        b.append("- **DB 쓰기를 못 찾은 쓰기 엔드포인트:** ").append(s.get("write_endpoints_without_db_write")).append("개 (분모에서 뺌)\n\n");
        b.append("## 엔드포인트별 응답 필드\n\n| 엔드포인트 | 본문 | 필드 | 값 | 존재만 | 단언 안 함 (일부) | 테스트 |\n|---|---|---|---|---|---|---|\n");
        for (EndpointResult r : results) {
            int total = r.fieldStrength.size();
            long v = r.fieldStrength.values().stream().filter(x -> x == TestModel.Strength.VALUE).count();
            long p = r.fieldStrength.values().stream().filter(x -> x == TestModel.Strength.PRESENCE).count();
            List<String> none = r.fieldStrength.entrySet().stream().filter(e -> e.getValue() == TestModel.Strength.NONE)
                    .map(e -> e.getKey().isEmpty() ? "(body)" : e.getKey()).limit(5).toList();
            b.append("| `").append(r.ep.method).append(" ").append(r.ep.path).append("` | ").append(cell(r.body.type))
                    .append(r.body.unknown != null ? " ⚠" : "").append(" | ").append(total).append(" | ").append(v).append(" | ").append(p)
                    .append(" | ").append(cell(String.join(", ", none))).append(" | ").append(r.tests.size()).append(" |\n");
        }
        b.append("\n⚠ = 본문 타입을 정적으로 다 알 수 없음 (`assertion-coverage.json` 의 body_unknown).\n");
        b.append("\n## 쓰기 엔드포인트의 DB 확인\n\n| 엔드포인트 | 바꾸는 것 | 다시 읽어 확인한 것 | 쓰기 테스트 | 확인한 테스트 |\n|---|---|---|---|---|\n");
        for (EndpointResult r : results) {
            if (r.write == null) continue;
            String changes = r.write.fields.isEmpty() ? "(DB 쓰기 못 찾음)" : fmt(r.write.fields)
                    + (r.write.fieldsUnknown.isEmpty() ? "" : " (필드 추정: 전체)");
            b.append("| `").append(r.ep.method).append(" ").append(r.ep.path).append("` | ").append(cell(changes)).append(" | ")
                    .append(cell(fmt(r.verified))).append(" | ").append(r.writeTests.size()).append(" | ").append(r.readBackTests.size()).append(" |\n");
        }
        List<String> notInSchema = new ArrayList<>();
        for (EndpointResult r : results) for (String f : r.assertedNotInSchema) notInSchema.add("`" + r.ep.method + " " + r.ep.path + "` " + f);
        if (!notInSchema.isEmpty()) {
            b.append("\n## 단언했지만 스키마에 없는 경로 (").append(notInSchema.size()).append(")\n\n");
            notInSchema.stream().limit(40).forEach(x -> b.append("- ").append(x).append("\n"));
            b.append("\n스키마가 덜 읽혔거나(본문 타입 추론 실패) 테스트가 없는 필드를 단언한 경우다.\n");
        }
        if (!unmatchedExamples.isEmpty()) {
            b.append("\n## 엔드포인트에 못 맞춘 테스트 호출 (처음 ").append(unmatchedExamples.size()).append("개)\n\n");
            unmatchedExamples.forEach(x -> b.append("- ").append(x).append("\n"));
            b.append("\n게이트웨이 경로나 기본 경로가 다르면 `--prefix-map /from=/to` 를 준다.\n");
        }
        if (!main.parseErrors.isEmpty() || !tests.parseErrors.isEmpty()) {
            b.append("\n## 파싱 오류\n\n");
            main.parseErrors.forEach(e -> b.append("- ").append(e).append("\n"));
            tests.parseErrors.forEach(e -> b.append("- ").append(e).append("\n"));
        }
        return b.toString();
    }

    static String fmt(Map<String, Set<String>> m) {
        List<String> parts = new ArrayList<>();
        m.forEach((k, v) -> parts.add(k + "(" + String.join(", ", v) + ")"));
        return String.join("; ", parts);
    }

    static String cell(String s) {
        if (s == null) return "";
        String x = s.replace("|", "\\|").replace("\n", " ");
        return x.length() > 90 ? x.substring(0, 87) + "..." : x;
    }
}
