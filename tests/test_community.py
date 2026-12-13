import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from community_run import commands, run
from offline import community, goals, wire
from offline.mobile import MobileWorld
from test_offline import roundtrip, frames


class CommunityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.folder = Path(folder.name)
        self.addCleanup(folder.cleanup)
        self.now = 20000*86400+60
        clock = patch("offline.world.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.guest = MobileWorld(self.folder, "Guest")
        self.addCleanup(lambda: self.guest.close())
        self.db = self.guest.world.session.db
        self.seq = 0

    def send(self, method, fields=None, error=False):
        self.seq += 1
        packet = wire.frame({0:method, 1:self.seq},fields)
        data = self.guest.exchange(packet)
        head, body = wire.read_ints(wire.unpack(next(frames(data))), {1})
        self.assertEqual(head,{1:self.seq})
        self.assertEqual(body[2:4], b"\x04\x00" if error else b"\x02\x00")
        return packet, data

    def test_tcp_matches_mobile(self):
        local = run(self.folder/"local")
        script = commands()
        db = self.folder/"demo.sqlite3"
        tcp = roundtrip(b"".join(script[:-1]),db) + roundtrip(script[-1],db)
        self.assertEqual(tcp,local)
        self.assertEqual(len(list(frames(local))),131)

    def test_alliance_lifecycle(self):
        self.send(5136)
        self.send(5101,{0:b"Haven"})
        self.send(5101,{0:b"Duplicate"},True)
        self.send(5106,{0:b"ABC"})
        self.send(5106,{0:b"ABCDE"},True)
        self.send(5138,{0:2,1:1},True)
        self.assertEqual(community.team(self.db)[1],"ABC")
        self.send(5112)
        self.assertIsNone(community.team(self.db))
        self.send(5138,{0:1,1:1},True)
        self.send(5112,None,True)
        self.send(5101,{0:b"Second"})
        self.assertEqual(community.team(self.db)[0],"Second")

    def test_rewards_are_atomic_and_daily(self):
        self.send(4405,{0:community.integer_array([1320000,1320011])},True)
        self.assertEqual(goals.score(self.db),0)
        pkt,reply=self.send(4401,{0:1320000})
        self.assertEqual(reply,self.guest.exchange(pkt))
        self.send(4401,{0:1320000},True)
        self.assertEqual(goals.score(self.db),10)
        for _ in range(5):
            self.send(2702,{0:301})
        self.send(4501,{0:1330001})
        self.send(4405,{0:community.integer_array([1320010,1320011])})
        self.send(2251,{0:10100,1:10,2:True})
        self.send(2252,{0:community.integer_array([321])})
        self.send(4401,{0:1320020})
        self.assertEqual(goals.score(self.db),40)
        self.assertEqual(self.db.execute("SELECT amount FROM inventory").fetchone(),(8,))
        self.now += 86400
        self.guest.snapshot()
        self.assertEqual(goals.score(self.db),0)
        self.send(4401,{0:1320000})
        self.send(4401,{0:1320011},True)
        self.send(4501,{0:1330001},True)
        self.now -= 86400
        self.guest.snapshot()
        self.assertEqual(goals.score(self.db),10)

    def test_invalid_profile(self):
        for name in ("", "  ", "A"*25):
            self.send(1003,{0:name.encode()},True)
        for invalid in (b"\xff",b"bad\x00name", b"A"*161):
            with self.assertRaises(ValueError):
                self.send(1003,{0:invalid})
        self.send(1021,{0:2},True)
        self.assertEqual(self.db.execute("SELECT nickname FROM guest").fetchone(), ("Guest",))

    def test_leave_and_reopen(self):
        self.send(1003,{0:"Зима".encode()})
        self.send(5101,{0:b"Ice"})
        self.send(5112)
        self.guest.close()
        self.guest = MobileWorld(self.folder,"Unused")
        db=self.guest.world.session.db
        self.assertIsNone(community.team(db))
        self.assertEqual(db.execute("SELECT nickname FROM guest").fetchone(), ("Зима",))
