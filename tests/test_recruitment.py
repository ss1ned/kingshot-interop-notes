import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from offline import recruitment, wire
from offline.guest import open_guest
from test_offline import frames


class CityUITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with open_guest(self.folder) as guest:
            with guest.session.db as db:
                db.execute("INSERT INTO guide VALUES(100101,5)")
                recruitment.enable(db)
                recruitment.enable(db)
        manager = open_guest(self.folder)
        self.profile = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.db = self.profile.session.db

    def command(self, method, session, *args):
        raw = self.profile.session.exchange(wire.frame({0:method, 1:session}, dict(enumerate(args)))[2:])
        return list(frames(raw))

    def test_hud(self):
        self.assertEqual(dict(self.db.execute("SELECT * FROM guide")),
                         {100101:5,600007:1,600010:1})
        self.assertEqual(len(self.profile.initial_messages), 42)
        self.assertEqual(self.db.execute("pragma integrity_check").fetchone(), ("ok",))

    def test_vendor_only_after_reset_cost_is_defined(self):
        low = self.command(2002, 1, 801)
        self.assertEqual(low, [wire.frame({1:1}, {0:1})[2:]])
        with self.db:
            self.db.execute("UPDATE buildings SET level=5 WHERE bid=301")
        packet, = self.command(2002, 2, 801)
        _, body = wire.read_ints(wire.unpack(packet), {1})
        fields, _ = wire.read_fields(body, {0,1}, blobs={1})
        self.assertEqual(fields[0], 0)
        shop, _ = wire.read_fields(fields[1], range(6), blobs={1})
        self.assertEqual(shop[0], 801)

    def test_keys_and_replay(self):
        result = self.command(2001, 1, 600002, 10, False)
        self.assertEqual(len(result), 2)
        self.assertEqual([result[-1]], self.command(2001, 1, 600002, 10, False))
        self.assertEqual(recruitment.stock(self.db, 600002), 10)
        draw = self.command(4701, 2, 2, 2, 10)
        self.assertEqual(draw, self.command(4701, 2, 2, 2, 10))
        self.assertEqual(recruitment.stock(self.db, 600002), 0)
        self.assertEqual(self.db.execute("SELECT id FROM heroes").fetchall(), [(50004,)])
        self.assertEqual(self.db.execute("SELECT sum(amount) FROM inventory").fetchone(), (29,))

    def test_first_epic_and_second(self):
        result = self.command(4701, 1, 2, 1, 1)
        self.assertEqual(len(result), 3)
        self.assertEqual(self.db.execute("SELECT id FROM heroes").fetchall(), [(50004,)])
        self.assertEqual(self.db.execute("SELECT sum(amount) FROM inventory").fetchone(), (2,))
        self.assertEqual(self.command(4701, 2, 2, 1, 1), [wire.frame({1:2}, {0:1})[2:]])
        self.assertEqual(self.db.execute("SELECT sum(amount) FROM inventory").fetchone(), (2,))
        self.assertEqual(self.db.execute("SELECT score,epic FROM recruitment").fetchone(), (30,1))

    def test_invalid_commands_do_not_modify_save(self):
        cases = [(2001, 600002, 0), (2001, 600001, 999999), (2001, 600002, 10, True),
                 (2001, 301, 1), (4701, 2, 2, 1), (4701, 3, 1, 1), (4701, 1, 1, 10)]
        for i, (method,*args) in enumerate(cases, 1):
            self.assertEqual(self.command(method, i, *args), [wire.frame({1:i},{0:1})[2:]])
        self.assertEqual(self.db.execute("SELECT count(*) FROM inventory").fetchone(), (0,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM heroes").fetchone(), (0,))

    def test_overflow_rolls_back_before_spend(self):
        with self.db:
            self.db.executemany("INSERT INTO inventory VALUES(?,?)", [(600001,1),(500001,recruitment.CAP)])
        self.assertEqual(self.command(4701, 1, 1, 2, 1), [wire.frame({1:1},{0:1})[2:]])
        self.assertEqual(recruitment.stock(self.db, 600001), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM heroes").fetchone(), (0,))

    def test_exact_buy_and_duplicate(self):
        with self.db:
            self.db.execute("INSERT INTO inventory VALUES(600002,5)")
        self.assertEqual(wire.message({}), b"\x00\x00")
        args = (2001, 259, 600002, 1, 0, b"\x00\x00")
        first = self.command(*args)
        self.assertEqual([first[-1]], self.command(*args))
        self.assertEqual(len(first), 2)
        self.assertEqual(recruitment.stock(self.db,600002), 6)
        for i, extra in enumerate([b"\0", b"\x00\x00\x00", wire.message({0:1})], 1):
            self.assertEqual(self.command(2001, i, 600002, 1, False, extra),
                             [wire.frame({1:i}, {0:1})[2:]])
        with open_guest(self.folder) as other:
            self.assertEqual(recruitment.stock(other.session.db,600002), 6)

    def test_epic_reset_and_paid_draw(self):
        midnight = 21000 * 86400
        with patch("offline.world.time.time", return_value=midnight - 1):
            self.assertEqual(len(self.command(4701, 1, 2, 1, 1)), 3)
            self.command(2001, 2, 600002, 1, False)
            self.assertEqual(len(self.command(4701, 3, 2, 2, 1)), 3)
            self.assertEqual(recruitment.stock(self.db,600002), 0)
            with open_guest(self.folder) as guest:
                packet = wire.frame({0:4701,1:4}, {0:2,1:1,2:1})
                self.assertEqual(guest.session.exchange(packet[2:]), wire.frame({1:4},{0:1}))
        with patch("offline.world.time.time", return_value=midnight):
            self.assertEqual(len(self.command(4701, 5, 2, 1, 1)), 2)
            self.assertEqual(recruitment.last_used(self.db, midnight), {2:midnight})
            self.assertEqual(self.db.execute("SELECT epic FROM recruitment").fetchone(), (3,))

    def test_basic_limit_and_cooldown(self):
        start = 21000 * 86400
        for i in range(5):
            with patch("offline.world.time.time", return_value=start + i*300):
                self.assertGreater(len(self.command(4701, 10+i, 1, 1, 1)), 1)
            with patch("offline.world.time.time", return_value=start + i*300 + 299):
                self.assertEqual(len(self.command(4701, 20+i, 1, 1, 1)), 1)
        with patch("offline.world.time.time", return_value=start + 1500):
            self.assertEqual(self.command(4701, 30, 1, 1, 1), [wire.frame({1:30},{0:1})[2:]])
        with patch("offline.world.time.time", return_value=start + 86400):
            self.assertEqual(len(self.command(4701, 31, 1, 1, 1)), 2)

    def test_profile_fallback_and_image_change(self):
        with self.db:
            self.db.execute("UPDATE identity_state SET image=1")
        with open_guest(self.folder) as guest:
            self.assertEqual(guest.session.db.execute("SELECT image FROM identity_state").fetchone(), (1001,))
        self.assertEqual(len(self.command(1005, 30, 1002)), 2)
        self.assertEqual(self.command(1005, 31, 1007), [wire.frame({1:31},{0:1})[2:]])
        self.assertEqual(self.db.execute("SELECT image FROM identity_state").fetchone(), (1002,))
        self.assertEqual(len(self.command(1005, 32)), 2)
        self.assertEqual(self.db.execute("SELECT image FROM identity_state").fetchone(), (1001,))

    def test_empty_town_reopens_with_two_idle_workers(self):
        with self.db:
            self.db.execute("DELETE FROM residents")
        with open_guest(self.folder) as guest:
            self.assertEqual(guest.session.db.execute(
                "SELECT * FROM residents ORDER BY sid").fetchall(), [(1,308),(2,309)])
        self.assertEqual(self.db.execute("SELECT * FROM jobs").fetchall(), [])

    def test_batch_assignment_and_restart(self):
        self.command(2704, 1, 302, 401)
        batch = wire.objects([{0:1, 1:302000401}, {0:2, 1:302000401}])
        frames_out = self.command(2818, 2, batch)
        self.assertEqual(frames_out[0], wire.frame({1:2}, {0:0, 1:bytes([4,2,0,0,0])})[2:])
        self.assertEqual(wire.read_ints(wire.unpack(frames_out[-1]), {0})[0], {0:3951})
        with open_guest(self.folder) as guest:
            self.assertEqual(guest.session.db.execute("SELECT * FROM jobs").fetchall(), [(1,302000401)])
            self.assertEqual(guest.session.db.execute(
                "SELECT progress FROM goals WHERE id=1340005").fetchone(), (1,))

    def test_legacy_job_migration_and_bed(self):
        with self.db:
            self.db.execute("INSERT INTO jobs VALUES(1,302401)")
        with open_guest(self.folder) as guest:
            self.assertEqual(guest.session.db.execute("SELECT * FROM jobs").fetchall(), [(1,302000401)])
        with patch("offline.world.time.time", return_value=21000*86400):
            pair = wire.objects([{0:308000101, 1:1}])
            result = wire.objects([{0:308000101, 1:21000*86400+300}])
            self.assertEqual(self.command(2711, 1, pair), [wire.frame({1:1},{0:0,1:result})[2:]])

    def test_work_intervals_survive_reconnect(self):
        with self.db:
            self.db.execute("INSERT INTO jobs VALUES(1,302000401)")
        now = 21000 * 86400
        pair = wire.objects([{0:308000101, 1:0}])
        with patch("offline.world.time.time", return_value=now):
            self.assertEqual(self.command(2809, 1, 1), [wire.frame({1:1},{0:0,1:now+40})[2:]])
            self.assertEqual(self.command(2809, 2, 2), [wire.frame({1:2},{0:1})[2:]])
            self.command(2711, 3, pair)
        with open_guest(self.folder) as guest:
            self.assertEqual(guest.session.db.execute(
                "SELECT until_ts FROM work_cycles ORDER BY kind").fetchall(), [(now+300,), (now+40,)])
        with patch("offline.world.time.time", return_value=now+10):
            self.assertEqual(self.command(2809, 4, 1), [wire.frame({1:4},{0:0,1:now+40})[2:]])
        with patch("offline.world.time.time", return_value=now+40):
            self.assertEqual(self.command(2809, 5, 1), [wire.frame({1:5},{0:0,1:now+80})[2:]])

    def test_pause_and_resume_preserve_assignment(self):
        from offline.economy import workplaces
        self.command(2704, 1, 302, 401)
        batch = wire.objects([{0:1, 1:302000401}])
        self.command(2818, 2, batch)
        self.assertEqual(workplaces(self.db)[302000401], 2)
        now = 21000*86400
        with patch("offline.world.time.time", return_value=now):
            self.command(2808, 3, bytes([4,1,0,0,0]), now)
            self.assertEqual(workplaces(self.db)[302000401], 1)
            self.assertEqual(self.command(2807, 4, 2), [wire.frame({1:4},{0:1})[2:]])
            self.assertEqual(self.command(2807, 5, 1), [wire.frame({1:5},{0:0,1:now})[2:]])
            self.assertEqual(workplaces(self.db)[302000401], 2)

    def test_bad_batches_do_not_change_jobs(self):
        row = wire.objects([{0:1, 1:302000401}])
        for data in (row[:-1], row+row, b"", wire.objects([{0:1}])):
            with self.assertRaises(ValueError):
                self.command(2818, 1, data)
        self.assertFalse(self.db.execute("SELECT * FROM jobs").fetchall())

    def test_chapter_one_to_two_after_restart(self):
        from offline import quests
        # Start from a clean town, with no device save or pre-claimed quests.
        for i, (method, args) in enumerate([
            (2702, {0:301}), (2704, {0:302, 1:401}),
            (2801, {0:2, 2:302000401, 3:1}), (2704, {0:305, 1:301}),
            (2703, {0:305, 1:301, 2:1}), (2801, {0:1, 2:305000301, 3:1}),
        ], 1):
            payload = wire.frame({0:method, 1:i}, args)[2:]
            messages = list(frames(self.profile.session.exchange(payload)))
            self.assertEqual(wire.read_ints(wire.unpack(messages[-1]), {0})[0], {0:3951})
        for i, key in enumerate(quests.GOALS[1001], 10):
            self.assertEqual(self.command(3902, i, key)[0], wire.frame({1:i}, {0:0})[2:])
        self.assertEqual(self.command(3901, 20, 1001)[0], wire.frame({1:20}, {0:0})[2:])
        with open_guest(self.folder) as guest:
            db = guest.session.db
            self.assertEqual(quests.current(db), (1002, {1001}))
            self.assertEqual(db.execute("SELECT * FROM jobs ORDER BY sid").fetchall(),
                             [(1,305000301), (2,302000401)])
            self.assertEqual(recruitment.stock(db, 600002), 14)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            retry = wire.frame({0:3901, 1:1}, {0:1001})[2:]
            self.assertEqual(guest.session.exchange(retry), wire.frame({1:1}, {0:1}))
            self.assertEqual(recruitment.stock(db, 600002), 14)

    def test_meals_and_queue(self):
        now = 21000 * 86400
        with patch("offline.world.time.time", return_value=now):
            self.assertEqual(self.command(1703, 1, 5), self.command(1703, 1, 5))
            self.assertEqual(self.db.execute("SELECT meals FROM city_services").fetchone(), (5,))
            self.assertEqual(self.command(2901, 2, 2, False, 1),
                             [wire.frame({1:2},{0:0,1:now+900})[2:]])
            reply = self.command(2702, 3, 301, False, 2)
            self.assertEqual([wire.read_ints(wire.unpack(x), {0,1})[0].get(0)
                              for x in reply], [None, 2751, 3951])
        with patch("offline.world.time.time", return_value=now+900):
            self.assertEqual(len(self.command(2702, 4, 301, False, 2)), 1)
            self.assertEqual(self.command(2901, 5, 2, False, 1), [wire.frame({1:5},{0:1})[2:]])
            self.assertEqual(self.command(2901, 6, 2, True, 1),
                             [wire.frame({1:6},{0:0,1:now+900+172800})[2:]])
