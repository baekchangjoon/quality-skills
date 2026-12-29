package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.jacoco.core.analysis.*;
import org.jacoco.core.tools.ExecFileLoader;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;
import org.xml.sax.InputSource;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import java.io.File;
import java.io.IOException;
import java.io.StringReader;
import java.nio.file.*;
import java.util.*;
import java.util.stream.Stream;

/**
 * Per-test line coverage: testId -> ("pkg/path/File.java" -> covered lines).
 * Sources: pjacoco's per-test .exec files (+ class files), per-test JaCoCo XML reports, or a JSON map.
 */
public final class Coverage {

    public final Map<String, Map<String, Set<Integer>>> byTest = new TreeMap<>();
    /** lambda bodies (synthetic lambda$ methods): file key -> {first,last} lines, for every lambda seen */
    public final Map<String, Set<List<Integer>>> lambdas = new HashMap<>();
    /** test -> file key -> lambda line ranges that ran */
    public final Map<String, Map<String, Set<List<Integer>>>> lambdasRun = new HashMap<>();
    public final List<String> warnings = new ArrayList<>();
    public String source = "none";

    public boolean isEmpty() {
        return byTest.isEmpty();
    }

    public static Coverage fromExecDir(Path execDir, List<Path> classDirs) throws IOException {
        Coverage c = new Coverage();
        c.source = "exec";
        List<Path> execs;
        try (Stream<Path> w = Files.walk(execDir)) {
            execs = w.filter(p -> p.toString().endsWith(".exec") && !p.toString().contains("_diagnostics")).sorted().toList();
        }
        if (execs.isEmpty()) c.warnings.add("no .exec files under " + execDir);
        ObjectMapper om = new ObjectMapper();
        for (Path exec : execs) {
            String name = exec.getFileName().toString().replaceAll("\\.exec$", "");
            if (name.equals("aggregate") && execs.size() > 1) continue; // pjacoco's sum over all tests, not a test
            String testId = name;
            Path sidecar = exec.resolveSibling(name + ".json");
            if (Files.exists(sidecar)) {
                try {
                    JsonNode n = om.readTree(sidecar.toFile());
                    if (n.hasNonNull("testId")) testId = n.get("testId").asText();
                    if (n.path("incompleteAttribution").asBoolean(false)) c.warnings.add(testId + ": incompleteAttribution in sidecar");
                } catch (IOException e) {
                    c.warnings.add(sidecar + ": " + e.getMessage());
                }
            }
            ExecFileLoader loader = new ExecFileLoader();
            loader.load(exec.toFile());
            CoverageBuilder builder = new CoverageBuilder();
            Analyzer analyzer = new Analyzer(loader.getExecutionDataStore(), builder);
            for (Path d : classDirs) {
                try {
                    analyzer.analyzeAll(d.toFile());
                } catch (IOException e) {
                    c.warnings.add("analyze " + d + ": " + e.getMessage());
                }
            }
            Map<String, Set<Integer>> files = c.byTest.computeIfAbsent(testId, k -> new TreeMap<>());
            for (IClassCoverage cc : builder.getClasses()) {
                if (cc.getSourceFileName() == null) continue;
                String key = cc.getPackageName() + "/" + cc.getSourceFileName();
                for (IMethodCoverage mc : cc.getMethods()) {
                    if (!mc.getName().startsWith("lambda$") || mc.getFirstLine() <= 0) continue;
                    List<Integer> range = List.of(mc.getFirstLine(), mc.getLastLine());
                    c.lambdas.computeIfAbsent(key, k -> new HashSet<>()).add(range);
                    if (mc.getInstructionCounter().getCoveredCount() > 0) {
                        c.lambdasRun.computeIfAbsent(testId, k -> new HashMap<>()).computeIfAbsent(key, k -> new HashSet<>()).add(range);
                    }
                }
            }
            for (ISourceFileCoverage sf : builder.getSourceFiles()) {
                Set<Integer> lines = new TreeSet<>();
                for (int i = sf.getFirstLine(); i <= sf.getLastLine() && i > 0; i++) {
                    int st = sf.getLine(i).getStatus();
                    if (st == ICounter.FULLY_COVERED || st == ICounter.PARTLY_COVERED) lines.add(i);
                }
                if (!lines.isEmpty()) files.computeIfAbsent(sf.getPackageName() + "/" + sf.getName(), k -> new TreeSet<>()).addAll(lines);
            }
        }
        return c;
    }

    public static Coverage fromXmlDir(Path xmlDir) throws Exception {
        Coverage c = new Coverage();
        c.source = "xml";
        // JaCoCo reports declare a DOCTYPE, so it stays allowed. Nothing it names is fetched: a report
        // from an untrusted build must not make this tool read local files or call other hosts.
        DocumentBuilderFactory f = DocumentBuilderFactory.newInstance();
        f.setValidating(false);
        f.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", false);
        f.setFeature("http://apache.org/xml/features/nonvalidating/load-external-dtd", false);
        f.setFeature("http://xml.org/sax/features/external-general-entities", false);
        f.setFeature("http://xml.org/sax/features/external-parameter-entities", false);
        f.setXIncludeAware(false);
        f.setExpandEntityReferences(false);
        List<Path> xmls;
        try (Stream<Path> w = Files.walk(xmlDir)) {
            xmls = w.filter(p -> p.toString().endsWith(".xml")).sorted().toList();
        }
        for (Path x : xmls) {
            String testId = x.getFileName().toString().replaceAll("\\.xml$", "");
            DocumentBuilder builder = f.newDocumentBuilder();
            builder.setEntityResolver((publicId, systemId) -> new InputSource(new StringReader("")));
            Document doc = builder.parse(x.toFile());
            Map<String, Set<Integer>> files = c.byTest.computeIfAbsent(testId, k -> new TreeMap<>());
            NodeList pkgs = doc.getElementsByTagName("package");
            for (int i = 0; i < pkgs.getLength(); i++) {
                Element pkg = (Element) pkgs.item(i);
                NodeList classes = pkg.getElementsByTagName("class");
                for (int ci = 0; ci < classes.getLength(); ci++) {
                    Element cl = (Element) classes.item(ci);
                    String key = pkg.getAttribute("name") + "/" + cl.getAttribute("sourcefilename");
                    NodeList ms = cl.getElementsByTagName("method");
                    for (int mi = 0; mi < ms.getLength(); mi++) {
                        Element me = (Element) ms.item(mi);
                        if (!me.getAttribute("name").startsWith("lambda$") || me.getAttribute("line").isEmpty()) continue;
                        int first = Integer.parseInt(me.getAttribute("line"));
                        List<Integer> range = List.of(first, first);
                        c.lambdas.computeIfAbsent(key, k -> new HashSet<>()).add(range);
                        NodeList counters = me.getElementsByTagName("counter");
                        for (int k = 0; k < counters.getLength(); k++) {
                            Element ce = (Element) counters.item(k);
                            if (ce.getAttribute("type").equals("INSTRUCTION") && Integer.parseInt(ce.getAttribute("covered")) > 0) {
                                c.lambdasRun.computeIfAbsent(testId, z -> new HashMap<>()).computeIfAbsent(key, z -> new HashSet<>()).add(range);
                            }
                        }
                    }
                }
                NodeList sfs = pkg.getElementsByTagName("sourcefile");
                for (int j = 0; j < sfs.getLength(); j++) {
                    Element sf = (Element) sfs.item(j);
                    Set<Integer> lines = new TreeSet<>();
                    NodeList ls = sf.getElementsByTagName("line");
                    for (int k = 0; k < ls.getLength(); k++) {
                        Element l = (Element) ls.item(k);
                        if (Integer.parseInt(l.getAttribute("ci")) > 0) lines.add(Integer.parseInt(l.getAttribute("nr")));
                    }
                    if (!lines.isEmpty()) files.computeIfAbsent(pkg.getAttribute("name") + "/" + sf.getAttribute("name"), k -> new TreeSet<>()).addAll(lines);
                }
            }
        }
        return c;
    }

    public static Coverage fromJson(Path json) throws IOException {
        Coverage c = new Coverage();
        c.source = "json";
        JsonNode root = new ObjectMapper().readTree(json.toFile());
        root.fields().forEachRemaining(t -> {
            Map<String, Set<Integer>> files = c.byTest.computeIfAbsent(t.getKey(), k -> new TreeMap<>());
            t.getValue().fields().forEachRemaining(fe -> {
                Set<Integer> lines = new TreeSet<>();
                fe.getValue().forEach(n -> lines.add(n.asInt()));
                files.put(fe.getKey(), lines);
            });
        });
        return c;
    }

    /** "com/x/Foo.java" for a source path like module/src/main/java/com/x/Foo.java */
    public static String key(String rel) {
        int i = rel.indexOf("/java/");
        String k = i >= 0 ? rel.substring(i + 6) : rel;
        int j = rel.indexOf("src/main/kotlin/");
        if (j >= 0) k = rel.substring(j + 16);
        return k;
    }

    /** Normalized test id: Class#method without parameters, '$' as '.'. */
    public static String normTestId(String id) {
        String x = id.replaceAll("\\[.*$", "").replaceAll("\\(.*$", "").replace('$', '.');
        return x;
    }

    /** Tests whose coverage includes any of the given lines of a source file. */
    public List<String> testsCovering(String rel, int from, int to) {
        String k = key(rel);
        List<String> out = new ArrayList<>();
        for (Map.Entry<String, Map<String, Set<Integer>>> t : byTest.entrySet()) {
            Set<Integer> lines = t.getValue().get(k);
            if (lines == null) continue;
            for (int l = from; l <= to; l++) {
                if (lines.contains(l)) {
                    out.add(t.getKey());
                    break;
                }
            }
        }
        return out;
    }

    /** True when some lambda body spans the line (so its own coverage can tell whether it ran). */
    public boolean hasLambdaAt(String rel, int line) {
        for (List<Integer> r : lambdas.getOrDefault(key(rel), Set.of())) if (r.get(0) <= line && line <= r.get(1)) return true;
        return false;
    }

    /** Tests in which a lambda body spanning the line ran. */
    public List<String> testsRunningLambdaAt(String rel, int line) {
        String k = key(rel);
        List<String> out = new ArrayList<>();
        for (Map.Entry<String, Map<String, Set<List<Integer>>>> t : lambdasRun.entrySet()) {
            for (List<Integer> r : t.getValue().getOrDefault(k, Set.of())) {
                if (r.get(0) <= line && line <= r.get(1)) {
                    out.add(t.getKey());
                    break;
                }
            }
        }
        Collections.sort(out);
        return out;
    }

    public static List<Path> defaultClassDirs(Path root) throws IOException {
        List<Path> out = new ArrayList<>();
        try (Stream<Path> w = Files.walk(root, 8)) {
            w.filter(Files::isDirectory).forEach(p -> {
                String s = p.toString().replace(File.separatorChar, '/');
                if (("/" + root.relativize(p).toString().replace(File.separatorChar, '/')).contains("/.")) return; // .claude/skills/...
                if (s.endsWith("/build/classes/java/main") || s.endsWith("/target/classes") || s.endsWith("/build/classes/kotlin/main")) out.add(p);
            });
        }
        Collections.sort(out);
        return out;
    }
}
