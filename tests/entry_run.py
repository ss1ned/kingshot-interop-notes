"""Synthetic controller reads across a full close and reopening of the city."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline import wire
from offline.community import integer_array

REOPEN = 8


def commands():
    rows = [
        (21, None), (2514, {}), (8456, None),
        (2005, {0: integer_array([1, 2, 7])}), (2501, {0: 10, 1: 1, 2: 20}),
        (2002, {0: 7}), (22, None), (2702, {0: 301, 1: False, 2: 1}),
        (21, None), (2005, {0: integer_array([7, 2, 1])}), (8456, None),
        (2514, {}), (22, None),
    ]
    return [wire.frame({0: m, 1: i}, body) for i, (m, body) in enumerate(rows, 1)]


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(b"".join(commands()))
