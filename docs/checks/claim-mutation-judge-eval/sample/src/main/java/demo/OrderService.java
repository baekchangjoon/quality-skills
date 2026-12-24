package demo;

/** Order rules. A broken rule answers 422 with no reason in the body. */
class OrderService {

    private final OrderStore store;

    OrderService(OrderStore store) {
        this.store = store;
    }

    Order create(String item, int quantity, String grade, int points) {
        if (item.isBlank()) {
            throw new RuleViolation();
        }
        if (quantity < 1) {
            throw new RuleViolation();
        }
        if (quantity > 100) {
            throw new RuleViolation();
        }
        if (grade.equals("VIP") && points < 500) {
            throw new RuleViolation();
        }
        if (grade.equals("VIP") && quantity > 500) {
            throw new RuleViolation();
        }
        Order order = new Order(store.nextId(), item, quantity, grade, points, "", "OPEN");
        store.save(order);
        return order;
    }

    Order get(int id) {
        return store.find(id).orElseThrow(NotFound::new);
    }

    Order changeNote(int id, String note) {
        Order changed = get(id).withNote(note);
        store.save(changed);
        return changed;
    }

    Order cancel(int id) {
        Order cancelled = get(id).withStatus("CANCELLED");
        store.save(cancelled);
        return cancelled;
    }

    void delete(int id) {
        get(id);
        store.delete(id);
    }

    static class RuleViolation extends RuntimeException {
    }

    static class NotFound extends RuntimeException {
    }
}
