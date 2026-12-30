package sample.stay;

public record BookingResponse(Long id, int nights, int points, String status, boolean longStay) {

    static BookingResponse from(Booking b) {
        return new BookingResponse(b.getId(), b.getNights(), b.getPoints(), b.getStatus(), b.getNights() >= 7);
    }
}
