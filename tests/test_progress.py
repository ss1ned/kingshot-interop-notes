import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from offline import economy, wire
from offline.mobile import MobileWorld
from scenario import commands
from test_city import packet, tags
from test_offline import frames, roundtrip


class Progress(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.time = 100000
        clock = patch("offline.world.time.time", side_effect=lambda: self.time)
        clock.start()
        self.addCleanup(clock.stop)
        self.operation = 0
        self.open()
        self.addCleanup(lambda: self.guest.close())

    def open(self):
        self.guest = MobileWorld(self.folder, "Offline")
        self.db = self.guest.world.session.db

    def call(self, method, *values, code=0):
        self.operation += 1
        body = dict(enumerate(values)) if values else None
        if method == 2801:
            body = dict(zip((0, 2, 3), values))
        reply = self.guest.exchange(packet(method, self.operation, body))
        first = next(frames(reply))
        header, rest = wire.read_ints(wire.unpack(first), {0, 1})
        self.assertEqual(header, {1: self.operation})
        if method != 22:
            answer, _ = wire.read_fields(rest, {0, 1, 2}, blobs={1} if method in
                                         (1811,1812,1813,1816,2251,2252,2255,2704,4101) else ())
            self.assertEqual(answer[0], code)
        return tags(reply)[1:]

    def one(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_offline_research_and_production(self):
        self.call(4101, 10012, 1, code=1)
        self.call(4101, 10011, 1)
        self.call(4101, 10021, 1, code=1)
        self.guest.close()
        self.time += 10
        self.open()
        wood = "SELECT count FROM output WHERE resource=103"
        self.assertEqual(self.one(wood), 2 + 8*2)
        self.assertEqual(self.one("SELECT level FROM science WHERE tid=1001"), 1)
        self.call(4102, 10011, code=1)
        self.call(4101, 10012, 1)
        self.call(4103, 10012)
        self.time += 5
        self.call(1951)
        self.assertEqual(self.one(wood), 28)
        self.time -= 3
        self.call(1951)
        self.assertEqual(self.one(wood), 28)
        self.time += 10**9
        self.call(1951)
        self.assertEqual(self.one(wood), economy.LIMIT)

    def test_production_changes_only_after_action(self):
        self.time += 10
        self.call(2704, 302, 401)
        self.time += 10
        self.call(2811, 1)
        self.call(2811, 2)
        self.call(2801, 1, 302000401, 1)
        self.call(2801, 2, 302000401, 1, code=1)
        self.call(2801, 1, 305000301, 1, code=1)
        self.time += 10
        self.call(2801, 1, 302000401, 2)
        self.assertEqual(self.one("SELECT count FROM output WHERE resource=103"), 60)
        self.call(2817, 1)
        self.call(2704, 303, 501)
        self.assertEqual(self.one("SELECT count(*) FROM jobs"), 2)

    def test_parallel_camps_and_clock(self):
        self.call(2251, 10100, 3, False)
        self.call(2251, 10100, 2, True, code=1)
        self.call(2251, 20100, 2, True)
        self.call(2251, 30100, 0, False, code=1)
        self.call(2251, 30100, 7, False)
        self.call(2255, 323)
        self.call(4101, 10011, 1)
        self.time += 36
        self.assertEqual(self.call(22), [4152, 2203])
        self.assertEqual(self.call(22), [])
        arr = b"\x04" + b"".join(n.to_bytes(4, "little") for n in (321, 322))
        self.assertEqual(self.call(2252, arr), [4002, 4002])
        self.assertEqual(self.call(2252, arr), [])
        self.call(4052, 10100, 4, code=1)
        self.call(4052, 10100, 2)
        self.assertEqual(self.one("SELECT sum(count) FROM troops"), 3)

    def test_hero_ownership_and_caps(self):
        self.call(1811, 50000, 5, code=1)
        self.call(1813, 99999, code=1)
        self.call(1813, 50000)
        self.call(1813, 50000, code=1)
        self.call(1816, 50000, 500011, code=1)
        self.call(1811, 50000, 80)
        self.call(1811, 50000, 81, code=1)
        for _ in range(4):
            self.call(1812, 50000)
            self.call(1816, 50000, 500001)
        self.call(1812, 50000, code=1)
        self.call(1816, 50000, 500001, code=1)
        self.assertEqual(self.one("SELECT star FROM heroes"), 5)

    def test_full_scenario_and_second_chapter(self):
        scenario = commands()
        output = b"".join(self.guest.exchange(p) for p in scenario[:-1])
        self.guest.close()
        self.open()
        output += self.guest.exchange(scenario[-1])
        self.assertEqual(len(list(frames(output))), 151)
        # Compare the same two visits on both transports, including logout_ts.
        save = self.folder / "tcp.sqlite3"
        tcp = roundtrip(b"".join(scenario[:-1]), save)
        tcp += roundtrip(scenario[-1], save)
        self.assertEqual(output, tcp)
        self.assertEqual(self.one("SELECT amount FROM inventory"), 14)
        self.call(3902, 1340001, code=1)
        self.call(3902, 1340101, code=1)
        self.call(2703, 308, 101, 3)
        self.call(2704, 308, 103)
        self.call(2703, 308, 103, 1)
        for bid in (308, 302, 301):
            self.call(2702, bid, False, 1)
        for q in range(1340101, 1340107):
            self.call(3902, q)
        self.call(3901, 1002)
        self.call(3901, 1002, code=1)
        self.assertEqual(self.one("SELECT amount FROM inventory"), 25)
        self.assertEqual(self.one("PRAGMA integrity_check"), "ok")

    def test_bad_frames_and_rollback(self):
        for malformed in (b"", b"\x00\x01", packet(21, 4)*2, packet(2252, 2, {0: b"\x04\x00"})):
            with self.assertRaises(ValueError):
                self.guest.exchange(malformed)
        with patch("offline.world.notify", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.call(1813, 50000)
        self.assertEqual(self.one("SELECT count(*) FROM heroes"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM skills"), 0)
