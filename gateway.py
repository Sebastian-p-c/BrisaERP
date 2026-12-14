"""Punto de entrada del navegador. Sin almacenamiento propio."""
from common import Problem, call, run

ROUTES = {"/api/customers": "customers", "/api/products": "inventory", "/api/sales": "sales"}


def handle(db, method, path, data, key):
    if method == "GET" and path == "/api/state":
        return 200, {route[5:]: call(service, route[4:]) for route, service in ROUTES.items()}
    if method == "POST" and path in ROUTES:
        return 201, call(ROUTES[path], path[4:], data, key)
    raise Problem(404, "Recurso inexistente.")


if __name__ == "__main__":
    run("gateway", None, handle)
