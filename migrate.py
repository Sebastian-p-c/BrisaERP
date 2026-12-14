"""Importación inicial de la base monolítica con los procesos detenidos."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import customers
import inventory
import sales
from common import DATA, ROOT

IMPORTS = {
    "customers": (customers.SCHEMA, "INSERT INTO customers SELECT id,name FROM old.customers"),
    "inventory": (inventory.SCHEMA, "INSERT INTO products SELECT id,name,price,stock FROM old.products"),
    "sales": (sales.SCHEMA, """
        INSERT INTO sales(id,customer_id,product_id,quantity,total,created_at,customer,product,key,status)
        SELECT s.id,s.customer_id,s.product_id,s.quantity,s.total,s.created_at,
               c.name,p.name,'legacy-'||s.id,'confirmed'
        FROM old.sales s LEFT JOIN old.customers c ON c.id=s.customer_id
                         LEFT JOIN old.products p ON p.id=s.product_id
    """),
}


def prepare(source=ROOT / "brisa.db", target=DATA):
    if target.exists() and any(target.iterdir()):
        if not all((target / (key + ".db")).is_file() for key in IMPORTS):
            raise RuntimeError("Directorio de datos incompleto. Revisa el respaldo antes de continuar.")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp) / "data"
        staging.mkdir()
        snapshot = Path(tmp) / "snapshot.db"
        if source.is_file():
            with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old, \
                    closing(sqlite3.connect(snapshot)) as backup:
                old.backup(backup)
        for service, (schema, query) in IMPORTS.items():
            with closing(sqlite3.connect(staging / (service + ".db"))) as db, db:
                db.executescript(schema)
                if snapshot.exists():
                    db.execute("ATTACH DATABASE ? AS old", (str(snapshot),))
                    db.execute(query)
        staging.replace(target)


if __name__ == "__main__":
    prepare()
