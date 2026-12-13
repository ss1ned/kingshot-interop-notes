import socket
import tempfile
import threading
import unittest
from pathlib import Path

from offline import wire
from offline.server import LocalSession, WorldServer, BALANCE


# Encoded by cloudwu/sproto using the user's 1.14.28 source schemas.
SCENARIO = bytes.fromhex("000415022c16 000415022e18 000b5d021e151a03175c020204 000415022c1c")


def frames(data):
    while data:
        size = int.from_bytes(data[:2], "big")
        assert size > 0 and len(data) >= 2 + size
        yield data[2:2 + size]
        data = data[2 + size:]


def roundtrip(data, save):
    with WorldServer(0, save) as server:
        worker = threading.Thread(target=server.handle_request, daemon=True)
        worker.start()
        with socket.create_connection(server.server_address, timeout=4) as conn:
            conn.sendall(data)
            conn.shutdown(socket.SHUT_WR)
            with conn.makefile("rb") as stream:
                result = stream.read()
        worker.join(4)
        assert not worker.is_alive()
        return result


class Tests(unittest.TestCase):
    def test_local_world_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite3"
            result = list(frames(roundtrip(SCENARIO, path)))
            self.assertEqual(len(result), 65)
            self.assertEqual(result[5], result[39])
            self.assertIn(BALANCE.to_bytes(4, "little"), wire.unpack(result[5]))
            self.assertNotEqual(result[29], result[63])
            self.assertEqual(list(frames(roundtrip(SCENARIO[:6], path)))[29], result[63])

    def test_reject_before_load_and_ignore_duplicate(self):
        load, _, upgrade, _ = list(frames(SCENARIO))
        with WorldServer(0, ":memory:") as server:
            client = LocalSession(server.db)
            with self.assertRaises(ValueError):
                client.exchange(upgrade)
            client.exchange(load)
            self.assertEqual(client.exchange(upgrade), client.exchange(upgrade))
            self.assertEqual(server.db.execute("SELECT level FROM buildings WHERE bid=301").fetchone(), (2,))

    def test_refuse_unknown_or_malformed(self):
        for packet in (b"", b"\xff", b"\xff\xff", b"\x07\x03",
                       wire.frame({0: 9999, 1: 1})[2:],
                       wire.frame({0: 21, 1: 2, 2: b"unsupported"})[2:]):
            with self.assertRaises(ValueError):
                wire.request(packet)

    def test_max_level_and_unknown_building(self):
        with WorldServer(0, ":memory:") as server:
            client = LocalSession(server.db)
            client.exchange(next(frames(SCENARIO)))
            for session in range(100, 129):
                packet = wire.frame({0: 2702, 1: session}, {0: 302})[2:]
                self.assertEqual(len(list(frames(client.exchange(packet)))), 2)
            for session, bid in ((129, 302), (130, 999)):
                packet = wire.frame({0: 2702, 1: session}, {0: bid})[2:]
                self.assertEqual(client.exchange(packet), wire.frame({1: session}, {0: 1, 1: 0}))
            self.assertEqual(server.db.execute("SELECT level FROM buildings WHERE bid=302").fetchone(), (30,))

    def test_pack(self):
        for data in (bytes(24), bytes(range(256)), b"abcdefgh", b"\x00" * 7 + b"A" * 16):
            self.assertEqual(wire.unpack(wire.pack(data)), data + bytes(-len(data) % 8))
        self.assertEqual(wire.unpack(b"\xff\x01" + b"A" * 16), b"A" * 16)

    def test_integer_widths(self):
        for value in (-1, 0, 32766, 32767, 1 << 40):
            raw = wire.message({1: value})
            self.assertEqual(wire.read_ints(raw, {1}), ({1: value}, b""))


if __name__ == "__main__":
    unittest.main()
