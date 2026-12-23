package qualityskills.springcov.core;

import org.yaml.snakeyaml.LoaderOptions;
import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.constructor.SafeConstructor;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.*;
import java.util.*;
import java.util.stream.Stream;

/**
 * application*.properties / application*.yml values per module (the folder that holds src/main).
 * Only the default profile files are read (application.properties, application.yml/yaml).
 * Profile files are listed so the report can say they were not applied.
 */
public final class SpringProps {

    public final Map<String, Map<String, String>> byModule = new TreeMap<>();
    public final Map<String, Map<String, String>> messagesByModule = new TreeMap<>();
    public final List<String> profileFiles = new ArrayList<>();

    public static SpringProps load(Path root) throws IOException {
        SpringProps sp = new SpringProps();
        for (Path res : Sources.findDirs(root, "src/main/resources")) {
            String rel = Sources.rel(root, res);
            String module = rel.equals("src/main/resources") ? "" : rel.substring(0, rel.length() - "/src/main/resources".length());
            Map<String, String> props = sp.byModule.computeIfAbsent(module, k -> new TreeMap<>());
            Map<String, String> msgs = sp.messagesByModule.computeIfAbsent(module, k -> new TreeMap<>());
            for (Path mf : List.of(res.resolve("ValidationMessages.properties"), res.resolve("messages.properties"),
                    res.resolve("messages/messages.properties"), res.resolve("i18n/messages.properties"))) {
                if (!Files.isRegularFile(mf)) continue;
                Properties p = new Properties();
                try (InputStream in = Files.newInputStream(mf)) {
                    p.load(new java.io.InputStreamReader(in, java.nio.charset.StandardCharsets.UTF_8));
                }
                for (String k : p.stringPropertyNames()) msgs.putIfAbsent(k, p.getProperty(k));
            }
            List<Path> files;
            try (Stream<Path> w = Files.list(res)) {
                files = w.sorted().toList();
            }
            for (Path f : files) {
                String n = f.getFileName().toString();
                if (n.equals("application.properties")) {
                    Properties p = new Properties();
                    try (InputStream in = Files.newInputStream(f)) {
                        p.load(in);
                    }
                    for (String k : p.stringPropertyNames()) props.put(k, p.getProperty(k).trim());
                } else if (n.equals("application.yml") || n.equals("application.yaml")) {
                    try {
                        Yaml y = new Yaml(new SafeConstructor(new LoaderOptions()));
                        for (Object doc : y.loadAll(Files.readString(f))) {
                            if (doc instanceof Map<?, ?> m) {
                                // a document with spring.config.activate.on-profile is a profile document
                                Map<String, String> flat = new TreeMap<>();
                                flatten("", m, flat);
                                if (flat.containsKey("spring.config.activate.on-profile") || flat.containsKey("spring.profiles")) {
                                    sp.profileFiles.add(Sources.rel(root, f) + " (profile document)");
                                    continue;
                                }
                                props.putAll(flat);
                            }
                        }
                    } catch (Exception e) {
                        sp.profileFiles.add(Sources.rel(root, f) + " (unreadable: " + e.getClass().getSimpleName() + ")");
                    }
                } else if (n.startsWith("application-") && (n.endsWith(".properties") || n.endsWith(".yml") || n.endsWith(".yaml"))) {
                    sp.profileFiles.add(Sources.rel(root, f));
                }
            }
        }
        return sp;
    }

    @SuppressWarnings("unchecked")
    private static void flatten(String prefix, Map<?, ?> m, Map<String, String> out) {
        for (Map.Entry<?, ?> e : m.entrySet()) {
            String k = prefix.isEmpty() ? String.valueOf(e.getKey()) : prefix + "." + e.getKey();
            Object v = e.getValue();
            if (v instanceof Map<?, ?> mm) flatten(k, mm, out);
            else if (v instanceof List<?> l) out.put(k, String.join(",", l.stream().map(String::valueOf).toList()));
            else out.put(k, String.valueOf(v));
        }
    }

    /** Value for a module, falling back to the root module. Relaxed binding: dashes and case ignored. */
    public String get(String module, String key) {
        String v = lookup(byModule.get(module), key);
        if (v == null && !module.isEmpty()) v = lookup(byModule.get(""), key);
        return v;
    }

    private static String lookup(Map<String, String> m, String key) {
        if (m == null) return null;
        String want = norm(key);
        for (Map.Entry<String, String> e : m.entrySet()) if (norm(e.getKey()).equals(want)) return e.getValue();
        return null;
    }

    private static String norm(String k) {
        return k.replace("-", "").replace("_", "").toLowerCase(Locale.ROOT);
    }

    /** Message text for a key from ValidationMessages.properties / messages.properties (default locale file). */
    public String message(String module, String key) {
        Map<String, String> m = messagesByModule.get(module);
        String v = m == null ? null : m.get(key);
        if (v == null && !module.isEmpty()) {
            Map<String, String> r = messagesByModule.get("");
            v = r == null ? null : r.get(key);
        }
        return v;
    }

    public boolean isTrue(String module, String key) {
        String v = get(module, key);
        return v != null && (v.equalsIgnoreCase("true") || v.equalsIgnoreCase("always"));
    }

    /** Context path prefix that clients put in front of controller paths ("" when none). */
    public String contextPath(String module) {
        String cp = get(module, "server.servlet.context-path");
        if (cp == null) cp = get(module, "spring.webflux.base-path");
        String sp = get(module, "spring.mvc.servlet.path");
        String out = (cp == null ? "" : cp) + (sp == null || sp.equals("/") ? "" : sp);
        out = out.replaceAll("/+$", "");
        return out.isEmpty() || out.startsWith("/") ? out : "/" + out;
    }
}
