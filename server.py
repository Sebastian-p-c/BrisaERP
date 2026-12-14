"""Lanzador local. Cada servicio también se puede iniciar por separado."""
import socket
import signal
import subprocess
import sys
import time

from common import ROOT, SERVICES, Problem, call, port
from migrate import prepare


def main():
    children = {}
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        for service in SERVICES:
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(("127.0.0.1", port(service)))
        prepare()

        def start(service):
            process = subprocess.Popen([sys.executable, str(ROOT / (service + ".py"))])
            children[service] = process
            for _ in range(100):
                if process.poll() is not None:
                    return False
                try:
                    if call(service, "/health") == {"service": service}:
                        return True
                except Problem:
                    pass
                time.sleep(0.05)
            process.terminate()
            process.wait()
            return False

        for service in (*SERVICES[1:], "gateway"):
            if not start(service):
                raise SystemExit(f"No se pudo iniciar {service} en {port(service)}.")
        retries = {}
        print(f"BrisaERP en http://127.0.0.1:{port('gateway')}", flush=True)
        while True:
            time.sleep(0.5)
            for service, process in children.items():
                if process.poll() is not None and time.monotonic() >= retries.get(service, 0):
                    print(f"Reiniciando {service}…", flush=True)
                    start(service)
                    retries[service] = time.monotonic() + 5
    except KeyboardInterrupt:
        pass
    finally:
        for child in reversed(list(children.values())):
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__ == "__main__":
    main()
