"""Offline world prototype. Only accepts plain sproto on loopback."""
import argparse
from contextlib import contextmanager
import time
import threading
import socketserver
from pathlib import Path
import sqlite3

from .world import BALANCE, LocalSession, initialize


class Handler(socketserver.BaseRequestHandler):
    def receive(self, count):
        data = bytearray()
        deadline = time.monotonic() + 15
        while len(data) < count and not self.server.stopping.is_set():
            if time.monotonic() > deadline:
                break
            try:
                chunk = self.request.recv(count - len(data))
            except TimeoutError:
                continue
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)

    def handle(self):
        session = LocalSession(self.server.db)
        try:
            self.request.settimeout(0.2)
            while not self.server.stopping.is_set():
                prefix = self.receive(2)
                if len(prefix) != 2:
                    return
                size = int.from_bytes(prefix, "big")
                if not 1 <= size <= 512:
                    return
                payload = self.receive(size)
                if len(payload) != size or self.server.stopping.is_set():
                    return
                self.request.settimeout(2)
                self.request.sendall(session.exchange(payload))
                self.request.settimeout(0.2)
        except (ValueError, OSError):
            return
        finally:
            session.leave_world()


class WorldServer(socketserver.TCPServer):
    def __init__(self, port, save):
        self.stopping = threading.Event()
        super().__init__(("127.0.0.1", port), Handler)
        try:
            self.db = sqlite3.connect(save, check_same_thread=False)
            initialize(self.db)
        except Exception:
            self.server_close()
            raise

    def stop(self):
        self.stopping.set()
        self.shutdown()

    def server_close(self):
        if hasattr(self, "db"):
            self.db.close()
        super().server_close()


@contextmanager
def local_service(save_dir):
    """Run the world on a temporary loopback port for the lifetime of a host context."""
    folder = Path(save_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with WorldServer(0, folder / "world.sqlite3") as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.05,), name="GuestWorld")
        worker.start()
        try:
            yield server.server_address
        finally:
            server.stop()
            worker.join()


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
