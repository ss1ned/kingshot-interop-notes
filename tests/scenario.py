"""Deterministic input for the simulator and local progression tests."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline import wire


def commands():
    result = []

    def send(method, *args):
        fields = dict(enumerate(args)) if args else None
        if method == 2801:
            fields = dict(zip((0, 2, 3), args))
        result.append(wire.frame({0: method, 1: len(result)+1}, fields))

    send(21)
    send(1813, 50000)
    send(1811, 50000, 11)
    send(1812, 50000)
    send(1816, 50000, 500001)
    send(1817, 50000, True)
    send(2251, 10100, 12, True)
    send(2252, b"\x04" + (321).to_bytes(4, "little"))
    send(4052, 10100, 2)
    send(2251, 30100, 12, False)
    send(2255, 323)
    send(4101, 10011, 1)
    send(4102, 10011)
    send(4101, 10012, 1)
    send(4103, 10012)
    send(2702, 301, False, 1)
    for sid, (bid, conf) in enumerate(((302, 401), (305, 301)), 1):
        send(2704, bid, conf)
        send(2703, bid, conf, 1)
        send(2811, sid)
        send(2801, sid, bid*1000000+conf, 1)
    send(1951)
    send(3901, 1001)
    for key in range(1340001, 1340010):
        send(3902, key)
    send(3902, 1340009)
    send(3901, 1001)
    send(3901, 1001)
    send(21)
    return result


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(b"".join(commands()))
