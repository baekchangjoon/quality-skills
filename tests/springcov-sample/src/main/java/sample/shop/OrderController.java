package sample.shop;

import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService service;

    public OrderController(OrderService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public OrderResponse create(@Valid @RequestBody CreateOrderRequest req) {
        if (req.quantity() > 100) {
            throw new OrderRejectedException("QTY_LIMIT", "quantity over 100");
        }
        if (req.coupon() != null && !req.coupon().startsWith("C")) {
            throw new OrderRejectedException("BAD_COUPON", "coupon is not valid");
        }
        return service.create(req);
    }

    @GetMapping("/{id}")
    public OrderResponse get(@PathVariable long id) {
        return service.find(id);
    }

    @PutMapping("/{id}/cancel")
    public ResponseEntity<?> cancel(@PathVariable long id, @RequestParam(defaultValue = "false") boolean confirm) {
        if (!confirm) {
            return ResponseEntity.badRequest().body(Map.of("error", "confirm=true is required"));
        }
        return ResponseEntity.ok(service.cancel(id));
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<Void> delete(@PathVariable long id) {
        if (service.isShipped(id)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "shipped orders cannot be deleted");
        }
        service.delete(id);
        return ResponseEntity.noContent().build();
    }
}
