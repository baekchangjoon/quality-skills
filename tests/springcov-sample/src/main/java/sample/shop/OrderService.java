package sample.shop;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class OrderService {

    private final OrderRepository orders;

    public OrderService(OrderRepository orders) {
        this.orders = orders;
    }

    public OrderResponse create(CreateOrderRequest req) {
        Order saved = orders.save(new Order(req.sku(), req.quantity()));
        return toResponse(saved);
    }

    public OrderResponse find(long id) {
        Order order = orders.findById(id)
                .orElseThrow(() -> new OrderNotFoundException(id));
        return toResponse(order);
    }

    @Transactional
    public OrderResponse cancel(long id) {
        Order order = orders.findById(id)
                .orElseThrow(() -> new OrderNotFoundException(id));
        order.setStatus("CANCELLED");
        return toResponse(order);
    }

    public boolean isShipped(long id) {
        return orders.findById(id).map(o -> "SHIPPED".equals(o.getStatus())).orElse(false);
    }

    public void delete(long id) {
        orders.deleteById(id);
    }

    private OrderResponse toResponse(Order o) {
        return new OrderResponse(o.getId(), o.getSku(), o.getQuantity(), o.getStatus());
    }
}
