package sample.stay.booking;

import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
public class BookingController {
    private final BookingService service;
    private final GuestRepository guests;

    public BookingController(BookingService service, GuestRepository guests) {
        this.service = service;
        this.guests = guests;
    }

    @PostMapping("/bookings")
    @ResponseStatus(HttpStatus.CREATED)
    public Booking create(@RequestBody BookingRequest request) {
        return service.create(request);
    }

    @DeleteMapping("/bookings/{id}")
    public void cancel(@PathVariable long id, @RequestParam(defaultValue = "") String reason) {
        service.cancel(id, reason);
    }

    @PostMapping("/guests")
    @ResponseStatus(HttpStatus.CREATED)
    public Guest register(@Valid @RequestBody Guest guest) {
        return guests.save(guest);
    }
}
