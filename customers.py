"""Servicio de clientes y consulta individual desde ventas."""

import re

from common import Problem, name, number, run

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL
);
"""


def handle(db, method, path, data, key):
    if method == "GET" and path == "/customers":
        rows = db.execute("SELECT id, name FROM customers ORDER BY id DESC")
        return 200, [dict(row) for row in rows]

    if method == "GET" and re.fullmatch(r"/customers/[1-9][0-9]{0,15}", path):
        customer = number(int(path.rsplit("/", 1)[1]), "El identificador del cliente")
        row = db.execute("SELECT id, name FROM customers WHERE id=?", (customer,)).fetchone()
        if row is None:
            raise Problem(404, "Cliente inexistente.")
        return 200, dict(row)

    if method == "POST" and path == "/customers":
        if not isinstance(data, dict) or data.keys() != {"name"}:
            raise Problem(400, "Revisa los campos enviados.")
        result = db.execute("INSERT INTO customers(name) VALUES (?)", (name(data["name"]),))
        return 201, {"id": result.lastrowid}

    raise Problem(404, "Recurso inexistente.")


if __name__ == "__main__":
    run("customers", SCHEMA, handle)
