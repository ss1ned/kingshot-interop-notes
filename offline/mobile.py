"""Typed interface to the guest world for an embedded Python host."""
from .guest import open_guest
from .world import BUILD_QUEUE, BUILDINGS
from .wire import frame


class MobileWorld:
    def __init__(self, save_dir, nickname):
        self.owner = open_guest(save_dir, nickname, defer_snapshot=True)
        self.world = self.owner.__enter__()

    def snapshot(self):
        return b"".join(self.world.session.enter_world())

    def exchange(self, packet):
        """Accept exactly one length-prefixed local protocol frame."""
        if not 3 <= len(packet) <= 514 or int.from_bytes(packet[:2], "big") != len(packet)-2:
            raise ValueError("invalid frame")
        return self.world.session.exchange(packet[2:])

    def upgrade(self, building, operation):
        if building not in BUILDINGS or not 1 <= operation <= 2147483647:
            raise ValueError("Invalid local command")
        payload = frame({0: 2702, 1: operation}, {0: building, 1: False, 2: BUILD_QUEUE})
        return self.world.session.exchange(payload[2:])

    def close(self):
        self.owner.__exit__(None, None, None)
