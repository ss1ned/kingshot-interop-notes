import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from offline import city, wire
from offline.guest import open_guest
from offline.server import WorldServer, LocalSession
from test_offline import frames, roundtrip


def packet(method, session, args=None):
    return wire.frame({0: method, 1: session}, args)


def tags(data):
    return [wire.read_ints(wire.unpack(p), {0, 1})[0].get(0) for p in frames(data)]


def save(*ids, value=51.25):
    rows = wire.objects({0: sid, **{i: struct.pack("<d", value) for i in range(1, 6)}}
                        for sid in ids)
    return {0: wire.message({0: 7, 1: rows})}


class CityTests(unittest.TestCase):
    def setUp(self):
        self.server = WorldServer(0, ":memory:")
        self.addCleanup(self.server.server_close)
        self.db = self.server.db
        self.session = LocalSession(self.db)
        self.before = self.session.enter_world()

    def call(self, method, session, args=None):
        return self.session.exchange(packet(method, session, args)[2:])

    def test_snapshot_and_refresh(self):
        self.assertEqual(tags(b"".join(self.before)), [
            33, 1010, 4603, 1101, 1901, 1301, 1801, 2950, 3603, 3607, 8001, 1401,
            3701, 7226, 30642, 1651, 4151, 2201, 2301, 4001, 4303, 4402, 4502,
            3951, 5171, 5183, 5177, 5283, 5651, 6501, 2401, 3051, 3351, 2851, 2855, 2752, 2750])
        self.assertEqual(tags(self.call(2813, 1)), [3051, 3351, 2851, 2855, None])
        self.assertEqual(self.db.execute("SELECT count(*) FROM buildings").fetchone(), (16,))

    def test_arrivals_and_save_validation(self):
        self.assertEqual(tags(self.call(2811, 1, {0: 1})), [None, 2852])
        self.assertEqual(tags(self.call(2811, 2, {0: 1})), [None])
        self.assertEqual(self.call(3001, 3, save(1, 2)), wire.frame({1: 3}, {0: 1}))
        self.assertEqual(self.db.execute("SELECT points FROM law").fetchone(), (0,))
        self.call(2811, 4, {0: 2})
        self.assertEqual(self.call(3001, 5, save(1, 2)), wire.frame({1: 5}, {0: 0}))
        self.assertEqual(self.db.execute("SELECT sid,mood FROM welfare ORDER BY sid").fetchall(),
                         [(1, 51.25), (2, 51.25)])
        self.assertEqual(self.db.execute("SELECT home FROM residents ORDER BY sid").fetchall(),
                         [(308,), (309,)])
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_bad_saves_and_fields(self):
        for body in (save(1, 1), save(1, value=float("nan")), save(1, value=101),
                     {0: wire.message({0: 1, 1: b"bad"})}, {0: 1}):
            with self.assertRaises(ValueError):
                self.call(3001, 1, body)
        for method, args in [(8001, {0: 1}), (2704, {0: 302, 1: -2}),
                             (2712, {0: 1, 1: 2}), (2813, {0: 1})]:
            with self.assertRaises(ValueError):
                self.call(method, 1, args)
        for index, (method, args) in enumerate([(2707, {0: 0, 1: 1}), (2811, {0: 99}), (2817, {0: 3}),
                             (2704, {0: 309, 1: 401}), (2703, {0: 302, 1: 401, 2: 1})], 8):
            self.assertEqual(self.call(method, index, args), wire.frame({1: index}, {0: 1}))

    def test_retries_and_atomic_writes(self):
        args = {0: 308, 1: 101, 2: 2}
        original = self.call(2703, 7, args)
        self.call(2707, 8, {0: 1, 1: 0})
        self.assertEqual(self.call(2703, 7, args), original)
        with self.assertRaises(ValueError):
            self.call(2702, 7, {0: 308})
        with patch("offline.world.response", side_effect=RuntimeError("encoding")):
            with self.assertRaises(RuntimeError):
                self.call(2703, 9, args)
        self.assertEqual(self.db.execute("SELECT level FROM furniture WHERE bid=308").fetchone(), (3,))
        self.assertEqual(self.call(2703, 9, {**args, 2: 9}), wire.frame({1: 9}, {0: 1}))

    def test_legacy_save_tcp_to_guest(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "world.sqlite3"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE buildings(bid INTEGER PRIMARY KEY, level INTEGER NOT NULL)")
            db.executemany("INSERT INTO buildings VALUES(?,4)", [(b,) for b in range(301, 307)])
            db.commit()
            db.close()
            messages = [
                (21, None), (2702, {0: 309}), (2707, {0: 1, 1: 1}), (2712, {0: 42}),
                (8001, {0: 77, 1: 4}), (8001, {0: 77, 1: 2}), (2811, {0: 1}),
                (2817, {0: 1}), (3001, save(1)), (2704, {0: 305, 1: 301}),
                (2703, {0: 305, 1: 301, 2: 4}), (21, None)]
            result = list(frames(roundtrip(b"".join(packet(m, i, a)
                                 for i, (m, a) in enumerate(messages)), path)))
            self.assertEqual(result[5], result[-33])
            with open_guest(folder) as guest:
                db = guest.session.db
                self.assertEqual(db.execute("SELECT heat,boost,flag,auto_send FROM city").fetchone(),
                                 (1, 1, 42, 1))
                self.assertEqual(db.execute("SELECT * FROM guide").fetchall(), [(77, 4)])
                self.assertEqual(db.execute("SELECT health FROM welfare").fetchone(), (51.25,))
                self.assertEqual(db.execute("SELECT level FROM furniture WHERE bid=305").fetchone(), (5,))
                self.assertEqual(db.execute("SELECT level FROM buildings ORDER BY bid").fetchall(),
                                 [(4,)] * 6 + [(1,), (1,), (2,)] + [(1,)] * 7)
                self.assertEqual(guest.initial_messages[-1][2:], result[-2])

    def test_schedule_rollover(self):
        for now, shift, start in ((0, 1, 0), (16199, 2, 14400), (16200, 3, 16200),
                                  (86399, 7, 84600), (86401, 1, 86400)):
            self.assertEqual(city.schedule(now), {0: shift, 1: start, 2: now})
