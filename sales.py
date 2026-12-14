"""Ventas con registro durable antes de solicitar el descuento de existencias."""

import re
import threading
from uuid import uuid4

from common import Problem, call, number, run

SCHEMA = """
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    total INTEGER CHECK (total > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    customer TEXT NOT NULL,
    product TEXT,
    key TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'confirmed', 'rejected')),
    error_status INTEGER,
    error TEXT,
    CHECK (status != 'confirmed' OR (total IS NOT NULL AND product IS NOT NULL)),
    CHECK (status != 'rejected' OR (error_status IS NOT NULL AND error IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS sales_pending ON sales(id) WHERE status='pending';
"""
FIELDS = ("customer_id", "product_id", "quantity")
# Evitar que el recuperador y el POST local tramiten la misma clave a la vez.
LOCKS = [threading.Lock() for _ in range(64)]


def find(db, key):
    return db.execute("SELECT * FROM sales WHERE key=?", (key,)).fetchone()


def settle(db, key):
    with LOCKS[hash(key) % len(LOCKS)]:
        sale = find(db, key)
        if sale["status"] == "rejected":
            raise Problem(sale["error_status"], sale["error"])
        if sale["status"] == "pending":
            request = {k: sale[k] for k in ("key", "product_id", "quantity")}
            try:
                product = call("inventory", "/deductions", request)
            except Problem as exc:
                if exc.status in (404, 409):
                    db.execute("""UPDATE sales SET status='rejected', error_status=?, error=?
                                  WHERE key=? AND status='pending'""", (exc.status, str(exc), key))
                    db.commit()
                    raise
                # El descuento puede haberse aplicado aunque se haya perdido la respuesta.
                raise Problem(503, "Venta pendiente. Reintenta con la misma clave.") from exc

            if (not isinstance(product, dict) or not isinstance(product.get("name"), str)
                    or type(product.get("price")) is not int or not 1 <= product["price"] <= 9_000_000_000):
                raise Problem(503, "Respuesta de inventario inválida. Venta pendiente.")
            total = product["price"] * sale["quantity"]
            db.execute("""UPDATE sales SET status='confirmed', product=?, total=?
                          WHERE key=? AND status='pending'""", (product["name"], total, key))
            db.commit()
        return 201, {"id": sale["id"]}


def recover(db):
    keys = db.execute("SELECT key FROM sales WHERE status='pending' ORDER BY id").fetchall()
    for row in keys:
        try:
            settle(db, row["key"])
        except Problem:
            # Un rechazo ya está guardado. Un fallo transitorio deja la venta pendiente.
            continue


def handle(db, method, path, data, key):
    if path != "/sales" or method not in ("GET", "POST"):
        raise Problem(404, "Recurso inexistente.")
    if method == "GET":
        rows = db.execute("""SELECT id, customer_id, product_id, customer, product,
                                    quantity, total, created_at
                             FROM sales WHERE status='confirmed' ORDER BY id DESC""")
        return 200, [dict(row) for row in rows]

    if not isinstance(data, dict) or data.keys() != set(FIELDS):
        raise Problem(400, "Revisa los campos enviados.")
    customer_id = number(data["customer_id"], "El identificador del cliente")
    product_id = number(data["product_id"], "El identificador del producto")
    quantity = number(data["quantity"], "La cantidad", high=1_000_000)
    if key is None:
        key = uuid4().hex
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
        raise Problem(400, "Clave de idempotencia inválida.")
    sale = find(db, key)
    if sale is None:
        customer = call("customers", f"/customers/{customer_id}")
        if not isinstance(customer, dict) or customer.get("id") != customer_id or not isinstance(customer.get("name"), str):
            raise Problem(503, "Respuesta de clientes inválida.")
        db.execute("""INSERT INTO sales(customer_id, product_id, quantity, customer, key)
                      VALUES (?, ?, ?, ?, ?) ON CONFLICT(key) DO NOTHING""",
                   (customer_id, product_id, quantity, customer["name"], key))
        db.commit()
        sale = find(db, key)
    if any(data[field] != sale[field] for field in FIELDS):
        raise Problem(409, "La clave ya corresponde a otra venta.")
    return settle(db, key)


if __name__ == "__main__":
    run("sales", SCHEMA, handle, recover)
