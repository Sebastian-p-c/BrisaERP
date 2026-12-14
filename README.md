# BrisaERP

BrisaERP is an open-source ERP starter for small businesses. It tracks customers, stock and sales in Chilean pesos (CLP). The web interface is in Spanish. The three business services run as separate Python processes, each with its own SQLite database.

![BrisaERP dashboard showing one sale and the remaining stock](docs/panel.png)

## Quick start

Use Python 3.11 or later with SQLite support and a modern browser. The project uses only the Python standard library.

```sh
git clone https://github.com/Sebastian-p-c/BrisaERP.git
cd BrisaERP
python3 server.py
```

Open [the dashboard](http://127.0.0.1:8765/). The launcher starts all four processes, checks their health and restarts individual processes if they exit unexpectedly. Press Ctrl+C to stop the stack.

To try the full flow, add a customer with **＋ Cliente**, then use **＋ Producto** to add ten notebooks at 2,500 CLP each. Use **＋ Nueva venta** to sell three. The dashboard should show 7,500 CLP in sales and seven notebooks left.

## Architecture

```mermaid
flowchart LR
    Browser --> Gateway
    Gateway --> Customers
    Gateway --> Inventory
    Gateway --> Sales
    Sales -->|Look up customer| Customers
    Sales -->|Deduct stock once| Inventory
    Customers --> C[(customers.db)]
    Inventory --> I[(inventory.db)]
    Sales --> S[(sales.db)]
```

| Process | Default port | Responsibility |
| --- | ---: | --- |
| `gateway.py` | 8765 | Serve the web UI, forward writes and aggregate the dashboard |
| `customers.py` | 8766 | Register customers and look up customer IDs |
| `inventory.py` | 8767 | Store product prices, stock and deduction outcomes |
| `sales.py` | 8768 | Record sale requests, confirm totals and recover pending sales |

Each process exposes `GET /health` and communicates over HTTP on loopback. Health reports the responding process only. The gateway has no database. The offline migration is the only step that handles all three databases.

### Run services independently

Stop the launcher first. Run `python3 migrate.py` once to initialize the data directory. Start each command in a separate terminal from the repository root.

```sh
python3 customers.py
python3 inventory.py
python3 sales.py
python3 gateway.py
```

Set the same environment variables in each terminal to override the defaults. `BRISA_PORT` sets the first of four consecutive ports. `BRISA_DATA` sets the data directory, which defaults to `data/` in the repository.

## Gateway API

Send JSON objects with the `Content-Type: application/json` header. Successful writes return HTTP 201 and an object containing the record ID.

| Method | Path | Request or result |
| --- | --- | --- |
| GET | `/api/state` | Customers, products and confirmed sales |
| POST | `/api/customers` | `{"name":"Ana"}` |
| POST | `/api/products` | `{"name":"Notebook","price":2500,"stock":10}` |
| POST | `/api/sales` | `{"customer_id":1,"product_id":1,"quantity":3}` |

### What happens if a sale is interrupted?

Send a unique `Idempotency-Key` header for each new sale. Reuse the same key and request body for every retry. Reusing a key with different fields returns HTTP 409. Omitting the header creates a new operation on each request.

1. Sales verifies the customer and persists a pending request before contacting Inventory.
2. Inventory records the deduction and its result in one transaction. Repeating the same request returns the stored outcome. Insufficient stock returns HTTP 409.
3. Sales records the product name and total, then marks the sale as confirmed. A background worker retries pending operations approximately every three seconds, including after a restart.

A 503 or a lost response can leave the outcome uncertain. The browser saves the key and request in the current tab's session storage. Use **Reintentar venta pendiente** in that tab to retry, even after a reload. Closing the tab may discard the key. Check the history before submitting a new sale.

The dashboard combines separate reads. Stock can change before the matching sale appears. Refresh after recovery. If a service is unavailable, the gateway returns HTTP 503 for the dashboard instead of substituting empty records.

## Upgrade and backups

Stop the previous version before upgrading. On first startup with an empty data directory, the launcher imports the original `brisa.db` from the repository root if present. It preserves IDs, timestamps, historical totals and remaining stock. It stages the three files together before making them active and leaves the original database unchanged. Subsequent starts use the new databases.

Stop all four processes before backing up or restoring the entire data directory as a set. Keep backups private. Restoring just one database can break the relationship between sales and stock.

## Tests and contributions

```sh
python3 -m unittest -v
```

The tests use temporary databases and local ports. They cover migration, competing sales, repeated requests, service outages and recovery after a stock deduction. See the [contribution guide](CONTRIBUTING.md) to get started.

## Scope

This release supports one trusted local user and one product per sale. It has no user authentication and does not issue tax invoices. Keep the services on loopback. Production use requires additional access controls and operational safeguards.

## License

[MIT](LICENSE) © 2026 Sebastian-p-c.
