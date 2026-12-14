"""Inventario y descuentos idempotentes solicitados por ventas."""

import json

from common import Problem, name, number, run

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    stock INTEGER NOT NULL CHECK (stock >= 0)
);
CREATE TABLE IF NOT EXISTS deductions (
    key TEXT PRIMARY KEY NOT NULL, product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status INTEGER NOT NULL, response TEXT NOT NULL
);
"""


def deduct(db, data):
    if not isinstance(data, dict) or data.keys() != {"key", "product_id", "quantity"}:
        raise Problem(400, "Revisa los campos enviados.")
    key = data["key"]
    if not isinstance(key, str) or not 1 <= len(key) <= 256 or not key.strip() or not key.isprintable():
        raise Problem(400, "Clave de operación incorrecta.")
    product = number(data["product_id"], "El identificador del producto")
    quantity = number(data["quantity"], "La cantidad", high=1_000_000)

    # Serializar la consulta de la clave, el descuento y el registro del resultado.
    db.execute("BEGIN IMMEDIATE")
    prior = db.execute("SELECT * FROM deductions WHERE key=?", (key,)).fetchone()
    if prior:
        if (prior["product_id"], prior["quantity"]) != (product, quantity):
            raise Problem(409, "La clave ya pertenece a otra operación.")
        status, result = prior["status"], json.loads(prior["response"])
    else:
        row = db.execute("SELECT name, price, stock FROM products WHERE id=?", (product,)).fetchone()
        if row is None:
            status, result = 404, {"error": "Producto inexistente."}
        elif row["stock"] < quantity:
            status, result = 409, {"error": f"Stock insuficiente. Quedan {row['stock']} unidades."}
        else:
            db.execute("UPDATE products SET stock=stock-? WHERE id=?", (quantity, product))
            status, result = 200, {"name": row["name"], "price": row["price"]}
        db.execute("INSERT INTO deductions(key,product_id,quantity,status,response) VALUES (?,?,?,?,?)",
                   (key, product, quantity, status, json.dumps(result)))
    if status != 200:
        # Conservar también el rechazo antes de que el manejador revierta la excepción.
        db.commit()
        raise Problem(status, result["error"])
    return status, result


def handle(db, method, path, data, key):
    if method == "GET" and path == "/products":
        rows = db.execute("SELECT id, name, price, stock FROM products ORDER BY id DESC")
        return 200, [dict(row) for row in rows]

    if method == "POST" and path == "/products":
        if not isinstance(data, dict) or data.keys() != {"name", "price", "stock"}:
            raise Problem(400, "Revisa los campos enviados.")
        price = number(data["price"], "El precio", high=9_000_000_000)
        stock = number(data["stock"], "El stock", low=0, high=1_000_000)
        result = db.execute("INSERT INTO products(name,price,stock) VALUES (?,?,?)",
                            (name(data["name"]), price, stock))
        return 201, {"id": result.lastrowid}

    if method == "POST" and path == "/deductions":
        return deduct(db, data)

    raise Problem(404, "Recurso inexistente.")


if __name__ == "__main__":
    run("inventory", SCHEMA, handle)
