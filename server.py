"""BrisaERP para uso local. Ejecutar con python3 server.py."""

import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ASSETS = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    stock INTEGER NOT NULL CHECK (stock >= 0)
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers,
    product_id INTEGER NOT NULL REFERENCES products,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    total INTEGER NOT NULL CHECK (total > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
"""
FIELDS = {
    "/api/customers": {"name"},
    "/api/products": {"name", "price", "stock"},
    "/api/sales": {"customer_id", "product_id", "quantity"},
}


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def state(db):
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    queries = {
        "customers": "SELECT id, name FROM customers ORDER BY id DESC",
        "products": "SELECT id, name, price, stock FROM products ORDER BY id DESC",
        "sales": """SELECT s.id, s.customer_id, s.product_id, c.name AS customer, p.name AS product,
                           s.quantity, s.total, s.created_at
                    FROM sales s JOIN customers c ON c.id=s.customer_id
                    JOIN products p ON p.id=s.product_id ORDER BY s.id DESC""",
    }
    return {key: [dict(row) for row in db.execute(sql)] for key, sql in queries.items()}


def number(value, label, low=1, high=2**53 - 1):
    if type(value) is not int or not low <= value <= high:
        raise Problem(400, f"{label} debe ser un entero entre {low} y {high}.")
    return value


def create(db, path, data):
    if not isinstance(data, dict) or data.keys() != FIELDS[path]:
        raise Problem(400, "Revisa los campos enviados.")
    if "name" in data:
        name = data["name"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or not name.strip().isprintable():
            raise Problem(400, "El nombre debe tener entre 1 y 120 caracteres visibles.")
        name = name.strip()
        if path == "/api/customers":
            return db.execute("INSERT INTO customers(name) VALUES (?)", (name,)).lastrowid
        price = number(data["price"], "El precio", high=9_000_000_000)
        stock = number(data["stock"], "El stock", low=0, high=1_000_000)
        return db.execute("INSERT INTO products(name,price,stock) VALUES (?,?,?)",
                          (name, price, stock)).lastrowid

    customer = number(data["customer_id"], "El identificador del cliente")
    product = number(data["product_id"], "El identificador del producto")
    quantity = number(data["quantity"], "La cantidad", high=1_000_000)
    # Reservar el turno de escritura antes de comprobar existencias y precio.
    db.execute("BEGIN IMMEDIATE")
    if not db.execute("SELECT 1 FROM customers WHERE id=?", (customer,)).fetchone():
        raise Problem(404, "Cliente inexistente.")
    row = db.execute("SELECT price,stock FROM products WHERE id=?", (product,)).fetchone()
    if not row:
        raise Problem(404, "Producto inexistente.")
    price, stock = row
    if stock < quantity:
        raise Problem(409, f"Stock insuficiente. Quedan {stock} unidades.")
    db.execute("UPDATE products SET stock=stock-? WHERE id=?", (quantity, product))
    return db.execute("INSERT INTO sales(customer_id,product_id,quantity,total) VALUES (?,?,?,?)",
                      (customer, product, quantity, price * quantity)).lastrowid


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, status, value, mime="application/json"):
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def read_data(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Se requiere JSON.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise Problem(400, "Tamaño de solicitud incorrecto.")
            return json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, RecursionError):
            raise Problem(400, "JSON inválido.") from None

    def handle_request(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (
            self.headers.get("Origin", f"http://{host}") != f"http://{host}"
        ):
            raise Problem(403, "Origen no permitido.")
        path = urlsplit(self.path).path
        if self.command == "GET":
            asset = "index.html" if path == "/" else path[1:]
            if path.startswith("/") and asset in ASSETS:
                return self.reply(200, (ROOT / asset).read_bytes(), ASSETS[asset])
            if path != "/api/state":
                raise Problem(404, "Recurso inexistente.")
        else:
            if path not in FIELDS:
                raise Problem(404, "Recurso inexistente.")
            data = self.read_data()

        with closing(sqlite3.connect(self.server.database)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            if self.command == "GET":
                result = state(db)
            else:
                result = {"id": create(db, path, data)}
        self.reply(200 if self.command == "GET" else 201, result)

    def do_GET(self):
        try:
            self.handle_request()
        except Problem as exc:
            self.reply(exc.status, {"error": str(exc)})
        except ValueError:
            self.reply(400, {"error": "Solicitud inválida."})
        except FileNotFoundError:
            self.reply(404, {"error": "Archivo inexistente."})
        except sqlite3.Error as exc:
            self.log_error("SQLite %s", getattr(exc, "sqlite_errorname", type(exc).__name__))
            self.reply(503, {"error": "No se pudo completar la operación en la base de datos."})

    do_POST = do_GET


def make_server(database=ROOT / "brisa.db", port=8765):
    with closing(sqlite3.connect(database)) as db:
        db.executescript(SCHEMA)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.database = database
    return server


if __name__ == "__main__":
    with make_server() as server:
        print("BrisaERP en http://127.0.0.1:8765")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
