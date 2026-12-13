"""In-process world model shared by the guest bridge and TCP test service."""
import os
import time

from . import city, wire
from .city import BUILDINGS

BALANCE = 999_999_999
RESOURCES = (101, 102, 103, 104, 105)
LEVEL_LIMIT = 30
BUILD_QUEUE = 1


def initialize(db, nickname="Offline"):
    if not nickname.strip() or len(nickname) > 24 or not nickname.isprintable():
        raise ValueError("Expected a printable nickname of 1 to 24 characters")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("CREATE TABLE IF NOT EXISTS buildings(bid INTEGER PRIMARY KEY, level INTEGER NOT NULL)")
    db.executemany("INSERT OR IGNORE INTO buildings VALUES (?, 1)", [(i,) for i in BUILDINGS])
    db.execute("CREATE TABLE IF NOT EXISTS world(id INTEGER PRIMARY KEY, created INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO world VALUES(1, ?)", (int(time.time()),))
    db.execute("""CREATE TABLE IF NOT EXISTS guest(
        world_id INTEGER PRIMARY KEY CHECK(world_id = 1),
        profile_id TEXT NOT NULL, nickname TEXT NOT NULL)""")
    # A private local ID needs no platform discovery or UIKit at startup.
    db.execute("INSERT OR IGNORE INTO guest VALUES(1, ?, ?)", (os.urandom(16).hex(), nickname))
    city.initialize(db, int(time.time()))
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
    # A new guest owns no heroes or residents. The standard construction
    # queue is idle because this world completes upgrades immediately.
    yield notify(1801, {0: b""})
    yield notify(2950, {0: wire.objects([{
        0: BUILD_QUEUE, 1: wire.message({1: 1, 2: 0, 3: False}),
        2: 1, 3: 0, 4: 0, 5: 0,
    }])})
    for tag, fields in city.snapshot(db, now, town_level):
        yield notify(tag, fields)


class LocalSession:
    def __init__(self, db):
        self.db = db
        self.loaded = False
        self.replies = {}

    def enter_world(self):
        with self.db:
            self.db.execute("BEGIN")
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
        now = int(time.time())
        if method == 2813:
            with self.db:
                self.db.execute("BEGIN")
                return b"".join(notify(*item) for item in city.population(self.db, now)) + response(session, {0: 0})
        if session in self.replies:
            previous, fields, reply = self.replies[session]
            if previous != method or fields != args:
                raise ValueError("session reused")
            return reply
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if method == 2702:
                answer, events = self.upgrade(args)
            else:
                answer, events = city.apply(self.db, method, args, now)
            result = response(session, answer) + b"".join(notify(*p) for p in events)
        if len(self.replies) >= 256:
            del self.replies[next(iter(self.replies))]
        self.replies[session] = method, args, result
        return result

    def upgrade(self, args):
        bid, queue = args[0], args.get(2, 0)
        if queue not in (0, BUILD_QUEUE) or bid not in BUILDINGS:
            return {0: 1, 1: queue}, []
        changed = self.db.execute(
            "UPDATE buildings SET level=level+1 WHERE bid=? AND level<?",
            (bid, LEVEL_LIMIT)).rowcount
        if not changed:
            return {0: 1, 1: queue}, []
        level, = self.db.execute("SELECT level FROM buildings WHERE bid=?", (bid,)).fetchone()
        return {0: 0, 1: queue, 2: 0}, [(2751, {0: bid, 1: level, 2: b"", 3: 1})]
