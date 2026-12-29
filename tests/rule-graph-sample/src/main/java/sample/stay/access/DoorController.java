package sample.stay.access;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/** Touches no entity: its rule goes to the package. */
@RestController
public class DoorController {
    @GetMapping("/api/doors/{code}")
    public String open(@PathVariable String code) {
        if (code.length() != 4) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "code has 4 digits");
        }
        return "open";
    }
}
