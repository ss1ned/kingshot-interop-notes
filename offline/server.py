"""Offline world prototype. Only accepts plain sproto on loopback."""
import argparse
import socketserver
from pathlib import Path
import sqlite3

from .world import BALANCE, LocalSession, initialize


class Handler(socketserver.StreamRequestHandler):
    timeout = 15

    def handle(self):
        session = LocalSession(self.server.db)
        try:
            while True:
                prefix = self.rfile.read(2)
                if len(prefix) != 2:
                    return
                size = int.from_bytes(prefix, "big")
                if not 1 <= size <= 512:
                    return
                payload = self.rfile.read(size)
                if len(payload) != size:
                    return
                self.wfile.write(session.exchange(payload))
        except (ValueError, OSError):
            return


class WorldServer(socketserver.TCPServer):
    def __init__(self, port, save):
        super().__init__(("127.0.0.1", port), Handler)
        try:
            self.db = sqlite3.connect(save, check_same_thread=False)
            initialize(self.db)
        except Exception:
            self.server_close()
            raise

    def server_close(self):
        if hasattr(self, "db"):
            self.db.close()
        super().server_close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=30101)
    p.add_argument("--save", type=Path, default=Path("world.sqlite3"))
    options = p.parse_args()
    with WorldServer(options.port, options.save) as srv:
        print(f"Local sproto test server at {srv.server_address}, save {options.save}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
