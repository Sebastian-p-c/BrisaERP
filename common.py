"""Transporte HTTP local compartido. Cada dominio abre únicamente su propia base."""
import os
import signal
import sys
import threading
import time
from http.client import HTTPConnection, HTTPException
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ASSETS = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css"}

DATA = Path(os.environ.get("BRISA_DATA", ROOT / "data"))
CONTAINER = os.environ.get("BRISA_CONTAINER") == "1"
SERVICES = ("gateway", "customers", "inventory", "sales")


def port(service):
    return int(os.environ.get("BRISA_PORT", 8765)) + SERVICES.index(service)


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def number(value, label, low=1, high=2**53 - 1):
    if type(value) is not int or not low <= value <= high:
        raise Problem(400, f"{label} debe ser un entero entre {low} y {high}.")
    return value



def name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120 or not value.strip().isprintable():
        raise Problem(400, "El nombre debe tener entre 1 y 120 caracteres visibles.")
    return value.strip()


def call(service, path, data=None, key=None):
    conn = HTTPConnection(service if CONTAINER else "127.0.0.1", port(service), timeout=8 if service == "sales" else 3)
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Idempotency-Key"] = key
    try:
        if data is None:
            conn.request("GET", path, headers=headers)
        else:
            conn.request("POST", path, json.dumps(data), headers)
        response = conn.getresponse()
        result = json.loads(response.read())
        if response.status >= 400:
            raise Problem(response.status, result["error"])
        return result
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        raise Problem(503, f"Servicio {service} no disponible.") from None
    finally:
        conn.close()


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
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if CONTAINER and self.server.service != "gateway":
            allowed.add(f"{self.server.service}:{port}")
        if host not in allowed or (
            self.headers.get("Origin", f"http://{host}") != f"http://{host}"
        ):
            raise Problem(403, "Origen no permitido.")
        path = urlsplit(self.path).path

        if self.command == "GET" and path == "/health":
            return self.reply(200, {"service": self.server.service})
        if self.server.service == "gateway" and self.command == "GET":
            asset = "index.html" if path == "/" else path[1:]
            if path.startswith("/") and asset in ASSETS:
                return self.reply(200, (ROOT / asset).read_bytes(), ASSETS[asset])
        data = self.read_data() if self.command == "POST" else None
        if self.command == "POST" and not isinstance(data, dict):
            raise Problem(400, "Se requiere un objeto JSON.")
        args = (self.command, path, data, self.headers.get("Idempotency-Key"))
        if self.server.database is None:
            result = self.server.dispatch(None, *args)
        else:
            with closing(sqlite3.connect(self.server.database)) as db, db:
                db.row_factory = sqlite3.Row
                result = self.server.dispatch(db, *args)
        self.reply(*result)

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



def retry_loop(database, recover):
    while True:
        time.sleep(3)
        try:
            with closing(sqlite3.connect(database)) as db, db:
                db.row_factory = sqlite3.Row
                recover(db)
        except (Problem, sqlite3.Error) as error:
            print("Recuperación aplazada:", type(error).__name__, flush=True)


def run(service, schema, handle, recover=None):
    if CONTAINER:
        # Python runs as PID 1. Handle the stop signal explicitly.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    bind = "0.0.0.0" if CONTAINER else "127.0.0.1"
    with ThreadingHTTPServer((bind, port(service)), Handler) as server:
        server.service = service
        server.dispatch = handle
        server.database = None
        if schema:
            DATA.mkdir(parents=True, exist_ok=True)
            server.database = DATA / (service + ".db")
            with closing(sqlite3.connect(server.database)) as db:
                db.executescript(schema)
            if recover:
                threading.Thread(target=retry_loop, args=(server.database, recover), daemon=True).start()
        print(f"{service} http://{bind}:{port(service)}", flush=True)
        server.serve_forever()
