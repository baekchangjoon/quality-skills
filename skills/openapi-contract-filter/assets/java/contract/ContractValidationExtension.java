package contract;

import com.atlassian.oai.validator.OpenApiInteractionValidator;
import com.atlassian.oai.validator.report.LevelResolver;
import com.atlassian.oai.validator.report.ValidationReport;
import com.atlassian.oai.validator.restassured.OpenApiValidationFilter;
import io.restassured.RestAssured;
import io.restassured.filter.Filter;
import io.restassured.filter.FilterContext;
import io.restassured.response.Response;
import io.restassured.specification.FilterableRequestSpecification;
import io.restassured.specification.FilterableResponseSpecification;
import org.junit.jupiter.api.extension.AfterEachCallback;
import org.junit.jupiter.api.extension.BeforeAllCallback;
import org.junit.jupiter.api.extension.BeforeEachCallback;
import org.junit.jupiter.api.extension.ExtensionContext;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;

/**
 * Validates every REST Assured request and response in the test suite against an OpenAPI spec.
 *
 * <p>Registered for all tests by JUnit's extension auto-detection
 * (META-INF/services/org.junit.jupiter.api.extension.Extension plus
 * junit.jupiter.extensions.autodetection.enabled=true), so no test class has to change.
 * It adds one global filter, {@code RestAssured.filters(...)}, that wraps
 * {@link OpenApiValidationFilter}: a response that breaks the spec fails the test with
 * {@code OpenApiValidationException}, even when the test's own assertions pass.
 *
 * <p>Settings (system property, then environment variable):
 * <ul>
 *   <li>{@code contract.spec} / {@code CONTRACT_SPEC}: spec file path or URL. Unset = no validation
 *       (or a failure when {@code contract.required=true}).</li>
 *   <li>{@code contract.required} / {@code CONTRACT_REQUIRED}: true = fail when the spec is unset.</li>
 *   <li>{@code contract.requestLevel} / {@code CONTRACT_REQUEST_LEVEL}: ERROR, WARN (default) or IGNORE
 *       for request-side checks, so negative tests can send invalid requests on purpose.
 *       Unknown path and method stay ERROR: they mean the test calls something the spec lacks.</li>
 *   <li>{@code contract.levels} / {@code CONTRACT_LEVELS}: extra levels, comma separated
 *       {@code key=LEVEL}, for example
 *       {@code validation.response.body.schema.additionalProperties=IGNORE}. Applied last.</li>
 *   <li>{@code contract.basePath} / {@code CONTRACT_BASE_PATH}: base path override when the server
 *       is mounted under a prefix the spec does not declare.</li>
 *   <li>{@code contract.log} / {@code CONTRACT_LOG}: where to record each validated call
 *       (default target/contract-validation/interactions.tsv, or build/... for Gradle).</li>
 * </ul>
 * Tests tagged {@code @Tag("no-contract")} are not validated (recorded as SKIPPED).
 */
public final class ContractValidationExtension implements BeforeAllCallback, BeforeEachCallback, AfterEachCallback {

    public static final String SKIP_TAG = "no-contract";

    private static final Object LOCK = new Object();
    private static volatile RecordingFilter filter;
    private static volatile boolean disabled;
    private static final ThreadLocal<String> CURRENT_TEST = new ThreadLocal<>();
    private static final ThreadLocal<Boolean> SKIP = ThreadLocal.withInitial(() -> false);

    @Override
    public void beforeAll(ExtensionContext context) {
        ensureInstalled();
    }

    @Override
    public void beforeEach(ExtensionContext context) {
        ensureInstalled();  // again, in case a test called RestAssured.reset()
        CURRENT_TEST.set(context.getRequiredTestClass().getSimpleName() + "#" + context.getDisplayName());
        SKIP.set(context.getTags().contains(SKIP_TAG));
    }

    @Override
    public void afterEach(ExtensionContext context) {
        CURRENT_TEST.remove();
        SKIP.remove();
    }

    private static void ensureInstalled() {
        if (disabled) {
            return;
        }
        synchronized (LOCK) {
            if (filter == null) {
                String spec = setting("contract.spec", "CONTRACT_SPEC", "");
                if (spec.isBlank()) {
                    if (Boolean.parseBoolean(setting("contract.required", "CONTRACT_REQUIRED", "false"))) {
                        throw new IllegalStateException(
                            "contract.required is true but no OpenAPI spec is set (contract.spec or CONTRACT_SPEC)");
                    }
                    System.err.println("[contract] No OpenAPI spec set (contract.spec / CONTRACT_SPEC): "
                        + "responses are NOT validated in this run.");
                    disabled = true;
                    return;
                }
                filter = new RecordingFilter(new OpenApiValidationFilter(buildValidator(spec)), logPath());
                System.err.println("[contract] Validating REST Assured calls against " + spec);
            }
            if (!RestAssured.filters().contains(filter)) {
                RestAssured.filters(filter);
            }
        }
    }

    private static OpenApiInteractionValidator buildValidator(String spec) {
        ValidationReport.Level requestLevel =
            ValidationReport.Level.valueOf(setting("contract.requestLevel", "CONTRACT_REQUEST_LEVEL", "WARN").toUpperCase());
        LevelResolver.Builder levels = LevelResolver.create()
            .withLevel("validation.request", requestLevel)
            .withLevel("validation.request.path.missing", ValidationReport.Level.ERROR)
            .withLevel("validation.request.operation.notAllowed", ValidationReport.Level.ERROR);
        for (String entry : setting("contract.levels", "CONTRACT_LEVELS", "").split(",")) {
            String[] pair = entry.split("=", 2);
            if (pair.length == 2 && !pair[0].isBlank()) {
                levels.withLevel(pair[0].trim(), ValidationReport.Level.valueOf(pair[1].trim().toUpperCase()));
            }
        }
        OpenApiInteractionValidator.Builder builder =
            OpenApiInteractionValidator.createFor(spec).withLevelResolver(levels.build());
        String basePath = setting("contract.basePath", "CONTRACT_BASE_PATH", "");
        if (!basePath.isBlank()) {
            builder.withBasePathOverride(basePath);
        }
        return builder.build();
    }

    private static Path logPath() {
        String configured = setting("contract.log", "CONTRACT_LOG", "");
        if (!configured.isBlank()) {
            return Paths.get(configured);
        }
        String dir = Files.isDirectory(Paths.get("build")) && !Files.isDirectory(Paths.get("target")) ? "build" : "target";
        return Paths.get(dir, "contract-validation", "interactions.tsv");
    }

    private static String setting(String property, String env, String fallback) {
        String value = System.getProperty(property);
        if (value == null || value.isBlank()) {
            value = System.getenv(env);
        }
        return value == null ? fallback : value.trim();
    }

    /** Delegates to OpenApiValidationFilter and appends one line per call to a TSV log. */
    static final class RecordingFilter implements Filter {
        private final OpenApiValidationFilter delegate;
        private final Path log;

        RecordingFilter(OpenApiValidationFilter delegate, Path log) {
            this.delegate = delegate;
            this.log = log;
        }

        @Override
        public Response filter(FilterableRequestSpecification request,
                               FilterableResponseSpecification response, FilterContext context) {
            String method = request.getMethod();
            String path = request.getDerivedPath();
            if (SKIP.get()) {
                Response result = context.next(request, response);
                record("SKIPPED", method, path, String.valueOf(result.statusCode()), "");
                return result;
            }
            try {
                Response result = delegate.filter(request, response, context);
                record("OK", method, path, String.valueOf(result.statusCode()), "");
                return result;
            } catch (OpenApiValidationFilter.OpenApiValidationException e) {
                record("VIOLATION", method, path, "-", summary(e.getValidationReport()));
                throw e;
            }
        }

        private void record(String result, String method, String path, String status, String message) {
            String test = CURRENT_TEST.get() == null ? "-" : CURRENT_TEST.get();
            String line = String.join("\t", result, method, path, status, test, oneLine(message)) + "\n";
            synchronized (LOCK) {
                try {
                    Files.createDirectories(log.toAbsolutePath().getParent());
                    Files.write(log, line.getBytes(StandardCharsets.UTF_8),
                        StandardOpenOption.CREATE, StandardOpenOption.APPEND);
                } catch (IOException e) {
                    throw new UncheckedIOException("cannot write " + log, e);
                }
            }
        }

        private static String summary(ValidationReport report) {
            StringBuilder text = new StringBuilder();
            for (ValidationReport.Message message : report.getMessages()) {
                if (message.getLevel() == ValidationReport.Level.ERROR) {
                    if (text.length() > 0) {
                        text.append("; ");
                    }
                    text.append(message.getKey()).append(": ").append(message.getMessage());
                }
            }
            return text.toString();
        }

        private static String oneLine(String text) {
            return text == null ? "" : text.replaceAll("\\s+", " ").trim();
        }
    }
}
