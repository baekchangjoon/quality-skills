package sample.stay.booking;

import org.springframework.stereotype.Service;

@Service
public class BookingService {
    private final BookingRepository bookings;
    private final GuestRepository guests;

    public BookingService(BookingRepository bookings, GuestRepository guests) {
        this.bookings = bookings;
        this.guests = guests;
    }

    public Booking create(BookingRequest request) {
        if (request.nights() < 1 || request.nights() > 30) {
            throw new BookingRejectedException("nights must be 1 to 30");
        }
        Guest guest = guests.findById(request.guestId())
                .orElseThrow(() -> new NotFoundException("guest not found"));
        if ("VIP".equals(request.tier()) && guest.getPoints() < 500) {
            throw new BookingRejectedException("VIP needs 500 points");
        }
        if (bookings.countByStatus("NEW") >= 100) {
            throw new BookingRejectedException("house is full");
        }
        return bookings.save(new Booking(request.nights()));
    }

    public void cancel(long id) {
        Booking booking = bookings.findById(id)
                .orElseThrow(() -> new NotFoundException("booking not found"));
        boolean left = "LEFT".equals(booking.getStatus());
        if (left) {
            throw new BookingRejectedException("guest has already left");
        }
        booking.setStatus("CANCELLED");
        bookings.save(booking);
    }

    public void cancel(long id, String reason) {
        if (reason.isBlank()) {
            throw new BookingRejectedException("reason is required");
        }
        cancel(id);
    }
}
