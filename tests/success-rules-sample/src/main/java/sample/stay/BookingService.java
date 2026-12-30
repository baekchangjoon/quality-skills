package sample.stay;

import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class BookingService {

    private final BookingRepository bookings;

    public BookingService(BookingRepository bookings) {
        this.bookings = bookings;
    }

    public BookingResponse create(BookingRequest req) {
        if (req.nights() < 1) {
            throw new IllegalArgumentException("nights must be 1 or more");
        }
        Booking saved = bookings.save(new Booking(req.points() == null ? 0 : req.points(), req.nights()));
        return BookingResponse.from(saved);
    }

    public BookingResponse change(long id, BookingRequest req) {
        Booking booking = bookings.findById(id).orElseThrow();
        if (req.status() != null) {
            booking.setStatus(req.status());
        }
        return BookingResponse.from(bookings.save(booking));
    }

    public List<BookingResponse> list(Integer minNights) {
        return bookings.findAll().stream()
                .filter(b -> minNights == null || b.getNights() >= minNights)
                .map(BookingResponse::from)
                .toList();
    }

    public ImportResponse importAll(List<BookingRequest> all) {
        int created = 0;
        for (BookingRequest one : all) {
            if (one.nights() == null || one.nights() < 1) {
                continue;
            }
            bookings.save(new Booking(0, one.nights()));
            created++;
        }
        return new ImportResponse(created);
    }

    public void confirm(long id) {
        Booking booking = bookings.findById(id).orElseThrow();
        if ("CANCELLED".equals(booking.getStatus())) {
            return;
        }
        booking.setStatus("CONFIRMED");
        bookings.save(booking);
    }

    public Booking firstLong() {
        for (Booking b : bookings.findAll()) {
            if (b.getNights() > 30) {
                return b;
            }
        }
        return null;
    }
}
