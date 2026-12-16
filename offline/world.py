"""In-process world model shared by the guest bridge and TCP test service."""
import os
import time

from . import city, entry, community, goals, economy, expedition, hospital, mapwire, quests, roster, wire
from .city import BUILDINGS
from . import recruitment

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
    # Older saves already have a guest and a production timestamp. An unused
    # TCP listener, on the other hand, must not count as a prior visit.
    db.execute("CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, entered INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO visits SELECT 1, EXISTS(SELECT 1 FROM guest)")
    # A private local ID needs no platform discovery or UIKit at startup.
    db.execute("INSERT OR IGNORE INTO guest VALUES(1, ?, ?)", (os.urandom(16).hex(), nickname))
    now = int(time.time())
    city.initialize(db, now)
    economy.initialize(db, now)
    roster.initialize(db)
    expedition.initialize(db)
    hospital.initialize(db)
    quests.initialize(db)
    entry.initialize(db)
    community.initialize(db)
    if recruitment.enabled(db):
        recruitment.ensure_timers(db)
        recruitment.settle(db)
    goals.initialize(db, now)
    db.commit()


def notify(kind, fields):
    return wire.frame({0: kind}, fields)


def response(session, fields):
    return wire.frame({1: session}, fields)


def profile(db, now):
    created, = db.execute("SELECT created FROM world WHERE id=1").fetchone()
    nickname, = db.execute("SELECT nickname FROM guest WHERE world_id=1").fetchone()
    image, show = db.execute("SELECT image,show_origin FROM identity_state").fetchone()
    town_level, = db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
    # Entirely synthetic single-player identity. No account or device data.
    return {
        0: nickname.encode("utf-8"), 1: 1, 2: 0, 3: 1, 4: community.power(db), 5: 1, 6: False, 7: image, 8: created,
        9: 1, 11: 1, 12: b"", 13: 0, 14: town_level, 15: b"", 16: 1,
        17: created, 18: 0, 19: 0, 20: 0, 21: 0, 22: 0, 23: 0, 24: False,
        25: False, 26: 0, 27: 1, 28: 0, 29: b"", 32: wire.message({0: 0, 1: b""}),
        33: 0, 34: 0, 35: 0, 36: 0,  # Omit mood until selected. Zero is not a valid icon or description.
        38: 1, 39: bool(show),
    }


def snapshot(db, now, report=None, logout_ts=0):
    created, = db.execute("SELECT created FROM world WHERE id=1").fetchone()
    yield notify(33, {0: created, 1: now, 2: 0, 3: created, 4: now - now % 86400, 5: min(logout_ts, now), 6: 0})
    base = profile(db, now)
    town_level = base[14]
    yield notify(1010, base)
    yield notify(4603, {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: b"", 6: created, 7: 0})
    yield notify(1101, quests.backpack(db))
    yield notify(1901, economy.production(db))
    yield notify(1301, {0: wire.objects({0: rid, 1: BALANCE} for rid in RESOURCES)})
    for tag, fields in recruitment.initial(db, now):
        yield notify(tag, fields)
    # A new guest owns no heroes or residents. The standard construction
    # queue is idle because this world completes upgrades immediately.
    yield notify(1801, roster.heroes(db))
    yield notify(2950, {0: wire.objects(entry.queues(db))})
    for tag, fields in city.snapshot(db, now, town_level, report):
        yield notify(tag, fields)


def advance(db, now):
    goals.rollover(db, now)
    events = economy.advance(db, now) + roster.advance(db, now)
    events += hospital.advance(db, now) + expedition.advance(db, now)
    if events:
        quests.update(db)
    return events


class LocalSession:
    def __init__(self, db):
        self.db = db
        self.loaded = False
        self.replies = {}
        self.logout_ts = 0
        self._pending_report = None

    def enter_world(self, *, prepare_only=False):
        """Open once, then consume the return report on the first visible snapshot."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            before = economy.production_point(self.db) if not self.loaded else None
            advance(self.db, now)
            report = self._pending_report
            logout_ts = self.logout_ts
            if before is not None:
                visited, = self.db.execute("SELECT entered FROM visits WHERE id=1").fetchone()
                if visited:
                    logout_ts = min(before[0], now)
                    report = economy.return_summary(self.db, before, now)
                else:
                    logout_ts = 0
                    self.db.execute("UPDATE visits SET entered=1 WHERE id=1")
            notifications = () if prepare_only else tuple(snapshot(self.db, now, report, logout_ts))
        self.logout_ts = logout_ts
        self.loaded = True
        self._pending_report = report if prepare_only else None
        return notifications

    def leave_world(self):
        """Settle active time so only the gap between sessions appears in the report."""
        if self.loaded:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                advance(self.db, int(time.time()))
            self.loaded = False
            self._pending_report = None
            self.replies.clear()

    def exchange(self, payload):
        method, session, args = wire.request(payload)
        if method == 22:
            now = int(time.time())
            if not self.loaded:
                return response(session, {1: now})
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                due = advance(self.db, now)
                return response(session, {1: now}) + b"".join(notify(*event) for event in due)
        if method == 21:
            return b"".join(self.enter_world()) + response(session, {0: 0})
        if not self.loaded:
            raise ValueError("load the world first")
        now = int(time.time())
        if method == 2813:
            with self.db:
                self.db.execute("BEGIN")
                return b"".join(notify(*item) for item in city.population(self.db, now)) + response(session, {0: 0})
        if method == 1951:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                due = advance(self.db, now)
                return (response(session, {0: 0}) + b"".join(notify(*p) for p in due)
                        + notify(1902, economy.production(self.db)))
        if method in entry.READ:
            if method in (2002, 2005) and recruitment.enabled(self.db):
                level, = self.db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
                # Vendor config has no eligible reset_cost below level 5.
                if level < 5 and method == 2002 and args[0] == 801:
                    return response(session, {0: 1})
                if level < 5 and method == 2005:
                    args = {0: tuple(i for i in args[0] if i != 801)}
            reply, notices = entry.answer(method, args)
            return response(session, reply) + b"".join(notify(*item) for item in notices)
        if method in community.READ:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                due = advance(self.db, now)
                answer, events = community.apply(self.db, method, args, now, profile)
                return response(session, answer) + b"".join(notify(*p) for p in due + events)
        if method in mapwire.READ:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                due = advance(self.db, now)
                answer, events = expedition.view(self.db, method, args, now)
                return response(session, answer) + b"".join(notify(*p) for p in due + events)
        if session in self.replies:
            previous, fields, reply = self.replies[session]
            if previous != method or fields != args:
                raise ValueError("session reused")
            return reply
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            due = advance(self.db, now)
            if method in (2001, 4701):
                answer, events = recruitment.apply(self.db, method, args, now)
            elif method in entry.WRITE:
                answer, events = entry.apply(self.db, method, args, now)
            elif method in community.FORMATS:
                answer, events = community.apply(self.db, method, args, now, profile)
            elif method in goals.METHODS:
                answer, events = goals.claim(self.db, method, args)
            elif method in (2351, 2352, 2353, 2354):
                answer, events = hospital.apply(self.db, method, args, now)
            elif method in (5701, 5702):
                answer, events = expedition.apply(self.db, method, args, now)
            elif method in economy.REQUESTS:
                answer, events = economy.apply(self.db, method, args, now)
            elif method in roster.REQUESTS:
                answer, events = roster.apply(self.db, method, args, now)
            elif method in quests.REQUESTS:
                answer, events = quests.apply(self.db, method, args, now)
            elif method == 2702:
                answer, events = self.upgrade(args, now)
            else:
                answer, events = city.apply(self.db, method, args, now)
            if answer[0] == 0:
                if method in (2811, 2817, 2704):
                    economy.auto_assign(self.db)
                if method == 2702:
                    goals.grow(self.db)
                    goals.add(self.db, "upgrade", 1)
                refresh = method in (2702, 2703, 2704, 2801, 2811, 2817, 2818) and recruitment.enabled(self.db)
                before = quests.snapshot(self.db) if refresh else None
                quests.update(self.db)
                if refresh and (after := quests.snapshot(self.db)) != before:
                    events.append((3951, after))
            reply = response(session, answer)
            updates = b"".join(notify(*p) for p in events)
            # Quick-buy success refreshes Owned immediately from the local backpack.
            result = updates + reply if method == 2001 else reply + updates
            notifications = b"".join(notify(*p) for p in due)
        if len(self.replies) >= 256:
            del self.replies[next(iter(self.replies))]
        # Retrying a purchase must not apply the additive inventory delta twice.
        self.replies[session] = method, args, (reply if method == 2001 else result)
        return result + notifications

    def upgrade(self, args, now):
        bid, queue = args[0], args.get(2, 0)
        available = queue in (0, BUILD_QUEUE) or (queue == 2 and entry.queue_until(self.db) > now)
        if not available or bid not in BUILDINGS:
            return {0: 1, 1: queue}, []
        changed = self.db.execute(
            "UPDATE buildings SET level=level+1 WHERE bid=? AND level<?",
            (bid, LEVEL_LIMIT)).rowcount
        if not changed:
            return {0: 1, 1: queue}, []
        level, = self.db.execute("SELECT level FROM buildings WHERE bid=?", (bid,)).fetchone()
        return {0: 0, 1: queue, 2: 0}, [(2751, {0: bid, 1: level, 2: b"", 3: 1})]
