package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/**
 * Reads the rule and area rows jQAssistant computed and writes domain-report.md and rule-graph.json. Before that it
 * checks the graph against facts.json: every rule once, same verdict, same number of firing tests and assertions.
 */
final class GraphReport {

    /** area.why in business-rule.xml -> what the report says. */
    private static final Map<String, String> WHY = Map.of(
            "constrains its field", "엔티티 필드의 제약",
            "class is named after it", "클래스 이름",
            "condition reads it", "조건이 엔티티 값을 읽음",
            "condition calls it", "조건이 엔티티 저장소나 메서드를 부름",
            "same method uses it", "같은 메서드가 엔티티를 씀",
            "its method leads to it", "메서드가 부르는 곳에서 씀",
            "its endpoint leads to it", "엔드포인트 처리 중에 씀",
            "no entity found", "이어지는 엔티티 없음");

    private final JsonNode facts;
    private final Map<String, JsonNode> rules = new LinkedHashMap<>();
    private final Map<String, JsonNode> tests = new HashMap<>(), assertions = new HashMap<>();
    /** rule key -> relation -> keys on the other end */
    private final Map<String, Map<String, List<String>>> into = new HashMap<>();
    private final List<Map<String, String>> rows, areaRows;

    private GraphReport(Path factsFile, Path jqaReport) throws Exception {
        facts = new ObjectMapper().readTree(factsFile.toFile());
        facts.get("rules").forEach(n -> rules.put(n.get("key").asText(), n));
        facts.get("tests").forEach(n -> tests.put(n.get("key").asText(), n));
        facts.get("assertions").forEach(n -> assertions.put(n.get("key").asText(), n));
        for (JsonNode l : facts.get("links")) {
            into.computeIfAbsent(l.get("to").asText(), k -> new HashMap<>()).computeIfAbsent(l.get("rel").asText(), k -> new ArrayList<>())
                    .add(l.get("from").asText());
        }
        Element report = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(jqaReport.toFile()).getDocumentElement();
        rows = rows(report, "business-rule:RuleView");
        areaRows = rows(report, "business-rule:AreaView");
    }

    static int run(String[] a) throws Exception {
        Path facts = null, jqa = null, out = null;
        boolean quiet = false;
        for (int i = 1; i < a.length; i++) {
            switch (a[i]) {
                case "--facts" -> facts = Paths.get(RuleCoverage.val(a, ++i, "--facts"));
                case "--jqa-report" -> jqa = Paths.get(RuleCoverage.val(a, ++i, "--jqa-report"));
                case "--out" -> out = Paths.get(RuleCoverage.val(a, ++i, "--out"));
                case "--quiet" -> quiet = true;
                default -> throw new IllegalArgumentException("unknown option " + a[i]);
            }
        }
        if (facts == null || jqa == null || out == null) throw new IllegalArgumentException("graph-report needs --facts, --jqa-report and --out");
        GraphReport r = new GraphReport(facts, jqa);
        List<String> problems = r.differences();
        if (!problems.isEmpty()) {
            System.err.println("rule-graph: the graph does not match the extracted rules, no report written:");
            problems.stream().limit(20).forEach(p -> System.err.println("  " + p));
            return 3;
        }
        Files.createDirectories(out);
        r.writeJson(out.resolve("rule-graph.json"));
        Files.writeString(out.resolve("domain-report.md"), r.markdown(), StandardCharsets.UTF_8);
        if (!quiet) {
            System.out.printf(Locale.ROOT, "rule-graph: %d rules in %d areas, all matched to the graph, report %s%n", r.rows.size(),
                    r.areaRows.stream().filter(x -> !x.get("Rules").equals("0")).count(), out.resolve("domain-report.md"));
        }
        return 0;
    }

    static List<Map<String, String>> rows(Element report, String concept) {
        List<Map<String, String>> out = new ArrayList<>();
        NodeList concepts = report.getElementsByTagName("concept");
        for (int i = 0; i < concepts.getLength(); i++) {
            Element c = (Element) concepts.item(i);
            if (!c.getAttribute("id").equals(concept)) continue;
            NodeList rs = c.getElementsByTagName("row");
            for (int j = 0; j < rs.getLength(); j++) {
                Map<String, String> row = new LinkedHashMap<>();
                NodeList cs = ((Element) rs.item(j)).getElementsByTagName("column");
                for (int k = 0; k < cs.getLength(); k++) {
                    row.put(((Element) cs.item(k)).getAttribute("name"), cs.item(k).getTextContent().strip());
                }
                out.add(row);
            }
        }
        return out;
    }

    private List<String> in(String key, String rel) {
        return into.getOrDefault(key, Map.of()).getOrDefault(rel, List.of());
    }

    List<String> differences() {
        List<String> out = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (Map<String, String> row : rows) {
            String key = row.get("Key");
            JsonNode rule = rules.get(key);
            if (rule == null) {
                out.add("rule only in the graph: " + row.get("Rule"));
                continue;
            }
            if (!seen.add(key)) out.add("rule in two areas: " + row.get("Rule"));
            if (!rule.get("verdict").asText().equals(row.get("Verdict"))) out.add("verdict changed: " + row.get("Rule"));
            if (in(key, "FIRED").size() != Integer.parseInt(row.get("Fired"))) out.add("firing tests differ: " + row.get("Rule"));
            if (evidence(key).size() != Integer.parseInt(row.get("Assertions"))) out.add("assertions differ: " + row.get("Rule"));
        }
        for (JsonNode n : rules.values()) if (!seen.contains(n.get("key").asText())) out.add("rule missing from the graph: " + n.get("id").asText());
        int sum = areaRows.stream().mapToInt(x -> Integer.parseInt(x.get("Rules"))).sum();
        if (sum != rules.size()) out.add("area counts add up to " + sum + ", extracted rules: " + rules.size());
        return out;
    }

    private List<String> evidence(String key) {
        List<String> l = new ArrayList<>(in(key, "TELLS_APART"));
        l.addAll(in(key, "CHECKS_STATUS_OF"));
        return l;
    }

    // ------------------------------------------------------------------ output

    /** Area rows with the rules in them, the area with the most unsatisfied rules first. */
    private List<Map.Entry<Map<String, String>, List<Map<String, String>>>> byArea() {
        List<Map.Entry<Map<String, String>, List<Map<String, String>>>> out = new ArrayList<>();
        for (Map<String, String> a : areaRows) {
            List<Map<String, String>> in = rows.stream()
                    .filter(r -> r.get("AreaType").equals(a.get("AreaType")) && r.get("AreaArtifact").equals(a.get("AreaArtifact"))).toList();
            if (!in.isEmpty()) out.add(Map.entry(a, in));
        }
        out.sort(Comparator.comparingLong(e -> -e.getValue().stream().filter(r -> !satisfied(r)).count()));
        return out;
    }

    static boolean satisfied(Map<String, String> row) {
        return row.get("Verdict").startsWith("satisfied");
    }

    static List<String> list(String joined) {
        return joined.isEmpty() ? List.of() : List.of(joined.split(";"));
    }

    void writeJson(Path file) throws IOException {
        Map<String, Object> j = new LinkedHashMap<>();
        j.put("tool", "business-rule-coverage " + RuleCoverage.VERSION);
        j.put("mode", facts.get("mode").asText());
        List<Map<String, Object>> al = new ArrayList<>();
        for (Map<String, String> a : areaRows) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("area", a.get("Area"));
            m.put("type", a.get("AreaType"));
            m.put("rules", Integer.parseInt(a.get("Rules")));
            m.put("satisfied", Integer.parseInt(a.get("Satisfied")));
            m.put("empty", Integer.parseInt(a.get("Empty")));
            al.add(m);
        }
        j.put("areas", al);
        List<Map<String, Object>> rl = new ArrayList<>();
        for (Map<String, String> r : rows) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", r.get("Rule"));
            m.put("verdict", r.get("Verdict"));
            m.put("area", r.get("Area"));
            m.put("area_kind", r.get("AreaKind"));
            m.put("area_type", r.get("AreaType"));
            m.put("area_reason", r.get("Why"));
            m.put("also_uses", list(r.get("AlsoUses")));
            m.put("checks", list(r.get("Checks")));
            m.put("joined_by", r.get("Join"));
            rl.add(m);
        }
        j.put("rules", rl);
        new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT).writeValue(file.toFile(), j);
    }

    String markdown() {
        StringBuilder b = new StringBuilder("# 도메인별 업무 규칙 커버리지\n\n");
        long sat = rows.stream().filter(GraphReport::satisfied).count();
        b.append(String.format(Locale.ROOT, "범위 안 규칙 %d개 가운데 %d개(%.1f%%)를 테스트가 구분해서 확인한다. ", rows.size(), sat,
                rows.isEmpty() ? 100.0 : 100.0 * sat / rows.size()));
        b.append(facts.get("mode").asText().equals("coverage") ? "발동 여부는 테스트별 커버리지로 봤다.\n\n"
                : "정적 모드라 발동 여부는 확인하지 않았다.\n\n");
        b.append("| 도메인 | 규칙 | 충족 | 상태 코드만 확인 | 발동했지만 단언 없음 | 테스트 없음 | 응답으로 구분 불가 |\n|---|---|---|---|---|---|---|\n");
        for (var e : byArea()) {
            int[] n = new int[5];
            for (Map<String, String> r : e.getValue()) n[column(r.get("Verdict"))]++;
            b.append("| ").append(areaName(e.getKey(), e.getValue())).append(" | ").append(e.getValue().size());
            for (int x : n) b.append(" | ").append(x);
            b.append(" |\n");
        }
        List<String> none = areaRows.stream().filter(a -> a.get("Rules").equals("0")).map(a -> {
            long also = rows.stream().filter(r -> list(r.get("AlsoUses")).contains(a.get("Area"))).count();
            return "`" + a.get("Area") + "`" + (also == 0 ? "" : " (다른 도메인의 규칙 " + also + "개가 함께 씀)");
        }).toList();
        if (!none.isEmpty()) b.append("\n묶인 규칙이 없는 엔티티: ").append(String.join(", ", none)).append("\n");
        for (var e : byArea()) area(b, e.getKey(), e.getValue());
        joins(b);
        return b.toString();
    }

    private static int column(String verdict) {
        String v = verdict.replace(" (static)", "");
        return switch (v) {
            case "satisfied" -> 0;
            case "status-only" -> 1;
            case "fired-unasserted", "unasserted" -> 2;
            case "indistinguishable" -> 4;
            default -> 3;
        };
    }

    private String areaName(Map<String, String> area, List<Map<String, String>> in) {
        boolean twice = areaRows.stream().filter(a -> a.get("Area").equals(area.get("Area"))).count() > 1;
        String name = twice ? area.get("AreaType") : area.get("Area");
        return in.get(0).get("AreaKind").equals("package") ? "(엔티티 없음) 패키지 " + name : name;
    }

    private void area(StringBuilder b, Map<String, String> area, List<Map<String, String>> in) {
        b.append("\n## ").append(areaName(area, in)).append(": ").append(in.stream().filter(GraphReport::satisfied).count())
                .append(" / ").append(in.size()).append("\n\n`").append(area.get("AreaType")).append("`\n\n");
        b.append("| 위치 | 규칙 | 보는 값 | 상태 | 판정 | 테스트와 단언 | 묶은 이유 |\n|---|---|---|---|---|---|---|\n");
        List<Map<String, String>> sorted = new ArrayList<>(in);
        sorted.sort(Comparator.comparing(GraphReport::satisfied).thenComparing(r -> file(r.get("Rule")))
                .thenComparingInt(r -> rules.get(r.get("Key")).get("line").asInt()));
        for (Map<String, String> r : sorted) {
            JsonNode n = rules.get(r.get("Key"));
            String also = list(r.get("AlsoUses")).isEmpty() ? "" : " (" + String.join(", ", list(r.get("AlsoUses"))) + "도 씀)";
            b.append("| `").append(file(r.get("Rule"))).append(":").append(n.get("line").asText()).append("` | ")
                    .append(cell(describe(n))).append(" | ")
                    .append(cell(String.join(", ", list(r.get("Checks"))))).append(" | ")
                    .append(n.path("status").asText("?")).append(" | ").append(r.get("Verdict")).append(" | ")
                    .append(cell(tested(r.get("Key")))).append(" | ")
                    .append(WHY.getOrDefault(r.get("Why"), r.get("Why"))).append(also).append(" |\n");
        }
    }

    private static String file(String ruleId) {
        String path = ruleId.substring(0, ruleId.indexOf(":"));
        return path.substring(path.lastIndexOf('/') + 1);
    }

    /** The message says best what a rule is about; the condition stands in when the response shows none. */
    private static String describe(JsonNode n) {
        String visible = n.path("visible").asText("");
        if (!visible.isEmpty()) return visible;
        String condition = switch (n.path("condition").asText("")) {
            case "(reached when the earlier ifs did not return)" -> "앞의 조건에 모두 걸리지 않은 경우";
            case "empty / false branch of the same expression", "orElseThrow(...)" -> "값이 없는 경우";
            case "" -> "조건 없음";
            default -> n.get("condition").asText();
        };
        String exception = n.path("exception").asText("");
        return exception.isEmpty() ? condition : exception + ": " + condition;
    }

    private static String cell(String s) {
        String x = s.replace("|", "\\|").replace("\n", " ");
        return x.length() > 200 ? x.substring(0, 197) + "..." : x;
    }

    private String tested(String key) {
        List<String> who = in(key, "FIRED").stream().map(t -> tests.get(t).get("id").asText()).toList();
        List<String> evidence = in(key, "TELLS_APART").isEmpty() ? in(key, "CHECKS_STATUS_OF") : in(key, "TELLS_APART");
        if (who.isEmpty()) {
            who = evidence.stream().flatMap(a -> in(a, "MAKES").stream()).distinct().map(t -> tests.get(t).get("id").asText()).toList();
        }
        if (who.isEmpty()) return "";
        List<String> what = evidence.stream().map(a -> assertions.get(a).get("asserts").asText()).distinct().toList();
        return RuleCoverage.shortIds(who) + (what.isEmpty() ? "" : ": " + String.join("; ", what));
    }

    private void joins(StringBuilder b) {
        List<Map<String, String>> loose = rows.stream().filter(r -> {
            String kind = rules.get(r.get("Key")).get("kind").asText();
            return r.get("Join").equals("none") || r.get("Join").equals("method") || kind.equals("throw") && !r.get("Join").equals("throw-line");
        }).toList();
        b.append("\n## 바이트코드와 맞춘 결과\n\n");
        b.append("규칙 ").append(rows.size() - loose.size()).append(" / ").append(rows.size())
                .append("개를 던지는 줄, 호출 줄, 제약이 붙은 필드로 정확히 찾았다.\n");
        if (loose.isEmpty()) return;
        b.append("\n아래 규칙은 줄이 맞지 않는다. 클래스가 소스보다 오래됐으면 다시 빌드한다.\n\n");
        for (Map<String, String> r : loose) b.append("- `").append(r.get("Rule")).append("` (").append(r.get("Join")).append(")\n");
    }
}
