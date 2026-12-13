"""Synthetic map/clinic scenario used unchanged on the host and iOS simulator."""
import sys
from pathlib import Path
from offline import wire, world
from offline.mobile import MobileWorld

START = 1700000000


def point(x, y):
    return wire.message({0: x, 1: y})


def pairs(values):
    return wire.objects({0: k, 1: n} for k, n in values.items())


def move(x, y, units, hero=None, kind=3):
    formation = {0: pairs({1: hero} if hero else {}), 1: pairs(units)}
    return {0: kind, 1: point(x, y), 2: wire.message(formation)}


def scenario():
    box = wire.objects([{0: point(0,0), 1: point(31,31), 2: 1}])
    return [
        (0, 21, None),
        (0, 1813, {0: 50000}),
        (0, 2251, {0: 10100, 1: 30, 2: True}),
        (0, 2252, {0: b"\x04"+(321).to_bytes(4,"little")}),
        (0, 5601, {0: box, 1: 77, 2: True, 3: 1}),
        (0, 5615, {0: 3, 1: 1, 2: 1}),
        (0, 5617, {0: 1, 1: point(17,17)}),
        (0, 5609, {0: 1}),
        (0, 5607, {0: point(15,16), 1: 1}),
        (0, 5701, move(17,17,{10100: 20},50000)),
        (0, 5601, {0: box, 1: 78, 2: True, 3: 1}),
        (5, 22, None),
        (5, 2351, {0: pairs({10100: 1}), 1: False}),
        (5, 2353, None),
        (5, 2351, {0: pairs({10100: 2}), 1: False}),
        (15, 22, None),
        (15, 5701, move(15,16,{10100: 10},kind=4)),
        (20, 22, None),
        (20, 5701, move(26,16,{10100: 5})),
        (21, 5702, {0: 3, 1: 0}),
        (25, 22, None),
        (25, 21, None)
    ]


def run(folder):
    class Clock:
        now = START

        @classmethod
        def time(cls):
            return cls.now

    original = world.time
    world.time = Clock
    guest = None
    try:
        output = bytearray()
        for index, (delta, method, args) in enumerate(scenario(), 1):
            Clock.now = START + delta
            if index in (1, 11, 14, 22):
                if guest:
                    guest.close()
                guest = MobileWorld(folder, "Offline")
            output.extend(guest.exchange(wire.frame({0: method, 1: index}, args)))
        db = guest.world.session.db
        assert db.execute("SELECT wins,best,healed,gathered FROM campaign").fetchone() == (1,1,2,100)
        assert db.execute("SELECT count FROM troops WHERE unit=10100").fetchone() == (30,)
        assert db.execute("SELECT sum(wounds+treating) FROM patients").fetchone() == (0,)
        assert db.execute("SELECT count FROM output WHERE resource=103").fetchone() == (125,)
        assert db.execute("SELECT count(*) FROM marches").fetchone() == (0,)
        return output
    finally:
        if guest:
            guest.close()
        world.time = original


if __name__ == "__main__":
    Path(sys.argv[7]).write_bytes(run(sys.argv[6]))
    print("PASS: region, battle, hospital, gathering and recall across three restarts", flush=True)
