import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from migrate import prepare


class MigrationTests(unittest.TestCase):
    def test_retry_and_preserve(self):
        with TemporaryDirectory() as folder:
            source, target = Path(folder) / "brisa.db", Path(folder) / "data"
            with closing(sqlite3.connect(source)) as db:
                db.executescript("""
                    CREATE TABLE customers(id,name);
                    INSERT INTO customers VALUES(7,'Ana');
                    CREATE TABLE products(id,name,price,stock);
                    INSERT INTO products VALUES(3,'Cuaderno',2500,7);
                """)
                with self.assertRaises(sqlite3.OperationalError):
                    prepare(source, target)
                self.assertFalse(target.exists())
                db.executescript("""
                    CREATE TABLE sales(id,customer_id,product_id,quantity,total,created_at);
                    INSERT INTO sales VALUES(9,7,3,3,7500,'2026-12-01');
                """)
            before = source.read_bytes()
            prepare(source, target)
            with closing(sqlite3.connect(target / "customers.db")) as db, db:
                self.assertEqual(db.execute("INSERT INTO customers(name) VALUES('Luis')").lastrowid, 8)
            prepare(source, target)
            self.assertEqual(before, source.read_bytes())
            with closing(sqlite3.connect(target / "customers.db")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM customers").fetchone(), (2,))
            with closing(sqlite3.connect(target / "sales.db")) as db:
                self.assertEqual(db.execute("SELECT id,customer,product,total,created_at,status FROM sales").fetchall(),
                                 [(9, "Ana", "Cuaderno", 7500, "2026-12-01", "confirmed")])
            with closing(sqlite3.connect(target / "inventory.db")) as db:
                self.assertEqual(db.execute("SELECT stock FROM products").fetchone(), (7,))
