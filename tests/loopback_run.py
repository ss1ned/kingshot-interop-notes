"""Exercise the packaged local service with no DNS, Wi-Fi or external client."""
from pathlib import Path
import socket
import sys

from offline.server import local_service
from offline import world


def exchange(folder, data):
    with local_service(folder) as address:
        assert address[0] == "127.0.0.1" and address[1] > 0
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as peer:
            peer.settimeout(8)
            peer.connect(address)
            peer.sendall(data[:1])
            peer.sendall(data[1:])
            peer.shutdown(socket.SHUT_WR)
            with peer.makefile("rb") as reader:
                return reader.read()


def run(folder, data):
    cut = 0
    for _ in range(8):
        size = int.from_bytes(data[cut:cut+2], "big")
        assert 0 < size <= 512
        cut += size+2
    assert cut < len(data)
    # Deterministic gap in the test process only. No changes to the device clock.
    class Clock:
        now = 1800000000

        @classmethod
        def time(cls):
            return cls.now

    previous = world.time
    world.time = Clock
    try:
        before = exchange(folder, data[:cut])
        Clock.now += 45
        after = exchange(folder, data[cut:])
        assert before and after
        return before + after
    finally:
        world.time = previous


if __name__ == "__main__":
    packets = Path(sys.argv[7]).with_name("entry-commands.bin").read_bytes()
    Path(sys.argv[7]).write_bytes(run(sys.argv[6], packets))
    print("PASS: two iOS loopback sessions and a full server restart", flush=True)
