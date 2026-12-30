package sample.stay;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.Id;

/** The constructor takes its arguments in another order than the fields: only its body says which goes where. */
@Entity
public class Booking {

    @Id
    @GeneratedValue
    private Long id;
    private int nights;
    private int points;
    private String status = "PENDING";
    private String memo;

    protected Booking() {
    }

    public Booking(int givenPoints, int givenNights) {
        this.nights = givenNights;
        this.points = givenPoints;
    }

    public Long getId() {
        return id;
    }

    public int getNights() {
        return nights;
    }

    public int getPoints() {
        return points;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public String getMemo() {
        if (memo == null) {
            memo = new String();
        }
        return memo;
    }
}
