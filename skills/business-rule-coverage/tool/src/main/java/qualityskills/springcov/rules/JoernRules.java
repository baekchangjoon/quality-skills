package qualityskills.springcov.rules;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.javaparser.ast.body.MethodDeclaration;
import qualityskills.springcov.core.Endpoints;
import qualityskills.springcov.core.Sources;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

/** Reads the success rules that joern/success-rules.sc found and ties each to the endpoints whose handler reaches it. */
final class JoernRules {

    static SuccessReport read(Path file, Sources main, Endpoints eps) throws IOException {
        if (!Files.isRegularFile(file)) throw new IllegalArgumentException("--success-from: no file " + file);
        JsonNode j = new ObjectMapper().readTree(file.toFile());
        if (!j.path("rules").isArray() || !j.path("skipped").isArray()) {
            throw new IllegalArgumentException("--success-from: " + file + " was not written by joern/success-rules.sc");
        }
        List<SuccessRule.Skipped> skipped = new ArrayList<>();
        for (JsonNode s : j.path("skipped")) skipped.add(new SuccessRule.Skipped(s.path("file").asText(), s.path("method").textValue(), s.path("reason").asText()));
        Map<String, List<Endpoints.Endpoint>> byHandler = new HashMap<>();
        List<SuccessRule> rules = new ArrayList<>();
        for (JsonNode n : j.path("rules")) {
            SuccessRule r = new SuccessRule();
            r.kind = n.path("kind").asText();
            r.group = n.path("group").asText();
            r.file = n.path("file").asText();
            r.method = n.path("method").asText();
            r.condition = n.path("condition").asText();
            for (JsonNode x : n.path("lines")) r.lines.add(x.asInt());
            for (JsonNode x : n.path("taken_lines")) r.takenLines.add(x.asInt());
            for (JsonNode x : n.path("effects")) r.effects.add(x.asText());
            for (JsonNode x : n.path("literals")) r.literals.add(x.asText());
            r.line = r.lines.first();
            r.decidingLine = n.path("deciding_line").asInt(r.line);
            for (JsonNode x : n.path("handlers")) {
                List<Endpoints.Endpoint> of = byHandler.computeIfAbsent(x.asText(), k -> endpointsAt(k, main, eps));
                if (of.isEmpty()) r.notes.add("no endpoint read for the handler at " + x.asText());
                r.endpoints.addAll(of);
            }
            rules.add(r);
        }
        return new SuccessReport("joern", rules, skipped);
    }

    /** Endpoints of the handler method at "file:line"; Joern gives the line of its first annotation or of its name. */
    private static List<Endpoints.Endpoint> endpointsAt(String place, Sources main, Endpoints eps) {
        int colon = place.lastIndexOf(':');
        String file = place.substring(0, colon);
        int line = Integer.parseInt(place.substring(colon + 1));
        for (Map.Entry<MethodDeclaration, List<Endpoints.Endpoint>> e : eps.byHandler.entrySet()) {
            MethodDeclaration m = e.getKey();
            Sources.Unit u = main.unitOf(m);
            if (u != null && u.rel.equals(file) && Sources.line(m) <= line && line <= Sources.endLine(m)) return e.getValue();
        }
        return List.of();
    }
}
