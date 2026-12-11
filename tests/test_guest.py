from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline.guest import open_guest
from offline import wire
from offline.server import WorldServer


class GuestTests(unittest.TestCase):
    def test_no_network_and_resume(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch("socket.socket", side_effect=AssertionError("opened socket")), \
                patch("socket.getaddrinfo", side_effect=AssertionError("DNS lookup")):
            with open_guest(folder, "Гость") as guest:
                identity = guest.profile_id
                self.assertRegex(identity, r"^[0-9a-f]{32}$")
                before = guest.initial_messages
                self.assertEqual(len(before), 10)
                self.assertIn("Гость".encode(), wire.unpack(before[1][2:]))
                self.assertNotIn(identity.encode(), b"".join(before))
                request = wire.frame({0: 2702, 1: 12}, {0: 301, 1: 0, 2: 1})
                guest.session.exchange(request[2:])
                after = guest.session.enter_world()
                self.assertNotEqual(before[-1], after[-1])
                self.assertEqual(before[5], after[5])
            with open_guest(folder) as resumed:
                self.assertEqual(identity, resumed.profile_id)
                self.assertEqual(resumed.nickname, "Гость")
                self.assertEqual(resumed.initial_messages[-1], after[-1])
                self.assertEqual(resumed.initial_messages[5], before[5])

    def test_existing_save_and_tcp_use_same_guest(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "world.sqlite3"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE buildings(bid INTEGER PRIMARY KEY, level INTEGER NOT NULL)")
            db.execute("INSERT INTO buildings VALUES(301, 6)")
            db.commit()
            db.close()
            with open_guest(folder) as guest:
                self.assertEqual(guest.session.db.execute(
                    "SELECT level FROM buildings WHERE bid=301").fetchone(), (6,))
            with WorldServer(0, path) as server:
                self.assertEqual(server.db.execute("SELECT profile_id FROM guest").fetchone(),
                                 (guest.profile_id,))

    def test_separate_directories(self):
        with tempfile.TemporaryDirectory() as parent:
            with open_guest(Path(parent) / "a") as first, open_guest(Path(parent) / "b") as second:
                self.assertNotEqual(first.profile_id, second.profile_id)
