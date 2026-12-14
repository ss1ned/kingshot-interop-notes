import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from offline import economy, wire
from offline.guest import open_guest
from offline.mobile import MobileWorld
from test_offline import frames, roundtrip


def login_times(data):
    header, body = wire.read_ints(wire.unpack(next(frames(data))), {0, 1})
    assert header[0] == 33
    fields, tail = wire.read_ints(body, range(7))
    assert not any(tail)
    return fields[1], fields[5]


def report(data):
    notices = []
    for p in frames(data):
        header, body = wire.read_ints(wire.unpack(p), {0, 1})
        if header.get(0) == 2855:
            fields, tail = wire.read_fields(body, range(4), blobs={0})
            assert fields[1] == fields[3] == 0 and not any(tail)
            items = {}
            raw = fields[0]
            while raw:
                n = int.from_bytes(raw[:4], "little")
                row, extra = wire.read_ints(raw[4:4+n], {0, 1})
                assert not extra and row[0] not in items
                items[row[0]] = row[1]
                raw = raw[4+n:]
            notices.append((fields[2], items))
    assert len(notices) == 1
    return notices[0]


class ReturnTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.now = 1800000000
        clock = patch("offline.world.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def open(self):
        host = MobileWorld(self.path, "Offline")
        self.addCleanup(host.close)
        return host

    def test_idle_listener_is_not_a_previous_visit(self):
        from offline.server import WorldServer
        from offline.world import LocalSession
        with WorldServer(0, self.path / "world.sqlite3") as server:
            self.now += 360
            guest = LocalSession(server.db)
            data = b"".join(guest.enter_world())
            self.assertEqual(login_times(data), (self.now, 0))
            self.assertEqual(report(data), (0, {}))
            guest.leave_world()
        self.now += 300
        data = self.open().snapshot()
        self.assertEqual(login_times(data), (self.now, self.now - 300))
        self.assertEqual(report(data), (300, {i:300 for i in range(102,106)}))

    def test_only_time_away_and_no_duplicate(self):
        with open_guest(self.path) as profile:
            self.assertEqual(report(b"".join(profile.initial_messages)), (0, {}))
            self.now += 17
        self.now += 45
        host = self.open()
        self.now += 5
        load = wire.frame({0:21, 1:1})
        data = host.exchange(load)
        self.assertEqual(login_times(data), (self.now, self.now - 50))
        self.assertEqual(report(data), (45, {i:45 for i in range(102,106)}))
        again = host.snapshot()
        self.assertEqual(login_times(again), login_times(data))
        self.assertEqual(report(again), (0, {}))
        self.assertEqual(report(host.exchange(wire.frame({0:2813,1:2}))), (0, {}))
        _, stock = economy.production_point(host.world.session.db)
        self.assertEqual(stock, {i:67 for i in range(102,106)})

    def test_research_completes_while_away(self):
        with open_guest(self.path) as profile:
            profile.session.exchange(wire.frame({0:4101, 1:1}, {0:10011, 1:1})[2:])
        self.now += 10
        self.assertEqual(report(self.open().snapshot()), (10, {102:10, 103:18, 104:10, 105:10}))

    def test_ceiling_and_missing_gains(self):
        with open_guest(self.path) as profile:
            with profile.session.db as db:
                db.execute("UPDATE output SET count=?", (economy.LIMIT,))
                db.execute("UPDATE output SET count=count-3 WHERE resource=104")
        self.now += 60
        with open_guest(self.path) as profile:
            self.assertEqual(report(b"".join(profile.initial_messages)), (60, {104:3}))

    def test_pre_visit_marker_save(self):
        with open_guest(self.path) as profile:
            identity = profile.profile_id
            with profile.session.db as db:
                db.execute("DROP TABLE visits")
        self.now += 301
        with open_guest(self.path) as resumed:
            self.assertEqual(resumed.profile_id, identity)
            data = b"".join(resumed.initial_messages)
            self.assertEqual(login_times(data), (self.now, self.now - 301))
            self.assertEqual(report(data), (301, {i:301 for i in range(102,106)}))

    def test_partial_upgrade_is_discarded_on_disconnect(self):
        save = self.path / "world.sqlite3"
        load = wire.frame({0:21, 1:1})
        upgrade = wire.frame({0:2702, 1:2}, {0:301, 1:False, 2:1})
        first = roundtrip(load + upgrade[:-1], save)
        self.assertEqual(len(list(frames(first))), 38)
        self.now += 300
        resumed = roundtrip(load, save)
        self.assertEqual(login_times(resumed), (self.now, self.now - 300))
        self.assertEqual(report(resumed), (300, {i:300 for i in range(102,106)}))
        with open_guest(self.path) as profile:
            self.assertEqual(report(b"".join(profile.initial_messages)), (0, {}))
            level, = profile.session.db.execute("SELECT level FROM buildings WHERE bid=301").fetchone()
            self.assertEqual(level, 1)

    def test_clock_rollback(self):
        with open_guest(self.path):
            pass
        self.now -= 100
        with open_guest(self.path) as profile:
            self.assertEqual(report(b"".join(profile.initial_messages)), (0, {}))
        self.now += 101
        self.assertEqual(report(self.open().snapshot()), (1, {i:1 for i in range(102,106)}))
