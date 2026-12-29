package qualityskills.springcov.core;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParseResult;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.ImportDeclaration;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.*;
import com.github.javaparser.ast.expr.*;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.Type;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.stream.Stream;

/**
 * Parsed Java sources of one side (main or test) plus name indexes.
 *
 * <p>Shared by business-rule-coverage and response-assertion-coverage. Keep the two copies
 * identical (tests/springcov-selftest.sh checks this).
 */
public final class Sources {

    /** One parsed file. */
    public static final class Unit {
        public final Path file;      // absolute
        public final String rel;     // relative to the repository root, forward slashes
        public final CompilationUnit cu;
        public final String pkg;
        public final String module;  // path prefix before src/main/java or src/test/java ("" for root)

        Unit(Path file, String rel, CompilationUnit cu) {
            this.file = file;
            this.rel = rel;
            this.cu = cu;
            this.pkg = cu.getPackageDeclaration().map(p -> p.getNameAsString()).orElse("");
            int i = rel.indexOf("src/");
            this.module = i > 0 ? rel.substring(0, i - 1) : "";
        }
    }

    public final Path root;
    public final List<Unit> units = new ArrayList<>();
    public final List<String> parseErrors = new ArrayList<>();
    public final Map<String, List<TypeDeclaration<?>>> typesBySimple = new HashMap<>();
    public final Map<String, TypeDeclaration<?>> typesByFqcn = new HashMap<>();
    public final IdentityHashMap<TypeDeclaration<?>, Unit> unitOfType = new IdentityHashMap<>();
    public final IdentityHashMap<CompilationUnit, Unit> unitOfCu = new IdentityHashMap<>();

    private Sources(Path root) {
        this.root = root;
    }

    public static final Set<String> SKIP_DIRS = Set.of("build", "target", "node_modules", "out", "bin");

    /** Build output and hidden folders (.git, .gradle, .claude: a skill installed there carries Java sources of its own). */
    static boolean skipped(String dirName) {
        return SKIP_DIRS.contains(dirName) || dirName.startsWith(".");
    }

    /** Directories under root that end with the given suffix (for example src/main/java). */
    public static List<Path> findDirs(Path root, String... suffixes) throws IOException {
        List<Path> out = new ArrayList<>();
        Files.walkFileTree(root, new SimpleFileVisitor<>() {
            @Override
            public FileVisitResult preVisitDirectory(Path dir, java.nio.file.attribute.BasicFileAttributes attrs) {
                String name = dir.getFileName() == null ? "" : dir.getFileName().toString();
                if (!dir.equals(root) && skipped(name)) return FileVisitResult.SKIP_SUBTREE;
                String p = dir.toString().replace('\\', '/');
                for (String s : suffixes) {
                    if (p.endsWith("/" + s)) {
                        out.add(dir);
                        return FileVisitResult.SKIP_SUBTREE;
                    }
                }
                return FileVisitResult.CONTINUE;
            }
        });
        Collections.sort(out);
        return out;
    }

    public static Sources load(Path root, List<Path> dirs) throws IOException {
        Sources s = new Sources(root.toAbsolutePath().normalize());
        ParserConfiguration cfg = new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setAttributeComments(false)
                .setCharacterEncoding(StandardCharsets.UTF_8);
        JavaParser parser = new JavaParser(cfg);
        List<Path> files = new ArrayList<>();
        for (Path d : dirs) {
            if (!Files.isDirectory(d)) continue;
            try (Stream<Path> w = Files.walk(d)) {
                w.filter(p -> p.toString().endsWith(".java") && Files.isRegularFile(p)).forEach(files::add);
            }
        }
        Collections.sort(files);
        for (Path f : files) {
            String rel = s.root.relativize(f.toAbsolutePath().normalize()).toString().replace('\\', '/');
            ParseResult<CompilationUnit> r;
            try {
                r = parser.parse(f);
            } catch (Exception e) {
                s.parseErrors.add(rel + ": " + e.getMessage());
                continue;
            }
            if (r.getResult().isEmpty() || !r.isSuccessful()) {
                String msg = r.getProblems().isEmpty() ? "parse failed" : r.getProblems().get(0).getMessage();
                s.parseErrors.add(rel + ": " + msg.split("\n")[0]);
                if (r.getResult().isEmpty()) continue;
            }
            Unit u = new Unit(f, rel, r.getResult().get());
            s.units.add(u);
            s.unitOfCu.put(u.cu, u);
            for (TypeDeclaration<?> t : u.cu.findAll(TypeDeclaration.class)) {
                s.typesBySimple.computeIfAbsent(t.getNameAsString(), k -> new ArrayList<>()).add(t);
                s.typesByFqcn.put(fqcn(t), t);
                s.unitOfType.put(t, u);
            }
        }
        return s;
    }

    // ------------------------------------------------------------------ names

    public static String fqcn(TypeDeclaration<?> t) {
        return t.getFullyQualifiedName().orElse(t.getNameAsString());
    }

    /** Binary-ish name as JUnit/pjacoco uses it: nested classes joined with '$'. */
    public static String binaryName(TypeDeclaration<?> t) {
        Deque<String> parts = new ArrayDeque<>();
        Node n = t;
        String pkg = "";
        while (n != null) {
            if (n instanceof TypeDeclaration<?> td) parts.addFirst(td.getNameAsString());
            if (n instanceof CompilationUnit cu) pkg = cu.getPackageDeclaration().map(p -> p.getNameAsString()).orElse("");
            n = n.getParentNode().orElse(null);
        }
        return (pkg.isEmpty() ? "" : pkg + ".") + String.join("$", parts);
    }

    public Unit unitOf(Node n) {
        return n.findCompilationUnit().map(unitOfCu::get).orElse(null);
    }

    public static String simple(String typeName) {
        String t = typeName;
        int lt = t.indexOf('<');
        if (lt >= 0) t = t.substring(0, lt);
        t = t.replace("[]", "").trim();
        int dot = t.lastIndexOf('.');
        return dot >= 0 ? t.substring(dot + 1) : t;
    }

    public static String simple(Type t) {
        if (t instanceof ClassOrInterfaceType c) return c.getNameAsString();
        return simple(t.asString());
    }

    /** Type declaration for a simple name, preferring the same package / imports of the given node. */
    public TypeDeclaration<?> type(String simpleName, Node context) {
        List<TypeDeclaration<?>> list = typesBySimple.get(simple(simpleName));
        if (list == null || list.isEmpty()) return null;
        if (list.size() == 1 || context == null) return list.get(0);
        CompilationUnit cu = context.findCompilationUnit().orElse(null);
        if (cu != null) {
            String pkg = cu.getPackageDeclaration().map(p -> p.getNameAsString()).orElse("");
            for (ImportDeclaration imp : cu.getImports()) {
                String n = imp.getNameAsString();
                for (TypeDeclaration<?> t : list) if (fqcn(t).equals(n)) return t;
            }
            for (TypeDeclaration<?> t : list) {
                String f = fqcn(t);
                if (f.equals(pkg + "." + t.getNameAsString())) return t;
            }
        }
        return list.get(0);
    }

    public TypeDeclaration<?> superType(TypeDeclaration<?> t) {
        if (t instanceof ClassOrInterfaceDeclaration c && !c.getExtendedTypes().isEmpty() && !c.isInterface()) {
            return type(c.getExtendedTypes().get(0).getNameAsString(), t);
        }
        return null;
    }

    /** Simple names of the direct supertypes (extends + implements), repo or not. */
    public static List<String> superNames(TypeDeclaration<?> t) {
        List<String> out = new ArrayList<>();
        if (t instanceof ClassOrInterfaceDeclaration c) {
            c.getExtendedTypes().forEach(x -> out.add(x.getNameAsString()));
            c.getImplementedTypes().forEach(x -> out.add(x.getNameAsString()));
        } else if (t instanceof EnumDeclaration e) {
            e.getImplementedTypes().forEach(x -> out.add(x.getNameAsString()));
        } else if (t instanceof RecordDeclaration r) {
            r.getImplementedTypes().forEach(x -> out.add(x.getNameAsString()));
        }
        return out;
    }

    /** All supertype simple names, following repository declarations, nearest first. */
    public List<String> ancestry(String simpleName, Node context) {
        List<String> out = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        Deque<String> q = new ArrayDeque<>();
        q.add(simple(simpleName));
        while (!q.isEmpty()) {
            String n = q.poll();
            if (!seen.add(n)) continue;
            out.add(n);
            TypeDeclaration<?> t = type(n, context);
            if (t != null) {
                q.addAll(superNames(t));
            } else {
                String jdk = JDK_EXCEPTION_PARENT.get(n);
                if (jdk != null) q.add(jdk);
            }
        }
        return out;
    }

    /** Parents of common library exceptions, so handler matching works without a classpath. */
    public static final Map<String, String> JDK_EXCEPTION_PARENT = Map.ofEntries(
            Map.entry("Exception", "Throwable"), Map.entry("RuntimeException", "Exception"),
            Map.entry("Error", "Throwable"),
            Map.entry("IllegalArgumentException", "RuntimeException"),
            Map.entry("IllegalStateException", "RuntimeException"),
            Map.entry("NumberFormatException", "IllegalArgumentException"),
            Map.entry("NullPointerException", "RuntimeException"),
            Map.entry("UnsupportedOperationException", "RuntimeException"),
            Map.entry("ArithmeticException", "RuntimeException"),
            Map.entry("IndexOutOfBoundsException", "RuntimeException"),
            Map.entry("ClassCastException", "RuntimeException"),
            Map.entry("NoSuchElementException", "RuntimeException"),
            Map.entry("ConcurrentModificationException", "RuntimeException"),
            Map.entry("DateTimeException", "RuntimeException"),
            Map.entry("DateTimeParseException", "DateTimeException"),
            Map.entry("UncheckedIOException", "RuntimeException"),
            Map.entry("IOException", "Exception"),
            Map.entry("TimeoutException", "Exception"),
            Map.entry("EntityNotFoundException", "PersistenceException"),
            Map.entry("PersistenceException", "RuntimeException"),
            Map.entry("OptimisticLockException", "PersistenceException"),
            Map.entry("NestedRuntimeException", "RuntimeException"),
            Map.entry("ErrorResponseException", "NestedRuntimeException"),
            Map.entry("ResponseStatusException", "ErrorResponseException"),
            Map.entry("DataAccessException", "NestedRuntimeException"),
            Map.entry("DataIntegrityViolationException", "DataAccessException"),
            Map.entry("DuplicateKeyException", "DataIntegrityViolationException"),
            Map.entry("EmptyResultDataAccessException", "DataAccessException"),
            Map.entry("OptimisticLockingFailureException", "DataAccessException"),
            Map.entry("ObjectOptimisticLockingFailureException", "OptimisticLockingFailureException"),
            Map.entry("ConstraintViolationException", "ValidationException"),
            Map.entry("ValidationException", "RuntimeException"),
            Map.entry("MethodArgumentNotValidException", "BindException"),
            Map.entry("BindException", "Exception"),
            Map.entry("WebExchangeBindException", "ServerWebInputException"),
            Map.entry("ServerWebInputException", "ResponseStatusException"),
            Map.entry("HttpMessageNotReadableException", "HttpMessageConversionException"),
            Map.entry("HttpMessageConversionException", "NestedRuntimeException"),
            Map.entry("MissingServletRequestParameterException", "Exception"),
            Map.entry("MethodArgumentTypeMismatchException", "TypeMismatchException"),
            Map.entry("TypeMismatchException", "NestedRuntimeException"),
            Map.entry("AccessDeniedException", "RuntimeException"),
            Map.entry("AuthenticationException", "RuntimeException"),
            Map.entry("BadCredentialsException", "AuthenticationException"),
            Map.entry("UsernameNotFoundException", "AuthenticationException"),
            Map.entry("InsufficientAuthenticationException", "AuthenticationException"),
            Map.entry("WebClientResponseException", "WebClientException"),
            Map.entry("WebClientException", "NestedRuntimeException"),
            Map.entry("RestClientException", "NestedRuntimeException"),
            Map.entry("HttpClientErrorException", "HttpStatusCodeException"),
            Map.entry("HttpServerErrorException", "HttpStatusCodeException"),
            Map.entry("HttpStatusCodeException", "RestClientResponseException"),
            Map.entry("RestClientResponseException", "RestClientException"),
            Map.entry("ResourceAccessException", "RestClientException"),
            Map.entry("JwtException", "RuntimeException"),
            Map.entry("ExpiredJwtException", "JwtException"));

    public boolean isThrowableName(String simpleName, Node context) {
        String s = simple(simpleName);
        if (s.endsWith("Exception") || s.endsWith("Error") || s.equals("Throwable")) return true;
        List<String> anc = ancestry(s, context);
        return anc.contains("Throwable") || anc.contains("Exception") || anc.contains("RuntimeException");
    }

    // ------------------------------------------------------------------ helpers

    public static int line(Node n) {
        return n.getBegin().map(p -> p.line).orElse(0);
    }

    public static int endLine(Node n) {
        return n.getEnd().map(p -> p.line).orElse(line(n));
    }

    public static AnnotationExpr ann(com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> n, String... simpleNames) {
        for (AnnotationExpr a : n.getAnnotations()) {
            String s = simple(a.getNameAsString());
            for (String want : simpleNames) if (s.equals(want)) return a;
        }
        return null;
    }

    public static boolean has(com.github.javaparser.ast.nodeTypes.NodeWithAnnotations<?> n, String... simpleNames) {
        return ann(n, simpleNames) != null;
    }

    /** Annotation attribute; "value" also matches a single-member annotation. */
    public static Expression attr(AnnotationExpr a, String... keys) {
        if (a == null) return null;
        if (a instanceof SingleMemberAnnotationExpr s) {
            for (String k : keys) if (k.equals("value")) return s.getMemberValue();
            return null;
        }
        if (a instanceof NormalAnnotationExpr n) {
            for (String k : keys) {
                for (MemberValuePair p : n.getPairs()) if (p.getNameAsString().equals(k)) return p.getValue();
            }
        }
        return null;
    }

    public static List<Expression> elements(Expression e) {
        if (e == null) return List.of();
        if (e instanceof ArrayInitializerExpr a) return new ArrayList<>(a.getValues());
        return List.of(e);
    }

    // ------------------------------------------------------------------ constants

    /** Value of a compile-time String/int constant expression, or null. */
    public String constant(Expression e, Node context) {
        return constant(e, context, 0);
    }

    private String constant(Expression e, Node context, int depth) {
        if (e == null || depth > 8) return null;
        if (e instanceof StringLiteralExpr s) return s.asString();
        if (e instanceof TextBlockLiteralExpr t) return t.asString();
        if (e instanceof IntegerLiteralExpr i) return i.getValue().replace("_", "");
        if (e instanceof LongLiteralExpr l) return l.getValue().replace("_", "").replaceAll("[lL]$", "");
        if (e instanceof CharLiteralExpr c) return c.asChar() + "";
        if (e instanceof EnclosedExpr en) return constant(en.getInner(), context, depth + 1);
        if (e instanceof BinaryExpr b && b.getOperator() == BinaryExpr.Operator.PLUS) {
            String l = constant(b.getLeft(), context, depth + 1);
            String r = constant(b.getRight(), context, depth + 1);
            return l != null && r != null ? l + r : null;
        }
        if (e instanceof NameExpr n) {
            Expression init = fieldInit(n.getNameAsString(), null, context);
            return init == null ? null : constant(init, init, depth + 1);
        }
        if (e instanceof FieldAccessExpr f) {
            String owner = f.getScope().toString();
            Expression init = fieldInit(f.getNameAsString(), simple(owner), context);
            return init == null ? null : constant(init, init, depth + 1);
        }
        return null;
    }

    /** Initializer of a static final field by name, in the enclosing types or in the named owner type. */
    public Expression fieldInit(String name, String ownerSimple, Node context) {
        List<TypeDeclaration<?>> scope = new ArrayList<>();
        if (ownerSimple != null) {
            List<TypeDeclaration<?>> l = typesBySimple.get(ownerSimple);
            if (l != null) scope.addAll(l);
        } else if (context != null) {
            Node n = context;
            while (n != null) {
                if (n instanceof TypeDeclaration<?> t) {
                    scope.add(t);
                    TypeDeclaration<?> sup = superType(t);
                    if (sup != null) scope.add(sup);
                }
                n = n.getParentNode().orElse(null);
            }
            CompilationUnit cu = context.findCompilationUnit().orElse(null);
            if (cu != null) {
                for (ImportDeclaration imp : cu.getImports()) {
                    if (imp.isStatic() && !imp.isAsterisk() && imp.getNameAsString().endsWith("." + name)) {
                        String owner = imp.getNameAsString();
                        owner = owner.substring(0, owner.length() - name.length() - 1);
                        TypeDeclaration<?> t = typesByFqcn.get(owner);
                        if (t != null) scope.add(t);
                    } else if (imp.isStatic() && imp.isAsterisk()) {
                        TypeDeclaration<?> t = typesByFqcn.get(imp.getNameAsString());
                        if (t != null) scope.add(t);
                    }
                }
            }
        }
        for (TypeDeclaration<?> t : scope) {
            for (FieldDeclaration fd : t.getFields()) {
                boolean constLike = fd.isStatic() || (t instanceof ClassOrInterfaceDeclaration c && c.isInterface());
                if (!constLike) continue;
                for (VariableDeclarator v : fd.getVariables()) {
                    if (v.getNameAsString().equals(name) && v.getInitializer().isPresent()) return v.getInitializer().get();
                }
            }
        }
        return null;
    }

    /**
     * A path-like string from an expression: literal parts kept, unknown parts become {*}.
     * Returns null when nothing literal is known.
     */
    public String template(Expression e, Node context) {
        String c = constant(e, context);
        if (c != null) return c;
        StringBuilder sb = new StringBuilder();
        boolean[] known = {false};
        appendTemplate(e, context, sb, known, 0);
        return known[0] ? sb.toString() : null;
    }

    private void appendTemplate(Expression e, Node context, StringBuilder sb, boolean[] known, int depth) {
        if (depth > 10) {
            sb.append("{*}");
            return;
        }
        String c = constant(e, context);
        if (c != null) {
            sb.append(c);
            known[0] = true;
            return;
        }
        if (e instanceof EnclosedExpr en) {
            appendTemplate(en.getInner(), context, sb, known, depth + 1);
        } else if (e instanceof BinaryExpr b && b.getOperator() == BinaryExpr.Operator.PLUS) {
            appendTemplate(b.getLeft(), context, sb, known, depth + 1);
            appendTemplate(b.getRight(), context, sb, known, depth + 1);
        } else if (e instanceof MethodCallExpr m && m.getNameAsString().equals("formatted") && m.getScope().isPresent()) {
            String fmt = constant(m.getScope().get(), context);
            if (fmt != null) {
                sb.append(fmt.replaceAll("%[-#+ 0,(]*\\d*(\\.\\d+)?[a-zA-Z]", "{*}"));
                known[0] = true;
            } else sb.append("{*}");
        } else if (e instanceof MethodCallExpr m && m.getNameAsString().equals("format") && m.getArguments().size() >= 1
                && m.getScope().map(s -> s.toString().equals("String")).orElse(false)) {
            String fmt = constant(m.getArgument(0), context);
            if (fmt != null) {
                sb.append(fmt.replaceAll("%[-#+ 0,(]*\\d*(\\.\\d+)?[a-zA-Z]", "{*}"));
                known[0] = true;
            } else sb.append("{*}");
        } else if (e instanceof MethodCallExpr m && m.getNameAsString().equals("create") && m.getArguments().size() == 1
                && m.getScope().map(s -> s.toString().equals("URI")).orElse(false)) {
            appendTemplate(m.getArgument(0), context, sb, known, depth + 1);
        } else {
            sb.append("{*}");
        }
    }

    public static String rel(Path root, Path p) {
        return root.toAbsolutePath().normalize().relativize(p.toAbsolutePath().normalize()).toString().replace('\\', '/');
    }

    public static String read(Path p) throws IOException {
        return Files.readString(p, StandardCharsets.UTF_8);
    }
}
