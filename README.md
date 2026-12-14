# BrisaERP

BrisaERP is an open-source ERP starter for small businesses. It tracks customers, stock and sales in Chilean pesos (CLP). The web interface is in Spanish. Docker Compose runs the gateway and three business services in four separate containers. Each business service owns its SQLite database and a dedicated volume.

![BrisaERP dashboard showing one sale and the remaining stock](docs/panel.png)

## Quick start

Install Docker Engine with Docker Compose v2 or later. Stop any existing local BrisaERP launcher before starting Compose. The gateway uses port 8765 on the host.

```sh
git clone https://github.com/Sebastian-p-c/BrisaERP.git
cd BrisaERP
docker compose up -d --build --wait
docker compose ps
```

Open [the dashboard](http://127.0.0.1:8765/). Only the gateway publishes a port, bound to the host loopback address. To check the full request path, open [the state endpoint](http://127.0.0.1:8765/api/state). A fresh installation returns three empty lists.

**Storage:** Compose starts with its own volumes. It does not import host databases from `data/` or `brisa.db`. If you have existing records, keep using the native launcher until you transfer and verify all three databases.

```sh
docker compose logs --tail 50 sales
docker compose restart sales
docker compose down
```

The last command removes the containers and networks but retains the data. Start again with `docker compose up -d --wait`. Avoid the `--volumes` flag unless you intend to erase the stored records.

With the standalone Docker Compose binary and a configured Podman socket, substitute `docker-compose` for `docker compose`.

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

The [Compose file](compose.yaml) builds each service from its own [Dockerfile](docker/). The services communicate over HTTP by service name on the internal `backend` network. Only the gateway joins the `edge` network. Each container runs as UID 10001 with a read-only root filesystem. The three named volumes are `customers-data`, `inventory-data` and `sales-data`, each mounted at `/data` in its respective container.

Each process exposes `GET /health`. This checks the responding process only. Compose waits for healthy dependencies at startup and uses the `unless-stopped` restart policy for process exits. A failed health check alone does not restart a running process.

### Native development without containers

Use Python 3.11 or later with SQLite support. The project uses only the standard library. Stop Compose first, then run `python3 server.py` to launch all four processes on loopback. Press Ctrl+C to stop the stack.

### Run native services independently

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

**Compose:** Stop the entire stack with `docker compose stop` before backing up or restoring the three named volumes together. Run `docker compose start` to resume. Keep the same Compose project name to reuse the volumes.

**Native launcher:**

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
