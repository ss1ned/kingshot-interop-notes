import sqlite3
import tempfile
import unittest
from itertools import permutations
from pathlib import Path

from entry_run import commands, REOPEN
from test_offline import frames, roundtrip
from offline import wire
from offline.community import integer_array
from offline.world import initialize, LocalSession


class EntryTests(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        initialize(db)
        self.world = LocalSession(db)

    def test_only_after_load(self):
        for i in (1, 2, 3, 4, 5):
            with self.assertRaises(ValueError):
                self.world.exchange(commands()[i][2:])

    def test_different_controller_orders(self):
        packets = commands()
        for order in permutations([1, 2, 3]):
            self.world.enter_world()
            before = self.world.db.total_changes
            for i in order:
                data = list(frames(self.world.exchange(packets[i][2:])))
                self.assertEqual(len(data), 2 if i == 1 else 1)
                head, _ = wire.read_ints(wire.unpack(data[0]), {1})
                self.assertEqual(head, {1: i + 1})
                if i == 1:
                    header, _ = wire.read_ints(wire.unpack(data[1]), {0})
                    self.assertEqual(header, {0: 2560})
            self.assertEqual(self.world.db.total_changes, before)

    def test_reject_invalid_ranges_and_arrays(self):
        for method, args in [(2501, {0: 10, 1: 5, 2: 1}), (2501, {0: 10}),
                             (2002, {0: 0}), (2005, {0: integer_array([1, 1])}),
                             (2005, {0: integer_array([-1])}), (2005, {0: b""}),
                             (2005, {0: integer_array(range(1, 98))}),
                             (2514, {0: 5}), (8456, {0: 2})]:
            with self.assertRaises(ValueError):
                wire.request(wire.frame({0: method, 1: 1}, args)[2:])

    def test_tcp_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "entry.sqlite3"
            packets = commands()
            first = roundtrip(b"".join(packets[:REOPEN]), path)
            second = roundtrip(b"".join(packets[REOPEN:]), path)
            self.assertEqual(len(list(frames(first))), 47)
            self.assertEqual(len(list(frames(second))), 43)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT level FROM buildings WHERE bid=301").fetchone(), (2,))
            db.close()
