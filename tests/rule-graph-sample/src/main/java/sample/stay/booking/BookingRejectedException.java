package sample.stay.booking;

public class BookingRejectedException extends RuntimeException {
    public BookingRejectedException(String message) {
        super(message);
    }
}
