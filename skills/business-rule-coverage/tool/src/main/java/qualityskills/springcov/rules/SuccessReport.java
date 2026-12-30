package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.MethodCallExpr;
import qualityskills.springcov.core.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.function.Function;

/**
 * Verdicts, success-rules.json and success-report.md for success rules, whatever engine found them. The number stands
 * beside the rejection-rule ratio: it never enters --min-ratio.
 */
final class SuccessReport {
    final String engine;
    final List<SuccessRule> rules;
    final List<SuccessRule.Skipped> skipped;

    SuccessReport(String engine, List<SuccessRule> rules, List<SuccessRule.Skipped> skipped) {
        this.engine = engine;
        this.rules = rules;
        this.skipped = skipped;
    }

    // ------------------------------------------------------------------ verdicts

    /** satisfied: a test took the branch and checked a value that would differ without it. */
    void judge(boolean coverage, Coverage cov, TestModel tm, Map<TestModel.TestCase, List<Endpoints.Endpoint>> callEps,
               Function<String, TestModel.TestCase> resolve) {
        for (SuccessRule r : rules) {
            Map<String, TestModel.TestCase> fired = new TreeMap<>();
            if (coverage) {
                Set<String> ids = new TreeSet<>();
                if (r.kind.equals("filter") && cov.hasLambdaAt(r.file, r.decidingLine)) {
                    ids.addAll(cov.testsRunningLambdaAt(r.file, r.decidingLine));
                } else if (r.kind.equals("if")) {
                    for (int l : r.takenLines) ids.addAll(cov.testsCovering(r.file, l, l));
                    if (!r.takenLines.isEmpty() && r.lines.containsAll(r.takenLines)) {
                        r.notes.add("the branch is on the same line as its condition: line coverage cannot show that it was taken");
                    }
                } else {
                    ids.addAll(cov.testsCovering(r.file, r.line, r.line));
                    r.notes.add("line coverage cannot show which side was taken");
                }
                for (String id : ids) fired.put(id, resolve.apply(id));
            } else {
                for (TestModel.TestCase tc : tm.tests) {
                    if (callEps.get(tc).stream().anyMatch(e -> e != null && r.endpoints.contains(e))) fired.put(tc.id, tc);
                }
            }
            r.firedBy.addAll(fired.keySet());
            for (TestModel.TestCase tc : fired.values()) {
                if (tc == null) continue;
                List<Endpoints.Endpoint> called = callEps.get(tc);
                int first = -1;
                for (int i = 0; i < called.size() && first < 0; i++) if (called.get(i) != null && r.endpoints.contains(called.get(i))) first = i;
                if (first < 0) continue;
                for (TestModel.Assertion a : tc.assertions) {
                    if (a.kind.equals("status") || a.call >= 0 && a.call < first) continue;
                    String how = checks(r, a, coverage);
                    if (how == null) continue;
                    String file = a.file == null ? "?" : a.file.substring(a.file.lastIndexOf('/') + 1);
                    (how.startsWith("value ") ? r.satisfiedBy : r.weakBy).add(tc.id + " @ " + file + ":"
                            + a.node.getEnd().map(p -> p.line).orElse(a.line) + " " + how.substring(how.indexOf(' ') + 1));
                }
            }
            r.verdict = !r.satisfiedBy.isEmpty() ? "satisfied" : !r.weakBy.isEmpty() ? "weak-assertion"
                    : !r.firedBy.isEmpty() ? (coverage ? "fired-unasserted" : "unasserted") : coverage ? "not-fired" : "no-test";
        }
    }

    static String leaf(String s) {
        String x = s.replace("[]", "").replaceFirst("^(response|db|view):", "");
        return x.substring(x.lastIndexOf('.') + 1);
    }

    static final Set<String> PARTIAL = Set.of("containsString", "containsStringIgnoringCase", "startsWith", "endsWith", "contains",
            "stringContainsInOrder", "matchesPattern", "matchesRegex", "matches", "containsPattern", "containsIgnoringCase");

    /** "value ..." when the assertion would fail without the rule, "weak ..." when it looks at the same place but would not. */
    static String checks(SuccessRule r, TestModel.Assertion a, boolean coverage) {
        String field = a.field == null ? "" : a.field;
        if (r.kind.equals("filter")) return filterCheck(r, a, field);
        for (String s : r.effects) {
            if (leaf(s).isEmpty() || !leaf(s).equalsIgnoreCase(leaf(field))) continue;
            return (a.strength == TestModel.Strength.VALUE ? "value " : "weak ") + field + " " + a.tokens;
        }
        if (!r.effects.contains("response:")) return null;
        boolean named = r.literals.stream().anyMatch(l -> l.length() > 1 && a.tokens.stream().anyMatch(t -> t.contains(l)));
        if (field.isEmpty()) { // the whole body: a plain string answer has no field name
            if (!Set.of("body", "whole", "field", "json").contains(a.kind)) return null;
            boolean decided = named || r.literals.isEmpty() || coverage && calls(a).stream().noneMatch(PARTIAL::contains);
            return (a.strength == TestModel.Strength.VALUE && decided ? "value " : "weak ") + "body " + a.tokens;
        }
        return named && a.strength == TestModel.Strength.VALUE ? "value " + field + " " + a.tokens : null;
    }

    static String filterCheck(SuccessRule r, TestModel.Assertion a, String field) {
        if (!Set.of("field", "body", "whole", "json", "other").contains(a.kind)) return null;
        Set<String> calls = calls(a);
        String src = a.node instanceof MethodCallExpr m ? m.getNameAsString() + m.getArguments() : "";
        boolean onRuleField = !leaf(field).isEmpty() && r.condition.toLowerCase(Locale.ROOT).contains(leaf(field).toLowerCase(Locale.ROOT));
        boolean every = (calls.contains("everyItem") || calls.contains("allMatch") || calls.contains("allSatisfy")) && onRuleField;
        boolean exact = calls.contains("hasSize") || src.contains("size()") && (calls.contains("equalTo") || calls.contains("is")) && !calls.toString().contains("Than")
                || calls.contains("contains") || calls.contains("containsInAnyOrder") || calls.contains("containsExactly") || calls.contains("containsExactlyInAnyOrder")
                || calls.contains("doesNotContain") || calls.contains("not") && (calls.contains("hasItem") || calls.contains("hasItems"));
        return (every || exact ? "value " : "weak ") + src;
    }

    /** Names of the matcher calls an assertion uses. */
    static Set<String> calls(TestModel.Assertion a) {
        Set<String> out = new TreeSet<>();
        if (!(a.node instanceof MethodCallExpr link)) return out;
        out.add(link.getNameAsString());
        for (Expression e : link.getArguments()) for (MethodCallExpr m : e.findAll(MethodCallExpr.class)) out.add(m.getNameAsString());
        if (link.getNameAsString().equals("assertThat")) { // assertThat(x).contains(..): the matcher follows in the chain
            Node n = link;
            while (n.getParentNode().orElse(null) instanceof MethodCallExpr up && up.getScope().orElse(null) == n) {
                out.add(up.getNameAsString());
                n = up;
            }
        }
        return out;
    }

    // ------------------------------------------------------------------ output

    long count(String group, boolean satisfiedOnly) {
        return rules.stream().filter(r -> r.group.equals(group) && (!satisfiedOnly || r.verdict.equals("satisfied"))).count();
    }

    void write(Path out, boolean coverage, boolean quiet) throws IOException {
        rules.sort(Comparator.comparing((SuccessRule r) -> r.file).thenComparingInt(r -> r.line).thenComparing(r -> r.kind).thenComparing(r -> r.condition));
        long total = count("rule", false), satisfied = count("rule", true);
        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("rules", total);
        summary.put("satisfied", satisfied);
        summary.put("ratio", total == 0 ? null : Math.round(1000.0 * satisfied / total) / 1000.0);
        summary.put("presence", count("presence", false));
        summary.put("presence_satisfied", count("presence", true));
        summary.put("skipped", skipped.size());
        Map<String, Integer> by = new TreeMap<>();
        List<Map<String, Object>> list = new ArrayList<>();
        for (SuccessRule r : rules) {
            if (r.group.equals("rule")) by.merge(r.verdict, 1, Integer::sum);
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", r.id());
            m.put("kind", r.kind);
            m.put("group", r.group);
            m.put("file", r.file);
            m.put("lines", r.lines);
            m.put("method", r.method);
            m.put("condition", r.condition);
            m.put("effects", r.effects);
            m.put("endpoints", r.endpoints.stream().map(Endpoints.Endpoint::id).sorted().toList());
            m.put("verdict", r.verdict);
            m.put("fired_by", r.firedBy);
            m.put("satisfied_by", r.satisfiedBy);
            m.put("weak_by", r.weakBy);
            m.put("notes", r.notes);
            list.add(m);
        }
        Map<String, Object> j = new LinkedHashMap<>();
        j.put("engine", engine);
        j.put("mode", coverage ? "coverage" : "static");
        j.put("summary", summary);
        j.put("by_verdict", by);
        j.put("skipped", skipped.stream().map(s -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("file", s.file());
            m.put("method", s.method());
            m.put("reason", s.reason());
            return m;
        }).toList());
        j.put("rules", list);
        Files.createDirectories(out);
        new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT).writeValue(out.resolve("success-rules.json").toFile(), j);
        Files.writeString(out.resolve("success-report.md"), markdown(coverage, total, satisfied), StandardCharsets.UTF_8);
        if (!quiet) {
            System.out.printf(Locale.ROOT, "success-rules (%s): %d rules, %d satisfied = %s [%s mode], %d presence checks apart, report %s%n", engine, total, satisfied,
                    percent(satisfied, total), coverage ? "coverage" : "static", count("presence", false), out.resolve("success-report.md"));
        }
        for (SuccessRule.Skipped s : skipped) {
            System.err.printf("success-rules (%s): WARNING not read to the end: %s%s: %s%n", engine, s.file(), s.method() == null ? "" : " " + s.method(), s.reason());
        }
    }

    static String percent(long a, long b) {
        return b == 0 ? "-" : String.format(Locale.ROOT, "%.1f%%", 100.0 * a / b);
    }

    String markdown(boolean coverage, long total, long satisfied) {
        StringBuilder b = new StringBuilder("# 성공 규칙 보고서\n\n");
        if (!skipped.isEmpty()) {
            b.append("> **끝까지 읽지 못한 곳이 ").append(skipped.size()).append("군데 있다.** 아래 숫자에는 그곳의 규칙이 없다.\n\n");
            b.append("| 파일 | 메서드 | 이유 |\n|---|---|---|\n");
            for (SuccessRule.Skipped s : skipped) b.append("| ").append(cell(s.file())).append(" | ").append(s.method() == null ? "(파일 전체)" : cell(s.method())).append(" | ").append(cell(s.reason())).append(" |\n");
            b.append('\n');
        }
        b.append("요청을 거절하지 않으면서 응답 값, 저장되는 값, 목록에 들어갈 항목을 정하는 조건이다. 거절 규칙 비율(`report.md`)과 따로 세고 `--min-ratio` 에 넣지 않는다.\n\n");
        b.append("| | |\n|---|---|\n| 찾은 방식 | ").append(engine).append(" |\n| 모드 | ").append(coverage ? "커버리지" : "정적").append(" |\n| 성공 규칙 | ").append(total)
                .append(" |\n| 충족 | ").append(satisfied).append(" (").append(percent(satisfied, total)).append(") |\n| 값이 있는지만 보는 분기 (비율에서 뺌) | ").append(count("presence", false)).append(" |\n\n");
        table(b, "규칙", "rule");
        table(b, "값이 있는지만 보는 분기", "presence");
        b.append("## 판정 읽는 법\n\n");
        b.append("- `satisfied`: 이 조건을 탄 테스트가, 조건이 없으면 달라질 값을 확인했다.\n");
        b.append("- `weak-assertion`: 같은 자리를 보지만 있는지, 개수, 일부만 확인했다.\n");
        b.append("- `fired-unasserted` / `unasserted`: 바뀌는 값을 확인하지 않았다. 앞은 조건을 탄 것까지 확인한 커버리지 모드, 뒤는 정적 모드다.\n");
        b.append("- `not-fired` / `no-test`: 조건을 탄 테스트가 없다(커버리지 모드) / 엔드포인트를 부르는 테스트가 없다(정적 모드).\n");
        if (!coverage) b.append("\n정적 모드는 엔드포인트를 부른 테스트를 모두 후보로 보므로 `satisfied` 가 실제보다 많을 수 있다.\n");
        return b.toString();
    }

    void table(StringBuilder b, String title, String group) {
        List<SuccessRule> of = rules.stream().filter(r -> r.group.equals(group)).toList();
        if (of.isEmpty()) return;
        b.append("## ").append(title).append("\n\n| 위치 | 조건 | 바뀌는 값 | 판정 | 근거 |\n|---|---|---|---|---|\n");
        for (SuccessRule r : of) {
            List<String> why = !r.satisfiedBy.isEmpty() ? r.satisfiedBy : !r.weakBy.isEmpty() ? r.weakBy : r.firedBy;
            b.append("| ").append(cell(r.file.substring(r.file.lastIndexOf('/') + 1) + ":" + r.line)).append(" | `").append(cell(shorten(r.condition))).append("` | ")
                    .append(cell(String.join(", ", r.effects))).append(" | ").append(r.verdict).append(" | ")
                    .append(why.isEmpty() ? "" : cell(shorten(why.get(0).substring(why.get(0).lastIndexOf('.', Math.max(0, why.get(0).indexOf('#'))) + 1))))
                    .append(why.size() > 1 ? " 외 " + (why.size() - 1) + "개" : "").append(" |\n");
        }
        b.append('\n');
    }

    static String shorten(String s) {
        return s.length() > 110 ? s.substring(0, 107) + "..." : s;
    }

    static String cell(String s) {
        return s.replace("|", "\\|").replaceAll("\\s+", " ");
    }
}
