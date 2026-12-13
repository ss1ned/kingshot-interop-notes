from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from offline import wire, quests
from offline.mobile import MobileWorld
from region import run, move, pairs, point
from test_offline import frames
from test_city import tags
from scenario import commands


class RegionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = 1700000000
        clock = patch("offline.world.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.seq = 100
        self.open()
        self.addCleanup(lambda: self.guest.close())

    def open(self):
        self.guest = MobileWorld(self.folder, "Offline")
        self.db = self.guest.world.session.db

    def one(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def cmd(self, method, args=None, error=False):
        self.seq += 1
        packet = wire.frame({0: method, 1: self.seq}, args)
        answer = self.guest.exchange(packet)
        first = next(frames(answer))
        header, body = wire.read_ints(wire.unpack(first), {0,1})
        self.assertEqual(header, {1: self.seq})
        if method != 22:
            self.assertGreaterEqual(len(body), 4)
            self.assertEqual(int.from_bytes(body[2:4], "little"), 4 if error else 2,
                             f"method {method} args {args}")
        return tags(answer)[1:]

    def train(self, count):
        self.cmd(2251, {0: 10100, 1: count, 2: True})
        self.cmd(2252, {0: b"\x04"+(321).to_bytes(4,"little")})

    def tick(self, seconds):
        self.now += seconds
        return self.cmd(22)

    def test_region_scenario(self):
        self.assertEqual(len(list(frames(run(self.folder/"region")))), 128)

    def test_loss_and_cooldown(self):
        self.train(4)
        self.cmd(5701, move(26,16,{10100:4}))
        self.assertEqual(self.one("SELECT sum(count) FROM troops"),0)
        self.assertIn(5753,self.tick(10))
        self.cmd(5702,{0:1},True)
        self.assertIn(2303,self.tick(10))
        self.assertEqual(self.one("SELECT losses FROM campaign"),1)
        self.assertEqual(self.one("SELECT sum(wounds) FROM patients"),2)
        self.cmd(2351,{0:pairs({10100:3})},True)
        self.cmd(2354,{0:10100,1:1})
        self.cmd(2351,{0:pairs({10100:1}),1:True})
        self.assertEqual(self.one("SELECT sum(count) FROM troops"),3)
        self.train(15)
        self.cmd(5701,move(17,17,{10100:10}))
        self.tick(5)
        self.cmd(5617,{0:1,1:point(17,17)},True)
        self.assertIn(5653,self.tick(60))
        self.cmd(5617,{0:1,1:point(17,17)})
        self.assertEqual(self.one("SELECT wins FROM campaign"),1)

    def test_reservations_and_offline_return(self):
        self.train(50)
        self.cmd(1813,{0:50001})
        self.cmd(5701,move(17,17,{10100:20},50001))
        for body in (move(17,17,{10100:1}), move(18,16,{10100:1},50001),
                     move(18,16,{10100:31}), move(16,16,{10100:1}), move(15,16,{10100:1})):
            self.cmd(5701,body,True)
        self.cmd(5701,move(18,16,{10100:30}))
        self.guest.close()
        self.now += 200
        self.open()
        self.assertEqual(self.one("SELECT sum(count) FROM troops"),45)
        self.assertEqual(self.one("SELECT sum(wounds) FROM patients"),5)
        self.assertEqual(self.one("SELECT wins FROM campaign"),2)
        self.cmd(2351,{0:pairs({10100:5}),1:False})
        self.cmd(2352,{0:True})
        self.assertEqual(self.one("SELECT sum(count) FROM troops"),50)
        self.assertEqual(self.tick(50),[])
        self.assertEqual(self.one("SELECT healed FROM campaign"),5)

    def test_malformed_nested_fields(self):
        for body in ({0: b"\x01"}, {0:pairs({10100:0})},
                     {0:pairs({10100:1})*2}, {0: pairs({1:1,2:1,3:1,4:1})}):
            with self.assertRaises(ValueError):
                wire.request(wire.frame({0:2351,1:1},body)[2:])
        self.cmd(5609,{0:2},True)
        self.cmd(5607,{0:point(16,16),1:1},True)

    def test_play_all_chapters(self):
        # Only protocol actions create progress. No direct writes to user state.
        for command in commands():
            self.guest.exchange(command)
        self.cmd(2703,{0:308,1:101,2:3})
        self.cmd(2704,{0:308,1:103})
        self.cmd(2703,{0:308,1:103,2:1})
        for bid, target in {301:12,302:6,303:6,304:6,305:6,307:2,308:2,318:3,321:4,
                            322:4,323:4,324:5,327:5,329:6}.items():
            start = self.db.execute("SELECT level FROM buildings WHERE bid=?", (bid,)).fetchone()[0]
            for _ in range(start,target):
                self.cmd(2702,{0:bid})
        for h in range(50001,50006):
            self.cmd(1813,{0:h})
        self.cmd(1811,{0:50000,1:30})
        for _ in range(3):
            self.cmd(1812,{0:50000})
        for tid in range(1001,1005):
            for level in range(2 if tid==1001 else 1,4):
                key=tid*10+level
                self.cmd(4101,{0:key,1:1})
                self.cmd(4102,{0:key})
        self.train(200)
        for lv in range(1,11):
            self.cmd(5701,move(16+lv,16+lv%2,{10100:100},50000))
            self.tick(25)
        self.cmd(2351,{0:pairs({10100:100}),1:True})
        self.cmd(5701,move(11,16,{10100:50},kind=4))
        self.tick(12)
        for chapter in range(1002,1011):
            self.cmd(3901,{0:chapter},True)
            for quest in quests.GOALS[chapter]:
                self.cmd(3902,{0:quest})
            self.cmd(3901,{0:chapter})
            self.cmd(3901,{0:chapter},True)
        self.guest.close()
        self.open()
        self.assertEqual(self.one("SELECT count(*) FROM chapters"),10)
        self.assertEqual(self.one("SELECT sum(claimed) FROM goals"),84)
        self.assertEqual(self.one("SELECT amount FROM inventory WHERE item=600002"),134+55)
        self.assertEqual(self.one("PRAGMA integrity_check"),"ok")
