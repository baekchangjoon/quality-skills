package demo;

/** One order. Stored values change only through OrderStore.save. */
record Order(int id, String item, int quantity, String grade, int points, String note, String status) {

    Order withNote(String value) {
        return new Order(id, item, quantity, grade, points, value, status);
    }

    Order withStatus(String value) {
        return new Order(id, item, quantity, grade, points, note, value);
    }

    String toJson() {
        return String.format(
            "{\"id\":%d,\"item\":\"%s\",\"quantity\":%d,\"grade\":\"%s\",\"points\":%d,\"note\":\"%s\",\"status\":\"%s\"}",
            id, item, quantity, grade, points, note, status);
    }
}
