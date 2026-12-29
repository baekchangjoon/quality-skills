package sample.stay.booking;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;

/** No rule is about this entity: the report must say so. */
@Entity
public class Room {
    @Id
    private Long id;
}
