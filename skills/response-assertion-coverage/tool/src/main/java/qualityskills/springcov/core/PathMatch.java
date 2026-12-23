package qualityskills.springcov.core;

import java.util.*;

/** Matches the paths that tests call against endpoint templates. */
public final class PathMatch {

    private final List<Endpoints.Endpoint> endpoints;
    private final SpringProps props;
    private final List<String[]> prefixMaps; // {from, to}: a test path starting with from is rewritten to to

    public PathMatch(List<Endpoints.Endpoint> endpoints, SpringProps props, List<String[]> prefixMaps) {
        this.endpoints = endpoints;
        this.props = props;
        this.prefixMaps = prefixMaps;
    }

    /** Normalizes a path a test built: drops scheme/host, query, a leading unknown base, double slashes. */
    public static String normalizeCallPath(String raw) {
        if (raw == null) return null;
        String p = raw.trim();
        p = p.replaceFirst("^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]*", "");
        int q = p.indexOf('?');
        if (q >= 0) p = p.substring(0, q);
        int h = p.indexOf('#');
        if (h >= 0) p = p.substring(0, h);
        // leading unknown part (base URL variable) followed by a slash
        while (p.startsWith("{*}/") || p.startsWith("{*}{*}")) p = p.substring(3);
        if (p.equals("{*}") || p.isEmpty()) return null;
        if (!p.startsWith("/")) {
            if (p.startsWith("{*}")) p = p.substring(3);
            if (!p.startsWith("/")) p = "/" + p;
        }
        p = p.replaceAll("/+", "/");
        if (p.length() > 1 && p.endsWith("/")) p = p.substring(0, p.length() - 1);
        return p;
    }

    /** Best endpoint for (method, path) or null. */
    public Endpoints.Endpoint match(String method, String rawPath) {
        String path = normalizeCallPath(rawPath);
        if (path == null) return null;
        List<String> candidates = new ArrayList<>();
        candidates.add(path);
        for (String[] m : prefixMaps) {
            if (path.startsWith(m[0])) candidates.add(Endpoints.normPath(m[1] + path.substring(m[0].length())));
        }
        Endpoints.Endpoint best = null;
        int bestScore = -1;
        for (String cand : candidates) {
            for (Endpoints.Endpoint e : endpoints) {
                if (!(e.method.equals(method) || e.method.equals("ANY") || method.equals("ANY"))) continue;
                for (String tpl : List.of(e.path, Endpoints.normPath(props.contextPath(e.module) + e.path))) {
                    int s = score(tpl, cand);
                    if (s > bestScore || (s == bestScore && s >= 0 && best != null && !best.method.equals(method) && e.method.equals(method))) {
                        bestScore = s;
                        best = e;
                    }
                }
            }
        }
        return bestScore >= 0 ? best : null;
    }

    /** -1 when no match; otherwise the number of literal segments that matched exactly. */
    public static int score(String template, String path) {
        String[] t = split(template);
        String[] p = split(path);
        if (t.length != p.length) return -1;
        int score = 0;
        for (int i = 0; i < t.length; i++) {
            boolean tv = t[i].startsWith("{") && t[i].endsWith("}");
            boolean pv = p[i].contains("{");
            if (tv) {
                if (pv) score += 1; // variable against variable beats variable against a literal
                continue;
            }
            if (pv) {
                // a test segment like "{*}" or "abc{*}" matches a literal only when its literal part fits
                String re = java.util.regex.Pattern.quote(p[i]).replace("{*}", "\\E.*\\Q").replaceAll("\\{[A-Za-z0-9_]+}", "\\\\E.*\\\\Q");
                if (!t[i].matches(re)) return -1;
                continue;
            }
            if (!t[i].equals(p[i])) return -1;
            score += 2;
        }
        return score;
    }

    private static String[] split(String p) {
        String x = p.startsWith("/") ? p.substring(1) : p;
        return x.isEmpty() ? new String[0] : x.split("/");
    }
}
