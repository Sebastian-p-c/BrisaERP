import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from server import make_server


class ApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        self.server = make_server(self.db, 0)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.sale = dict(customer_id=1, product_id=1, quantity=2)

    def request(self, path, data=None, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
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
