"""Guest profile, local alliance and daily activity. No external game client."""
import sys
from pathlib import Path
from offline import community, wire
from offline.mobile import MobileWorld


def commands():
    rows = [
        (21, None),
        (1004, {0:"Север".encode()}),
        (1003, {0:"Север".encode(),1:False}),
        (1005, {0:1002}), (1031, {0:True}),
        (5102, {0:b"Haven"}), (5103, {0:b"ICE"}),
        (5101, {0:b"Haven",1:1,2:1,3:b"Local",4:1,5:False}),
        (5106, {0:b"ICE"}), (5105, {0:b"Home"}),
        (5104, {0:b"Hello",1:False,2:False,3:False}), (5108, {0:b"Solo"}),
        (5123, {0:1,1:1}), (5136,None), (5138,{0:1,1:1}),
        (5140,None), (5142,None), (5404,None), (5251,None),
        (5128,{0:1}), (1021,{0:1}), (1022,{0:"Север".encode(),1:1}),
    ]
    rows.extend([(2702,{0:301,1:False,2:1})]*5)
    rows += [(4401, {0:1320000}), (4405,{0:community.integer_array([1320010,1320011])}),
             (4401, {0:1320000}), (4501,{0:1330001}), (4501,{0:1330001}), (21,None)]
    return [wire.frame({0:kind,1:i},args) for i,(kind,args) in enumerate(rows,1)]


def run(folder):
    guest = MobileWorld(folder,"Offline")
    try:
        output = bytearray()
        steps = commands()
        for i, packet in enumerate(steps,1):
            if i == len(steps):
                guest.close()
                guest = MobileWorld(folder,"Other")
            output.extend(guest.exchange(packet))
        db = guest.world.session.db
        assert db.execute("SELECT nickname FROM guest").fetchone()==("Север",)
        assert db.execute("SELECT name,tag FROM guild").fetchone()==("Home","ICE")
        assert db.execute("SELECT amount FROM inventory WHERE item=600002").fetchone()==(4,)
        assert db.execute("SELECT sum(claimed) FROM milestones").fetchone()==(4,)
        return output
    finally:
        guest.close()


if __name__ == "__main__":
    Path(sys.argv[7]).write_bytes(run(sys.argv[6]))
    print("PASS: guest identity, local alliance, daily and growth rewards",flush=True)
