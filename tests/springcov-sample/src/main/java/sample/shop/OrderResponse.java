package sample.shop;

public record OrderResponse(Long id, String sku, int quantity, String status) {
}
