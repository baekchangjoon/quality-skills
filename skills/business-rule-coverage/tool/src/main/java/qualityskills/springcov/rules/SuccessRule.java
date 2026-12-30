package qualityskills.springcov.rules;

import qualityskills.springcov.core.Endpoints;

import java.util.*;

/**
 * A rule on the success path: a condition that turns nobody down but decides a value in the response body, a stored
 * value, or which rows a list holds. An engine fills in the first block; SuccessReport fills in the verdict.
 */
final class SuccessRule {
    String kind;       // if | ternary | filter | expression
    String group;      // rule | presence (only asks whether a value was given; counted apart)
    String file, method, condition;
    int line;          // first condition line
    int decidingLine;  // for a filter: the line of the lambda's result, where its body is
    final SortedSet<Integer> lines = new TreeSet<>();       // condition lines, merged conditions included
    final SortedSet<Integer> takenLines = new TreeSet<>();  // lines that run only when the condition decides
    final SortedSet<String> effects = new TreeSet<>();      // "response:field" ("response:" = whole body), "db:Entity.field", "view:name", "...[]" = members of a list
    final SortedSet<String> literals = new TreeSet<>();     // strings the taken side writes, to match a check of the whole body
    final Set<Endpoints.Endpoint> endpoints = new LinkedHashSet<>();
    final List<String> notes = new ArrayList<>();

    String verdict;
    final List<String> firedBy = new ArrayList<>(), satisfiedBy = new ArrayList<>(), weakBy = new ArrayList<>();

    String id() {
        return file + ":" + line;
    }

    /** A place an engine could not read to the end. Reported, so that "0 rules" never hides it. */
    record Skipped(String file, String method, String reason) {
    }
}
