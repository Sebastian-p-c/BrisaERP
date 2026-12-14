import json
import os
import random
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVICES = ("gateway", "customers", "inventory", "sales")


def available_base():
    for _ in range(50):
        base = random.randint(12000, 30000)
        with ExitStack() as stack:
            try:
                for offset in range(len(SERVICES)):
                    sock = stack.enter_context(socket.socket())
                    sock.bind(("127.0.0.1", base + offset))
            except OSError:
                continue
            return base
    raise RuntimeError("No hay cuatro puertos locales disponibles.")


class ApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "sales.db"
        self.base = available_base()
        self.processes = {}
        for service in SERVICES:
            self.start(service)
        self.sale = dict(customer_id=1, product_id=1, quantity=2)

    def start(self, service):
        env = dict(os.environ, BRISA_DATA=str(self.db.parent), BRISA_PORT=str(self.base))
        proc = subprocess.Popen(
            [sys.executable, "-B", str(ROOT / f"{service}.py")],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.processes[service] = proc
        self.addCleanup(self.stop, service)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                if self.request("/health", service=service) == (200, {"service": service}):
                    return
            except OSError:
                pass
            time.sleep(0.03)
        self.fail(f"No arrancó {service}, código {proc.poll()}.")

    def stop(self, service):
        proc = self.processes.pop(service, None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def request(self, path, data=None, *, service="gateway", **headers):
        conn = HTTPConnection("127.0.0.1", self.base + SERVICES.index(service), timeout=10)
        try:
            headers.setdefault("Content-Type", "application/json")
            if data is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, json.dumps(data), headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def populate(self):
        self.assertEqual(self.request("/api/customers", {"name": "Ana"}), (201, {"id": 1}))
        product = dict(name="Café", price=1250, stock=3)
        self.assertEqual(self.request("/api/products", product), (201, {"id": 1}))

    def test_competing_sales(self):
        self.populate()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.request("/api/sales", self.sale), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [201, 409])
        status, state = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["products"][0]["stock"], 1)
        sale, = state["sales"]
        self.assertEqual((sale["customer"], sale["product"], sale["total"]), ("Ana", "Café", 2500))
        self.assertEqual((sale["customer_id"], sale["product_id"]), (1, 1))

    def test_rollback(self):
        self.populate()
        db = sqlite3.connect(self.db)
        self.addCleanup(db.close)
        db.execute("""CREATE TRIGGER fail BEFORE INSERT ON sales
                      BEGIN SELECT RAISE(ABORT, 'fail'); END""")
        self.assertEqual(self.request("/api/sales", self.sale)[0], 503)
        state = self.request("/api/state")[1]
        self.assertEqual(state["products"][0]["stock"], 3)
        self.assertEqual(state["sales"], [])

    def test_concurrent_same_key(self):
        self.populate()
        headers = {"Idempotency-Key": "sale-1"}
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.request("/api/sales", self.sale, **headers), range(4)))
        self.assertEqual(results, [(201, {"id": 1})] * 4)
        changed = dict(self.sale, quantity=1)
        self.assertEqual(self.request("/api/sales", changed, **headers)[0], 409)
        self.assert_one_sale()

    def assert_one_sale(self):
        status, state = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(len(state["sales"]), 1)
        self.assertEqual(state["sales"][0]["total"], 2500)
        self.assertEqual(state["products"][0]["stock"], 1)

    def test_recovery_after_deduction(self):
        self.populate()
        db = sqlite3.connect(self.db)
        self.addCleanup(db.close)
        db.execute("""CREATE TRIGGER fail BEFORE UPDATE ON sales WHEN NEW.status='confirmed'
                      BEGIN SELECT RAISE(ABORT, 'fail'); END""")
        headers = {"Idempotency-Key": "restart"}
        self.assertEqual(self.request("/api/sales", self.sale, **headers)[0], 503)
        state = self.request("/api/state")[1]
        self.assertEqual(state["products"][0]["stock"], 1)
        self.assertEqual(state["sales"], [])
        self.stop("sales")
        db.execute("DROP TRIGGER fail")
        db.close()
        self.start("sales")
        # Solo lecturas hasta que el recuperador termine sin un POST adicional.
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            if self.request("/sales", service="sales")[1]:
                break
            time.sleep(0.1)
        self.assert_one_sale()
        self.assertEqual(self.request("/api/sales", self.sale, **headers), (201, {"id": 1}))
        self.assert_one_sale()

    def test_inventory_outage(self):
        self.populate()
        self.stop("inventory")
        headers = {"Idempotency-Key": "outage"}
        self.assertEqual(self.request("/api/sales", self.sale, **headers)[0], 503)
        self.assertEqual(self.request("/api/state")[0], 503)
        self.assertEqual(self.request("/sales", service="sales"), (200, []))
        self.assertEqual(self.request("/api/customers", {"name": "Juan"})[0], 201)
        self.start("inventory")
        self.assertEqual(self.request("/api/sales", self.sale, **headers), (201, {"id": 1}))
        self.assert_one_sale()

    def test_validation(self):
        self.assertEqual(self.request("/api/sales", self.sale)[0], 404)
        for quantity in (True, -1, 0, 1.5, "2", 10**30):
            self.assertEqual(self.request("/api/sales", dict(self.sale, quantity=quantity))[0], 400)
        self.assertEqual(self.request("/api/customers", {"name": "  "})[0], 400)
        self.assertEqual(self.request("/api/products", dict(name="A", price=-1, stock=1))[0], 400)

    def test_local_only(self):
        self.assertEqual(self.request("/brisa.db")[0], 404)
        self.assertEqual(self.request("/api/state", Host="example.com")[0], 403)
        self.assertEqual(self.request("/api/sales", self.sale, Origin="https://example.com")[0], 403)
        self.assertEqual(self.request("/api/sales", self.sale, **{"Content-Type": "text/plain"})[0], 415)


if __name__ == "__main__":
    unittest.main()
