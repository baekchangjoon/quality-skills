package qualityskills.raindex;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParseResult;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.ImportDeclaration;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.CallableDeclaration;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.FieldDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.CastExpr;
import com.github.javaparser.ast.expr.EnclosedExpr;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedValueDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JarTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;

import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * Source-only REST Assured index (no build needed).
 *
 * <p>Finds the Java test files that use REST Assured, also when they reach it only through
 * helper methods or a base class (no io.restassured import), and lists the helper methods
 * that assert on a response passed to them. The first list is the file list for
 * restassured-semgrep; the second becomes extra exclusions for its ra-status-only rule.
 *
 * <p>How a file becomes a target (reason):
 * <ul>
 *   <li>import   - the file names io.restassured (what restassured-semgrep already does)</li>
 *   <li>resolved - an expression in the file has a REST Assured type, found by following
 *       method calls, fields and variables to their declarations in this repository</li>
 *   <li>name     - same, but the call could not be resolved exactly; every method in the
 *       repository with that name and argument count returns a REST Assured type</li>
 *   <li>shape    - the receiver type is unknown (for example a helper from an external jar)
 *       but the chain has REST Assured's shape: given() then when()/body()/..., or
 *       then() then statusCode()/body()/...</li>
 *   <li>indirect - (only with --include-indirect) the file calls or extends code that uses
 *       REST Assured, but nothing in the file itself has a REST Assured type</li>
 * </ul>
 */
public final class SourceIndex {

    static final String VERSION = "1.0.0";
    static final String RA = "io.restassured.";

    /** REST Assured type simple names, used when a type comes in through a wildcard import. */
    static final Set<String> RA_TYPES = Set.of(
            "RestAssured", "RequestSpecification", "ResponseSpecification", "RequestSender",
            "Response", "ValidatableResponse", "ValidatableResponseOptions", "ExtractableResponse",
            "ResponseBody", "ResponseBodyExtractionOptions", "ResponseOptions", "JsonPath", "XmlPath",
            "RequestSpecBuilder", "ResponseSpecBuilder", "FilterableRequestSpecification",
            "RequestSenderOptions", "ResponseBodyData");
    /** Static methods of io.restassured.RestAssured that start a request. */
    static final Set<String> RA_STATIC_ENTRY = Set.of(
            "given", "when", "with", "get", "post", "put", "delete", "patch", "head", "options",
            "expect", "request");
    /** Response-side types a helper parameter can have. */
    static final Set<String> RESPONSE_TYPES = Set.of(
            "Response", "ValidatableResponse", "ValidatableResponseOptions", "ExtractableResponse",
            "ResponseBody", "ResponseBodyExtractionOptions", "ResponseOptions", "JsonPath");
    /** Calls on a response that check or read its content (statusCode alone does not count). */
    static final Set<String> RESPONSE_CHECKS = Set.of(
            "body", "spec", "jsonPath", "extract", "path", "as", "getBody", "asString",
            "xmlPath", "getHeader", "header", "contentType", "rootPath");
    /** Assertion entry points whose argument names the thing they check. */
    static final Set<String> ASSERT_CALLS = Set.of(
            "assertThat", "assertEquals", "assertNotEquals", "assertTrue", "assertFalse",
            "assertNull", "assertNotNull", "assertSame", "assertNotSame", "assertIterableEquals",
            "assertArrayEquals", "assertLinesMatch", "assertInstanceOf", "assertThatJson",
            "verifyThat", "then");
    static final Set<String> TEST_ANNOTATIONS = Set.of(
            "Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate",
            "BeforeEach", "AfterEach", "BeforeAll", "AfterAll", "Before", "After",
            "BeforeClass", "AfterClass");
    static final Set<String> SHAPE_AFTER_GIVEN = Set.of(
            "when", "then", "contentType", "body", "header", "headers", "queryParam", "queryParams",
            "pathParam", "pathParams", "baseUri", "basePath", "auth", "spec", "accept", "cookie",
            "cookies", "formParam", "formParams", "multiPart", "log", "relaxedHTTPSValidation",
            "config", "filter", "filters", "port", "urlEncodingEnabled", "param", "params");
    static final Set<String> SHAPE_AFTER_THEN = Set.of(
            "statusCode", "statusLine", "body", "assertThat", "spec", "extract", "contentType",
            "header", "headers", "cookie", "time", "rootPath", "log");

    // ---------------------------------------------------------------- options
    Path root = Paths.get(".");
    final List<Path> scanDirs = new ArrayList<>();
    final List<Path> jars = new ArrayList<>();
    final Set<String> raMethods = new TreeSet<>();
    boolean includeMain;
    boolean includeIndirect;
    boolean shape = true;
    Path outDir;
    boolean quiet;

    // ---------------------------------------------------------------- state
    final Map<Path, CompilationUnit> units = new LinkedHashMap<>();
    final List<String> parseErrors = new ArrayList<>();
    final Map<String, List<MethodDeclaration>> methodsByName = new HashMap<>();
    final IdentityHashMap<Expression, String> callMemo = new IdentityHashMap<>();
    final IdentityHashMap<Expression, Boolean> valueMemo = new IdentityHashMap<>();
    final IdentityHashMap<Expression, Boolean> raBusy = new IdentityHashMap<>();
    /** caller method (or file when outside a method) -> callee declarations in this repo */
    final Map<Object, Set<MethodDeclaration>> callEdges = new HashMap<>();
    final Map<String, String> fileReason = new TreeMap<>();
    int resolvedCalls;
    int unresolvedCalls;

    public static void main(String[] args) throws IOException {
        SourceIndex index = new SourceIndex();
        int code;
        try {
            index.parseArgs(args);
            code = index.run();
        } catch (UsageException e) {
            System.err.println("ra-source-index: " + e.getMessage());
            System.err.println(USAGE);
            code = 2;
        }
        System.exit(code);
    }

    static final String USAGE = String.join("\n",
            "usage: ra-source-index [--root DIR] [--src DIR]... [--jar JAR]... [--ra-method NAME]...",
            "                       [--include-main] [--include-indirect] [--no-shape] --out DIR",
            "  --root DIR          repository root; output paths are relative to it (default .)",
            "  --src DIR           folder to scan (repeatable). Default: every .java file under the",
            "                      root except build/, target/, .git/ and (unless --include-main) src/main/",
            "  --jar JAR           jar for type resolution, e.g. an external test helper library",
            "  --ra-method NAME    treat calls named NAME as returning a REST Assured type when they",
            "                      cannot be resolved (external helpers, e.g. --ra-method rest)",
            "  --include-indirect  also list files that only reach REST Assured through other code",
            "  --no-shape          do not use the given()/then() chain shape as a fallback",
            "  --out DIR           writes targets.txt, helpers.txt and index.json");

    static final class UsageException extends Exception {
        UsageException(String message) { super(message); }
    }

    void parseArgs(String[] args) throws UsageException {
        for (int i = 0; i < args.length; i++) {
            String a = args[i];
            switch (a) {
                case "--root" -> root = Paths.get(need(args, ++i, a));
                case "--src" -> scanDirs.add(Paths.get(need(args, ++i, a)));
                case "--jar" -> jars.add(Paths.get(need(args, ++i, a)));
                case "--ra-method" -> raMethods.add(need(args, ++i, a));
                case "--include-main" -> includeMain = true;
                case "--include-indirect" -> includeIndirect = true;
                case "--no-shape" -> shape = false;
                case "--out" -> outDir = Paths.get(need(args, ++i, a));
                case "--quiet" -> quiet = true;
                case "-h", "--help" -> { System.out.println(USAGE); System.exit(0); }
                default -> throw new UsageException("unknown argument " + a);
            }
        }
        if (outDir == null) throw new UsageException("--out is required");
        root = root.toAbsolutePath().normalize();
        if (!Files.isDirectory(root)) throw new UsageException("not a folder: " + root);
        for (Path jar : jars) if (!Files.isRegularFile(jar)) throw new UsageException("no such jar: " + jar);
    }

    static String need(String[] args, int i, String flag) throws UsageException {
        if (i >= args.length) throw new UsageException(flag + " needs a value");
        return args[i];
    }

    // ---------------------------------------------------------------- run
    int run() throws IOException {
        List<Path> files = javaFiles();
        if (files.isEmpty()) {
            System.err.println("ra-source-index: no .java files found under " + root);
            return 2;
        }
        // Type solver: JDK + every source root found (main too, for types) + given jars.
        Set<Path> sourceRoots = new TreeSet<>();
        List<Path> allForRoots = new ArrayList<>(files);
        if (!includeMain) allForRoots.addAll(mainFiles());
        for (Path f : allForRoots) {
            Path r = packageRoot(f);
            if (r != null) sourceRoots.add(r);
        }
        CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver(true));
        for (Path r : sourceRoots) solver.add(new JavaParserTypeSolver(r));
        for (Path jar : jars) solver.add(new JarTypeSolver(jar));
        ParserConfiguration config = new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setCharacterEncoding(StandardCharsets.UTF_8)
                .setSymbolResolver(new JavaSymbolSolver(solver));
        JavaParser parser = new JavaParser(config);
        for (Path f : files) {
            ParseResult<CompilationUnit> result = parser.parse(f);
            if (result.getResult().isPresent()) {
                CompilationUnit cu = result.getResult().get();
                units.put(f, cu);
                if (!result.isSuccessful()) {
                    parseErrors.add(rel(f) + ": " + result.getProblems().get(0).getVerboseMessage().split("\n")[0]);
                }
            } else {
                parseErrors.add(rel(f) + ": " + result.getProblems().get(0).getVerboseMessage().split("\n")[0]);
            }
        }
        for (CompilationUnit cu : units.values()) {
            for (MethodDeclaration md : cu.findAll(MethodDeclaration.class)) {
                methodsByName.computeIfAbsent(md.getNameAsString(), k -> new ArrayList<>()).add(md);
            }
        }

        // 1. direct targets
        Map<Path, String> reasons = new LinkedHashMap<>();
        Set<MethodDeclaration> reaching = Collections.newSetFromMap(new IdentityHashMap<>());
        for (Map.Entry<Path, CompilationUnit> e : units.entrySet()) {
            CompilationUnit cu = e.getValue();
            String reason = hasRaImport(cu) ? "import" : null;
            boolean shapeOnly = false;
            for (MethodCallExpr call : cu.findAll(MethodCallExpr.class)) {
                String why = raWhy(call);
                if (why != null) {
                    if (reason == null || rank(why) < rank(reason)) reason = why;
                    enclosingMethod(call).ifPresent(reaching::add);
                } else if (shape && looksLikeRa(call)) {
                    shapeOnly = true;
                    enclosingMethod(call).ifPresent(reaching::add);
                }
            }
            for (NameExpr name : cu.findAll(NameExpr.class)) {
                if (reason == null && isRaValue(name)) reason = "resolved";
            }
            if (reason == null && shapeOnly) reason = "shape";
            if (reason != null) reasons.put(e.getKey(), reason);
        }
        // methods whose body uses REST Assured directly (also via import-only static calls)
        for (CompilationUnit cu : units.values()) {
            if (!hasRaImport(cu)) continue;
            for (MethodDeclaration md : cu.findAll(MethodDeclaration.class)) {
                if (md.getBody().isPresent() && mentionsRa(md, cu)) reaching.add(md);
            }
        }

        // 2. methods that reach REST Assured through calls (fixed point)
        boolean changed = true;
        while (changed) {
            changed = false;
            for (Map.Entry<Object, Set<MethodDeclaration>> e : callEdges.entrySet()) {
                if (!(e.getKey() instanceof MethodDeclaration caller) || reaching.contains(caller)) continue;
                for (MethodDeclaration callee : e.getValue()) {
                    if (reaching.contains(callee)) { reaching.add(caller); changed = true; break; }
                }
            }
        }

        // 3. indirect files: call a reaching method, or extend a class from a target file
        Map<Path, String> indirect = new LinkedHashMap<>();
        Set<String> targetTypes = new HashSet<>();
        boolean grew = true;
        while (grew) {
            grew = false;
            targetTypes.clear();
            for (Path p : union(reasons.keySet(), indirect.keySet())) {
                for (ClassOrInterfaceDeclaration c : units.get(p).findAll(ClassOrInterfaceDeclaration.class)) {
                    targetTypes.add(c.getFullyQualifiedName().orElse(c.getNameAsString()));
                    targetTypes.add(c.getNameAsString());
                }
            }
            for (Map.Entry<Path, CompilationUnit> e : units.entrySet()) {
                Path p = e.getKey();
                if (reasons.containsKey(p) || indirect.containsKey(p)) continue;
                String why = null;
                for (MethodCallExpr call : e.getValue().findAll(MethodCallExpr.class)) {
                    Set<MethodDeclaration> callees = calleesOf(call);
                    if (callees.stream().anyMatch(reaching::contains)) { why = "calls"; break; }
                }
                if (why == null) {
                    for (ClassOrInterfaceDeclaration c : e.getValue().findAll(ClassOrInterfaceDeclaration.class)) {
                        for (ClassOrInterfaceType sup : concat(c.getExtendedTypes(), c.getImplementedTypes())) {
                            if (targetTypes.contains(superName(sup))) { why = "extends"; break; }
                        }
                        if (why != null) break;
                    }
                }
                if (why != null) { indirect.put(p, why); grew = true; }
            }
        }

        // 4. assertion helpers
        // Only helpers declared in a file that touches REST Assured (directly or indirectly) are
        // reported, so that an unrelated unit-test helper with the same name does not silence the rule.
        Set<String> raFiles = new HashSet<>();
        for (Path p : union(reasons.keySet(), indirect.keySet())) raFiles.add(rel(p));
        List<Helper> helpers = new ArrayList<>();
        for (Helper h : findHelpers()) if (raFiles.contains(h.file())) helpers.add(h);

        write(reasons, indirect, helpers);
        return 0;
    }

    static int rank(String reason) {
        return switch (reason) { case "import" -> 0; case "resolved" -> 1; case "name" -> 2; default -> 3; };
    }

    // ---------------------------------------------------------------- files
    List<Path> javaFiles() throws IOException {
        List<Path> dirs = scanDirs.isEmpty() ? List.of(root) : scanDirs;
        List<Path> out = new ArrayList<>();
        for (Path d : dirs) {
            Path dir = d.isAbsolute() ? d : root.resolve(d);
            if (!Files.isDirectory(dir)) continue;
            try (Stream<Path> s = Files.walk(dir)) {
                s.filter(p -> p.toString().endsWith(".java") && Files.isRegularFile(p))
                 .filter(p -> !skipped(p, !includeMain))
                 .sorted().forEach(p -> out.add(p.toAbsolutePath().normalize()));
            }
        }
        return out;
    }

    List<Path> mainFiles() throws IOException {
        try (Stream<Path> s = Files.walk(root)) {
            return s.filter(p -> p.toString().endsWith(".java") && !skipped(p, false))
                    .filter(p -> rel(p).contains("src/main/")).collect(Collectors.toList());
        }
    }

    boolean skipped(Path p, boolean skipMain) {
        String r = "/" + rel(p);
        // hidden folders (.git, .gradle, .claude/skills ...), build output, node_modules
        if (r.matches(".*/\\.[^/]+/.*") || r.contains("/target/") || r.contains("/build/")
                || r.contains("/node_modules/")) return true;
        return skipMain && r.contains("/src/main/");
    }

    String rel(Path p) {
        Path a = p.toAbsolutePath().normalize();
        return (a.startsWith(root) ? root.relativize(a) : a).toString().replace('\\', '/');
    }

    static Path packageRoot(Path file) {
        try {
            for (String line : Files.readAllLines(file, StandardCharsets.UTF_8)) {
                String t = line.trim();
                if (t.startsWith("package ")) {
                    String pkg = t.substring(8).replace(";", "").trim();
                    Path dir = file.getParent();
                    for (int i = 0; i < pkg.split("\\.").length; i++) {
                        if (dir == null) return null;
                        dir = dir.getParent();
                    }
                    return dir;
                }
                if (t.startsWith("import ") || t.startsWith("public ") || t.startsWith("class ")) break;
            }
            return file.getParent();
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    // ---------------------------------------------------------------- REST Assured detection
    static boolean hasRaImport(CompilationUnit cu) {
        for (ImportDeclaration imp : cu.getImports()) {
            if (imp.getNameAsString().startsWith("io.restassured")) return true;
        }
        return false;
    }

    /** Body mentions REST Assured: static entry call, RestAssured.x, or a qualified name. */
    boolean mentionsRa(MethodDeclaration md, CompilationUnit cu) {
        for (MethodCallExpr call : md.findAll(MethodCallExpr.class)) {
            if (raWhy(call) != null) return true;
        }
        return md.toString().contains(RA);
    }

    /** Why this call has a REST Assured type, or null. */
    String raWhy(MethodCallExpr call) {
        if (callMemo.containsKey(call)) return callMemo.get(call);
        if (raBusy.containsKey(call)) return null;
        raBusy.put(call, true);
        String why = computeRaWhy(call);
        raBusy.remove(call);
        callMemo.put(call, why);
        return why;
    }

    String computeRaWhy(MethodCallExpr call) {
        CompilationUnit cu = call.findCompilationUnit().orElse(null);
        String name = call.getNameAsString();
        Optional<Expression> scope = call.getScope();
        // 1. static entry point or RestAssured.x() / io.restassured...x()
        if (scope.isEmpty() && cu != null && staticImportFromRa(cu, name)) return "import";
        if (scope.isPresent()) {
            Expression s = scope.get();
            String text = s.toString();
            if (text.startsWith(RA) || (cu != null && (s.isNameExpr() || s.isFieldAccessExpr())
                    && importedRaType(cu, text) != null && Character.isUpperCase(text.charAt(0)))) {
                return "import";
            }
            // 2. chained on something that is already REST Assured
            if (isRaExpr(s)) return "resolved";
        }
        // 3. resolve to a declaration in this repository
        try {
            ResolvedMethodDeclaration decl = call.resolve();
            resolvedCalls++;
            String q = decl.declaringType().getQualifiedName();
            if (q.startsWith(RA)) return "resolved";
            Optional<Node> ast = decl.toAst();
            if (ast.isPresent() && ast.get() instanceof MethodDeclaration md) {
                addEdge(call, md);
                if (raType(md.getType(), md.findCompilationUnit().orElse(null)) != null) return "resolved";
            } else {
                try {
                    if (decl.getReturnType().describe().startsWith(RA)) return "resolved";
                } catch (RuntimeException ignored) { /* return type not resolvable */ }
            }
            return null;
        } catch (RuntimeException | StackOverflowError e) {
            unresolvedCalls++;
        }
        // 4. could not resolve: every same-name, same-arity method here returns REST Assured
        List<MethodDeclaration> candidates = methodsByName.getOrDefault(name, List.of()).stream()
                .filter(m -> m.getParameters().size() == call.getArguments().size()
                        || (m.getParameters().isNonEmpty()
                            && m.getParameters().getLast().get().isVarArgs()))
                .collect(Collectors.toList());
        for (MethodDeclaration m : candidates) addEdge(call, m);
        if (!candidates.isEmpty() && candidates.stream()
                .allMatch(m -> raType(m.getType(), m.findCompilationUnit().orElse(null)) != null)) {
            return "name";
        }
        if (raMethods.contains(name)) return "name";
        return null;
    }

    boolean isRaExpr(Expression e) {
        if (e instanceof EnclosedExpr en) return isRaExpr(en.getInner());
        if (e instanceof CastExpr c) return raType(c.getType(), c.findCompilationUnit().orElse(null)) != null;
        if (e instanceof MethodCallExpr m) return raWhy(m) != null;
        if (e instanceof NameExpr || e instanceof FieldAccessExpr) return isRaValue(e);
        return false;
    }

    /** A variable, parameter or field whose declared type (or var initializer) is REST Assured. */
    boolean isRaValue(Expression e) {
        Boolean memo = valueMemo.get(e);
        if (memo != null) return memo;
        if (raBusy.containsKey(e)) return false;
        raBusy.put(e, true);
        boolean result = false;
        try {
            com.github.javaparser.resolution.declarations.ResolvedDeclaration d =
                    e.isNameExpr() ? e.asNameExpr().resolve() : e.asFieldAccessExpr().resolve();
            if (!(d instanceof ResolvedValueDeclaration v)) throw new IllegalStateException("not a value");
            Optional<Node> ast = v.toAst();
            if (ast.isPresent()) {
                Node n = ast.get();
                CompilationUnit cu = n.findCompilationUnit().orElse(null);
                if (n instanceof VariableDeclarator vd) {
                    result = raType(vd.getType(), cu) != null
                            || (vd.getType().isVarType() && vd.getInitializer().map(this::isRaExpr).orElse(false));
                } else if (n instanceof FieldDeclaration fd) {
                    result = raType(fd.getElementType(), cu) != null;
                } else if (n instanceof Parameter p) {
                    result = raType(p.getType(), cu) != null;
                }
            } else {
                result = v.getType().describe().startsWith(RA);
            }
        } catch (RuntimeException | StackOverflowError ignored) {
            // unknown name (e.g. a static field of an external class)
        }
        raBusy.remove(e);
        valueMemo.put(e, result);
        return result;
    }

    /** Fully qualified REST Assured type name for a type as written in cu, or null. */
    static String raType(Type t, CompilationUnit cu) {
        if (t == null) return null;
        Type element = t.getElementType();
        if (!(element instanceof ClassOrInterfaceType c)) return null;
        String written = c.getNameWithScope();
        if (written.startsWith(RA)) return written;
        if (cu == null) return null;
        String first = written.split("\\.")[0];
        String imported = importedRaType(cu, first);
        if (imported == null) return null;
        return written.contains(".") ? imported + written.substring(first.length()) : imported;
    }

    static String importedRaType(CompilationUnit cu, String simple) {
        for (ImportDeclaration imp : cu.getImports()) {
            if (imp.isStatic()) continue;
            String n = imp.getNameAsString();
            if (!imp.isAsterisk() && n.endsWith("." + simple)) return n.startsWith("io.restassured") ? n : null;
        }
        for (ImportDeclaration imp : cu.getImports()) {
            if (!imp.isStatic() && imp.isAsterisk() && imp.getNameAsString().startsWith("io.restassured")
                    && RA_TYPES.contains(simple)) {
                return imp.getNameAsString() + "." + simple;
            }
        }
        return null;
    }

    static boolean staticImportFromRa(CompilationUnit cu, String method) {
        for (ImportDeclaration imp : cu.getImports()) {
            if (!imp.isStatic()) continue;
            String n = imp.getNameAsString();
            if (!n.startsWith("io.restassured")) continue;
            if (imp.isAsterisk()) {
                if (n.endsWith(".RestAssured") && RA_STATIC_ENTRY.contains(method)) return true;
                if (n.endsWith("RestAssuredMockMvc") || n.endsWith("RestAssuredWebTestClient")) {
                    if (RA_STATIC_ENTRY.contains(method)) return true;
                }
            } else if (n.endsWith("." + method)) {
                return true;
            }
        }
        return false;
    }

    /** given() followed by request building, or then() followed by a response check. */
    static boolean looksLikeRa(MethodCallExpr call) {
        if (!call.getArguments().isEmpty()) return false;
        String name = call.getNameAsString();
        Optional<Node> parent = call.getParentNode();
        if (parent.isEmpty() || !(parent.get() instanceof MethodCallExpr next)) return false;
        if (next.getScope().isEmpty() || next.getScope().get() != call) return false;
        String nextName = next.getNameAsString();
        if (name.equals("given")) return SHAPE_AFTER_GIVEN.contains(nextName);
        if (name.equals("then")) {
            if (!SHAPE_AFTER_THEN.contains(nextName)) return false;
            // MockMvc / WebTestClient chains never call then() without arguments, but
            // BDD-style AssertJ/Mockito then(x) takes one; zero args is REST Assured.
            return true;
        }
        return false;
    }

    void addEdge(MethodCallExpr call, MethodDeclaration callee) {
        Object caller = enclosingMethod(call).map(m -> (Object) m)
                .orElse(call.findCompilationUnit().orElse(null));
        if (caller != null) {
            callEdges.computeIfAbsent(caller, k -> Collections.newSetFromMap(new IdentityHashMap<>())).add(callee);
        }
    }

    Set<MethodDeclaration> calleesOf(MethodCallExpr call) {
        Set<MethodDeclaration> out = Collections.newSetFromMap(new IdentityHashMap<>());
        raWhy(call);  // fills edges as a side effect
        Object caller = enclosingMethod(call).map(m -> (Object) m)
                .orElse(call.findCompilationUnit().orElse(null));
        Set<MethodDeclaration> edges = callEdges.get(caller);
        if (edges == null) return out;
        for (MethodDeclaration m : edges) if (m.getNameAsString().equals(call.getNameAsString())) out.add(m);
        return out;
    }

    static Optional<MethodDeclaration> enclosingMethod(Node n) {
        return n.findAncestor(MethodDeclaration.class);
    }

    static String superName(ClassOrInterfaceType t) {
        return t.getNameWithScope();
    }

    @SafeVarargs
    static <T> List<T> concat(List<? extends T>... lists) {
        List<T> out = new ArrayList<>();
        for (List<? extends T> l : lists) out.addAll(l);
        return out;
    }

    static <T> Set<T> union(Set<T> a, Set<T> b) {
        Set<T> out = new LinkedHashSet<>(a);
        out.addAll(b);
        return out;
    }

    // ---------------------------------------------------------------- assertion helpers
    record Helper(String name, String qualified, String file, int line, String reason) {}

    List<Helper> findHelpers() {
        Map<MethodDeclaration, String> found = new IdentityHashMap<>();
        List<MethodDeclaration> candidates = new ArrayList<>();
        for (CompilationUnit cu : units.values()) {
            for (MethodDeclaration md : cu.findAll(MethodDeclaration.class)) {
                if (md.getBody().isEmpty() || md.getParameters().isEmpty()) continue;
                if (md.getAnnotations().stream().anyMatch(a -> TEST_ANNOTATIONS.contains(a.getNameAsString()))) continue;
                candidates.add(md);
                String why = directAssertion(md, cu);
                if (why != null) found.put(md, why);
            }
        }
        boolean changed = true;
        while (changed) {
            changed = false;
            for (MethodDeclaration md : candidates) {
                if (found.containsKey(md)) continue;
                Set<String> params = paramNames(md);
                for (MethodCallExpr call : md.findAll(MethodCallExpr.class)) {
                    if (!argsMention(call, params)) continue;
                    boolean callsHelper = calleesOf(call).stream().anyMatch(found::containsKey)
                            || found.keySet().stream().anyMatch(h -> h.getNameAsString().equals(call.getNameAsString())
                                && h.getParameters().size() == call.getArguments().size());
                    if (callsHelper) { found.put(md, "calls-helper"); changed = true; break; }
                }
            }
        }
        List<Helper> out = new ArrayList<>();
        for (Map.Entry<MethodDeclaration, String> e : found.entrySet()) {
            MethodDeclaration md = e.getKey();
            String owner = md.findAncestor(ClassOrInterfaceDeclaration.class)
                    .flatMap(ClassOrInterfaceDeclaration::getFullyQualifiedName).orElse("?");
            String file = md.findCompilationUnit().flatMap(CompilationUnit::getStorage)
                    .map(s -> rel(s.getPath())).orElse("?");
            out.add(new Helper(md.getNameAsString(), owner + "#" + md.getNameAsString(), file,
                    md.getBegin().map(p -> p.line).orElse(0), e.getValue()));
        }
        out.sort(Comparator.comparing(Helper::file).thenComparing(Helper::line));
        return out;
    }

    /** "assert" if an assertion names a parameter, "response" if a parameter's response is checked. */
    String directAssertion(MethodDeclaration md, CompilationUnit cu) {
        Set<String> params = paramNames(md);
        Map<String, Type> types = new HashMap<>();
        for (Parameter p : md.getParameters()) types.put(p.getNameAsString(), p.getType());
        for (MethodCallExpr call : md.findAll(MethodCallExpr.class)) {
            String name = call.getNameAsString();
            if (ASSERT_CALLS.contains(name) && call.getScope().map(s -> !mentions(s, params)).orElse(true)
                    && argsMention(call, params)) {
                if (name.equals("then") && call.getArguments().isEmpty()) continue;
                return "assert";
            }
            if (RESPONSE_CHECKS.contains(name) && call.getScope().isPresent()) {
                Expression rootExpr = chainRoot(call);
                if (rootExpr instanceof NameExpr n && params.contains(n.getNameAsString())) {
                    Type t = types.get(n.getNameAsString());
                    String simple = t.getElementType() instanceof ClassOrInterfaceType c ? c.getNameAsString() : "";
                    boolean responseParam = RESPONSE_TYPES.contains(simple) && raType(t, cu) != null;
                    boolean afterThen = chainHas(call, "then");
                    if (responseParam || afterThen) {
                        if (name.equals("body") && call.getArguments().isEmpty()) continue;
                        return "response";
                    }
                }
            }
        }
        return null;
    }

    static Set<String> paramNames(CallableDeclaration<?> md) {
        Set<String> s = new HashSet<>();
        for (Parameter p : md.getParameters()) s.add(p.getNameAsString());
        return s;
    }

    static boolean argsMention(MethodCallExpr call, Set<String> names) {
        for (Expression a : call.getArguments()) if (mentions(a, names)) return true;
        return false;
    }

    static boolean mentions(Node n, Set<String> names) {
        if (n instanceof NameExpr ne && names.contains(ne.getNameAsString())) return true;
        for (NameExpr ne : n.findAll(NameExpr.class)) if (names.contains(ne.getNameAsString())) return true;
        return false;
    }

    static Expression chainRoot(MethodCallExpr call) {
        Expression e = call;
        while (e instanceof MethodCallExpr m && m.getScope().isPresent()) e = m.getScope().get();
        return e;
    }

    static boolean chainHas(MethodCallExpr call, String name) {
        Expression e = call.getScope().orElse(null);
        while (e instanceof MethodCallExpr m) {
            if (m.getNameAsString().equals(name)) return true;
            e = m.getScope().orElse(null);
        }
        return false;
    }

    // ---------------------------------------------------------------- output
    void write(Map<Path, String> reasons, Map<Path, String> indirect, List<Helper> helpers) throws IOException {
        Files.createDirectories(outDir);
        List<String> targets = new ArrayList<>();
        for (Path p : reasons.keySet()) targets.add(rel(p));
        if (includeIndirect) for (Path p : indirect.keySet()) targets.add(rel(p));
        Collections.sort(targets);
        Files.write(outDir.resolve("targets.txt"), targets, StandardCharsets.UTF_8);
        Set<String> names = new TreeSet<>();
        for (Helper h : helpers) names.add(h.name());
        Files.write(outDir.resolve("helpers.txt"), names, StandardCharsets.UTF_8);

        StringBuilder json = new StringBuilder();
        json.append("{\n  \"tool\": \"restassured-index-source\",\n  \"version\": \"").append(VERSION).append("\",\n");
        json.append("  \"files_scanned\": ").append(units.size()).append(",\n");
        json.append("  \"resolved_calls\": ").append(resolvedCalls).append(",\n");
        json.append("  \"unresolved_calls\": ").append(unresolvedCalls).append(",\n");
        json.append("  \"targets\": [");
        String sep = "\n";
        for (Map.Entry<Path, String> e : sorted(reasons)) {
            json.append(sep).append("    {\"file\": ").append(q(rel(e.getKey()))).append(", \"reason\": ").append(q(e.getValue())).append("}");
            sep = ",\n";
        }
        json.append("\n  ],\n  \"indirect\": [");
        sep = "\n";
        for (Map.Entry<Path, String> e : sorted(indirect)) {
            json.append(sep).append("    {\"file\": ").append(q(rel(e.getKey()))).append(", \"reason\": ").append(q(e.getValue())).append("}");
            sep = ",\n";
        }
        json.append("\n  ],\n  \"helpers\": [");
        sep = "\n";
        for (Helper h : helpers) {
            json.append(sep).append("    {\"name\": ").append(q(h.name())).append(", \"qualified\": ").append(q(h.qualified()))
                .append(", \"file\": ").append(q(h.file())).append(", \"line\": ").append(h.line())
                .append(", \"reason\": ").append(q(h.reason())).append("}");
            sep = ",\n";
        }
        json.append("\n  ],\n  \"parse_errors\": [");
        sep = "\n";
        for (String err : parseErrors) { json.append(sep).append("    ").append(q(err)); sep = ",\n"; }
        json.append("\n  ]\n}\n");
        Files.writeString(outDir.resolve("index.json"), json.toString(), StandardCharsets.UTF_8);

        if (!quiet) {
            PrintStream err = System.err;
            Map<String, Long> byReason = reasons.values().stream()
                    .collect(Collectors.groupingBy(r -> r, TreeMap::new, Collectors.counting()));
            err.printf("ra-source-index: %d files scanned, %d targets %s, %d indirect%s, %d helpers, %d parse errors%n",
                    units.size(), reasons.size(), byReason, indirect.size(),
                    includeIndirect ? " (included)" : " (not included)", names.size(), parseErrors.size());
        }
    }

    List<Map.Entry<Path, String>> sorted(Map<Path, String> m) {
        List<Map.Entry<Path, String>> l = new ArrayList<>(m.entrySet());
        l.sort(Comparator.comparing(e -> rel(e.getKey())));
        return l;
    }

    static String q(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"' -> b.append("\\\"");
                case '\\' -> b.append("\\\\");
                case '\n' -> b.append("\\n");
                case '\r' -> b.append("\\r");
                case '\t' -> b.append("\\t");
                default -> { if (c < 0x20) b.append(String.format("\\u%04x", (int) c)); else b.append(c); }
            }
        }
        return b.append('"').toString();
    }
}
