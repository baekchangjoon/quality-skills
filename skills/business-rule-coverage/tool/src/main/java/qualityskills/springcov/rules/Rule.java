package qualityskills.springcov.rules;

import qualityskills.springcov.core.Endpoints;
import qualityskills.springcov.core.TestModel;

import java.util.*;

/** One business rule: a place in main code that rejects a request with an error response. */
public final class Rule {
    public String id;              // file:line
    public String kind;            // throw | lazy-throw | eager-error | error-response | validation
    public String category;        // guard | translation | default | startup | validation
    public String file;
    public String module;
    public int line;
    public int endLine;
    public boolean sameLineAsCondition;
    public boolean lineRunsOnSuccess;   // e.g. orElse(ResponseEntity.notFound().build()): line coverage cannot show firing
    public String method;          // Class#method
    public String condition;       // guarding condition, shortened
    /** Lines of the guarding condition, plus the lines that fill the local variables it reads. */
    public final SortedSet<Integer> guardLines = new TreeSet<>();
    public String member;          // validation: Java name of the constrained field or parameter
    public String exception;       // simple type name, or the constraint annotation for validation
    public String field;           // validation: property name
    public Integer status;
    public String statusSource;    // handler | exception | response-status | default | custom-error-handler | unknown
    public String handler;         // Class#method of the @ExceptionHandler, if any
    public final List<String> messageTokens = new ArrayList<>();
    public final List<String> codeTokens = new ArrayList<>();
    public boolean messageVisible;
    public boolean codeVisible;
    public boolean fieldVisible;
    public final List<String> visibleTokens = new ArrayList<>();
    public final List<Endpoints.Endpoint> endpoints = new ArrayList<>();
    public boolean nonHttpEntry;   // reachable only from listeners/schedulers
    public String distinguishable; // status | token | no | unknown
    public final List<String> sameSignatureAs = new ArrayList<>();
    public boolean inScope = true;
    public String outOfScopeReason;
    public final List<String> notes = new ArrayList<>();

    // results
    public String verdict;
    public final List<String> firedBy = new ArrayList<>();
    public final List<String> statusAssertedBy = new ArrayList<>();
    public final List<String> distinguishedBy = new ArrayList<>();

    /** The assertions behind the verdict: what a test compared, and whether that is the status or a telling token. */
    public final List<Evidence> evidence = new ArrayList<>();

    public record Evidence(TestModel.TestCase test, TestModel.Assertion assertion, String shows) {
        public static final String STATUS = "status", TOKEN = "token";
    }

    public String signature() {
        List<String> t = new ArrayList<>(visibleTokens);
        Collections.sort(t);
        return (status == null ? "?" : status) + "|" + String.join("|", t);
    }
}
