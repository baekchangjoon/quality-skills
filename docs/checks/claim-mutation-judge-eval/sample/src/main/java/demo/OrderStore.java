package demo;

import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/** In-memory storage. Empty again after a restart. */
class OrderStore {

    private final Map<Integer, Order> orders = new ConcurrentHashMap<>();
    private final AtomicInteger sequence = new AtomicInteger();

    int nextId() {
        return sequence.incrementAndGet();
    }

    void save(Order order) {
        orders.put(order.id(), order);
    }

    Optional<Order> find(int id) {
        return Optional.ofNullable(orders.get(id));
    }

    void delete(int id) {
        orders.remove(id);
    }
}
