#!/usr/bin/env python3
"""Writes small services with one very large method, for the success-rule self-tests. Usage: make_large_service.py OUT_DIR

flat: 1000 ifs in a row. nested: 1000 ifs inside each other. concat: a string of 3000 parts, 60 of them conditional."""
import os
import sys

VARIABLES = 20


def flat(count):
    return "\n".join(f"if (q > {i}) {{ v{i % VARIABLES} += v{(i * 7 + 3) % VARIABLES} + {i}; }}" for i in range(count))


def nested(count):
    return "".join(f"if (q > {i}) {{ v{i % VARIABLES} += v{(i * 7 + 3) % VARIABLES};\n" for i in range(count)) + "}" * count


def concat(count):
    parts = " + ".join(f'(q > {i} ? "a" : "b")' if i % 50 == 0 else f'"s{i}"' for i in range(count))
    return f"String text = {parts};\nv0 = text.length();"


def write(folder, body):
    source = os.path.join(folder, "src", "main", "java", "large")
    os.makedirs(source)
    files = {
        "Total.java": "package large; import jakarta.persistence.*; @Entity public class Total { @Id Integer id; int sum; "
                      "public int getSum() { return sum; } public void setSum(int sum) { this.sum = sum; } }",
        "TotalRepository.java": "package large; public interface TotalRepository extends "
                                "org.springframework.data.jpa.repository.JpaRepository<Total, Integer> { }",
        "BigController.java": "package large; import org.springframework.web.bind.annotation.*; @RestController public class BigController { "
                              "private final BigService service; public BigController(BigService service) { this.service = service; } "
                              '@PostMapping("/run") public Total run(@RequestParam int q) { return service.run(q); } }',
        "BigService.java": "package large; public class BigService { private final TotalRepository totals; "
                           "public BigService(TotalRepository totals) { this.totals = totals; }\n"
                           "public Total run(int q) { Total total = new Total();\n"
                           + "\n".join(f"int v{i} = q;" for i in range(VARIABLES)) + "\n" + body
                           + "\ntotal.setSum(" + " + ".join(f"v{i}" for i in range(VARIABLES)) + ");\nreturn totals.save(total); } }\n",
    }
    for name, text in files.items():
        with open(os.path.join(source, name), "w", encoding="utf-8") as handle:
            handle.write(text)


out = sys.argv[1]
write(os.path.join(out, "flat"), flat(1000))
write(os.path.join(out, "nested"), nested(1000))
write(os.path.join(out, "concat"), concat(3000))
