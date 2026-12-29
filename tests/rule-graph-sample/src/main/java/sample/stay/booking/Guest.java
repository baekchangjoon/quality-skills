package sample.stay.booking;

import jakarta.persistence.Entity;
import sample.stay.model.Contact;

@Entity
public class Guest extends Contact {
    private int points;

    public int getPoints() {
        return points;
    }
}
