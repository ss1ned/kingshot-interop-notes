"""Offline world prototype. Only accepts plain sproto on loopback."""
import argparse
import socketserver
import time
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import wire

BALANCE = 999_999_999
RESOURCES = (101, 102, 103, 104, 105)
BUILDINGS = (301, 302, 303, 304, 305, 306)
LEVEL_LIMIT = 30


def initialize(db, nickname="Offline"):
    if not nickname.strip() or len(nickname) > 24 or not nickname.isprintable():
        raise ValueError("Expected a printable nickname of 1 to 24 characters")
    db.execute("CREATE TABLE IF NOT EXISTS buildings(bid INTEGER PRIMARY KEY, level INTEGER NOT NULL)")
    db.executemany("INSERT OR IGNORE INTO buildings VALUES (?, 1)", [(i,) for i in BUILDINGS])
    db.execute("CREATE TABLE IF NOT EXISTS world(id INTEGER PRIMARY KEY, created INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO world VALUES(1, ?)", (int(time.time()),))
    db.execute("""CREATE TABLE IF NOT EXISTS guest(
        world_id INTEGER PRIMARY KEY CHECK(world_id = 1),
        profile_id TEXT NOT NULL, nickname TEXT NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO guest VALUES(1, ?, ?)", (uuid4().hex, nickname))
    db.commit()


def notify(kind, fields):
    return wire.frame({0: kind}, fields)


def response(session, fields):
    return wire.frame({1: session}, fields)


def snapshot(db, now):
    created, = db.execute("SELECT created FROM world WHERE id=1").fetchone()
    nickname, = db.execute("SELECT nickname FROM guest WHERE world_id=1").fetchone()
    yield notify(33, {0: created, 1: now, 2: 0, 3: created, 4: now - now % 86400, 5: 0, 6: 0})
    town_level, = db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
    # Entirely synthetic single-player identity. No account or device data.
    yield notify(1010, {
        0: nickname.encode("utf-8"), 1: 1, 2: 0, 3: 1, 4: 0, 5: 1, 6: False, 7: 1, 8: created,
        9: 0, 10: b"", 11: 1, 12: b"", 13: 0, 14: town_level, 15: b"", 16: 1,
        17: created, 18: 0, 19: 0, 20: 0, 21: 0, 22: 0, 23: 0, 24: False,
        25: False, 26: 0, 27: 1, 28: 0, 29: b"", 32: wire.message({0: 0, 1: b""}),
        33: 0, 34: 0, 35: 0, 36: 0, 37: wire.message({0: 0, 1: 0, 2: 0}),
        38: 1, 39: False,
    })
    yield notify(4603, {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: b"", 6: created, 7: 0})
    yield notify(1101, {0: b""})
    yield notify(1901, {0: b""})
    yield notify(1301, {0: wire.objects({0: rid, 1: BALANCE} for rid in RESOURCES)})
    rows = db.execute("SELECT bid, level FROM buildings ORDER BY bid")
    buildings = wire.objects(
        {0: bid, 1: wire.message({0: level, 1: 0, 2: b"", 3: 1}), 2: 0, 4: 0, 5: 0}
        for bid, level in rows
    )
    yield notify(2750, {0: buildings, 1: 0})


class LocalSession:
    def __init__(self, db):
        self.db = db
        self.loaded = False
        self.last_upgrade = None

    def enter_world(self):
        notifications = tuple(snapshot(self.db, int(time.time())))
        self.loaded = True
        return notifications

    def exchange(self, payload):
        method, session, args = wire.request(payload)
        if method == 22:
            return response(session, {1: int(time.time())})
        if method == 21:
            return b"".join(self.enter_world()) + response(session, {0: 0})
        if not self.loaded:
            raise ValueError("load the world first")
        bid, queue = args[0], args.get(2, 0)
        if self.last_upgrade and self.last_upgrade[0] == session:
            if self.last_upgrade[1] != args:
                raise ValueError("session reused")
            return self.last_upgrade[2]
        # Local rule: finish immediately, never deduct from any resource.
        with self.db:
            changed = self.db.execute(
                "UPDATE buildings SET level=level+1 WHERE bid=? AND level<?",
                (bid, LEVEL_LIMIT)
            ).rowcount
            if not changed:
                return response(session, {0: 1, 1: queue})
            level, = self.db.execute("SELECT level FROM buildings WHERE bid=?", (bid,)).fetchone()
            result = response(session, {0: 0, 1: queue, 2: 0})
            result += notify(2751, {0: bid, 1: level, 2: b"", 3: 1})
        self.last_upgrade = session, args, result
        return result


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
