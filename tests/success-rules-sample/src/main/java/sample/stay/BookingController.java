package sample.stay;

import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/bookings")
public class BookingController {

    private final BookingService service;

    public BookingController(BookingService service) {
        this.service = service;
    }

    @PostMapping
    public BookingResponse create(@RequestBody BookingRequest req) {
        return service.create(req);
    }

    @PatchMapping("/{id}")
    public BookingResponse change(@PathVariable long id, @RequestBody BookingRequest req) {
        return service.change(id, req);
    }

    @GetMapping
    public List<BookingResponse> list(@RequestParam(required = false) Integer minNights) {
        return service.list(minNights);
    }

    @PostMapping("/import")
    public ImportResponse importAll(@RequestBody List<BookingRequest> all) {
        return service.importAll(all);
    }

    @PostMapping("/{id}/confirm")
    public void confirm(@PathVariable long id) {
        service.confirm(id);
    }

    @GetMapping("/longest")
    public BookingResponse longest() {
        return BookingResponse.from(service.firstLong());
    }

    @GetMapping("/season")
    public String season(@RequestParam int month) {
        if (month == 7 || month == 8) {
            return "peak";
        }
        return "normal";
    }
}
